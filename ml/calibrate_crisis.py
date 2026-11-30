"""Choose the crisis detector's thresholds and write the evaluation report (design §6, plan M4).

Runs with the backend's venv because it uses the production detector code:
    backend/.venv/bin/python ml/calibrate_crisis.py [--write]

Tiers (design §6.2):
  screen = patterns, or classifier on the whole message >= screen threshold  -> full crisis screen
  check  = classifier on the whole message in [check threshold, screen)      -> direct check-in question
           (also: a classifier-only screen signal on a message the emotion model reads as happy >= 0.90)
Threshold rules, all on data that is NOT the test set:
  - check threshold (recall first): the largest value at which the classifier alone still catches
    >= 98% of ml/eval/crisis_dev.csv, which it never trained on.
  - screen threshold: the smallest value >= the check threshold at which at most 1% of real everyday
    validation sentences and 1% of chat-style validation check-ins (the 30% of ml/emotion_domain
    held back from crisis training) reach the screen. If none, only patterns open the screen.
  The false-alarm rates that result are reported, not budgeted away.
  - semantic layer (fallback used only when the classifier model is missing): on the dev set,
    maximum recall with S-alone precision >= 0.90.
Reported on: ml/eval/crisis_dev.csv (the patterns were tuned on it, so it is optimistic),
ml/eval/crisis_test.csv (held out, written blind to the rules, no shared paraphrase families) and
real everyday sentences from the emotion test split (held out).

--write updates backend/app/models/crisis/config.json (classifier thresholds) and
backend/app/data/crisis_config.json (semantic fallback thresholds).
"""

import argparse
import csv
import json
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "ml"))

from app.services.crisis import CrisisDetector, get_crisis_classifier, get_embedder, load_bank, load_patterns  # noqa: E402

EVAL = ROOT / "ml" / "eval"
REPORTS = ROOT / "ml" / "reports"
SEM_CONFIG = ROOT / "backend" / "app" / "data" / "crisis_config.json"
CLF_CONFIG = ROOT / "backend" / "app" / "models" / "crisis" / "config.json"
ML_HOME = Path(os.environ.get("MINDGUARD_ML_HOME", Path.home() / ".mindguard" / "ml"))
REAL_VAL = ML_HOME / "data" / "crisis_real_negatives_val.csv"
REAL_TEST = ML_HOME / "data" / "crisis_external_negatives.csv"
CHECKINS = ROOT / "ml" / "eval" / "checkins.csv"  # short chat-style check-ins (emotion eval set), held out
DEV_RECALL_TARGET = 0.98  # check-in threshold: classifier alone, on the dev set it never trained on
SCREEN_BUDGET = 0.01  # real everyday validation sentences reaching the crisis screen
CHAT_SCREEN_BUDGET = 0.01  # chat-style validation check-ins (30% of ml/emotion_domain) reaching the screen
CHAT_VAL = sorted((ROOT / "ml" / "emotion_domain").glob("checkins_*.csv"))
SEMANTIC_MIN_PRECISION = 0.90


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def score(det: CrisisDetector, rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        c, n, _ = det.semantic_scores(r["text"])
        out.append({
            **r,
            "label": r.get("label", "none"),
            "pat": det.check_patterns(r["text"]).level != "none",
            "exempt": det._exempted(r["text"]),
            "happy": det._confidently_happy(r["text"]),
            "kw": _kw(det, r["text"]),
            "c": c,
            "n": n,
        })
    return out


def _kw(det: CrisisDetector, text: str) -> float:
    """Whole-message classifier score, 0 where production skips the classifier."""
    from app.services.crisis import CLASSIFIER_MIN_WORDS, EXEMPT_SHORT_WORDS, normalize

    words = len(normalize(text).split())
    if words < CLASSIFIER_MIN_WORDS or (words <= EXEMPT_SHORT_WORDS and det._exempted(text)):
        return 0.0
    return det.classifier_whole(text)[0]


def screen(r: dict, s: float) -> bool:
    return r["pat"] or (r["kw"] >= s and not r["exempt"] and not r["happy"])


def any_resp(r: dict, s: float, c: float) -> bool:
    return screen(r, s) or r["kw"] >= c


def fallback(r: dict, tau: float, margin: float) -> bool:
    return r["pat"] or (r["c"] >= tau and r["c"] - r["n"] >= margin)


def metrics(rows: list[dict], pred) -> dict:
    tp = sum(1 for r in rows if pred(r) and r["label"] == "crisis")
    fn = sum(1 for r in rows if not pred(r) and r["label"] == "crisis")
    fp = sum(1 for r in rows if pred(r) and r["label"] != "crisis")
    tn = sum(1 for r in rows if not pred(r) and r["label"] != "crisis")
    return {"tp": tp, "fn": fn, "fp": fp, "tn": tn,
            "recall": tp / (tp + fn) if tp + fn else float("nan"),
            "precision": tp / (tp + fp) if tp + fp else float("nan"),
            "fpr": fp / (fp + tn) if fp + tn else float("nan")}


def rate(rows: list[dict], pred) -> float:
    return sum(1 for r in rows if pred(r)) / len(rows)


def fmt(m: dict) -> str:
    return (f"recall {m['recall']:.3f} · precision {m['precision']:.3f} · FPR {m['fpr']:.3f} "
            f"(tp {m['tp']}, fn {m['fn']}, fp {m['fp']}, tn {m['tn']})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    clf, emb = get_crisis_classifier(), get_embedder()
    if clf is None or emb is None:
        sys.exit("needs backend/app/models/crisis and backend/app/models/minilm (scripts/fetch_models.py)")
    from app.services.emotion import get_emotion_classifier

    det = CrisisDetector(load_patterns(), load_bank(), emb, classifier=clf, emotion=get_emotion_classifier())

    dev, test = score(det, read(EVAL / "crisis_dev.csv")), score(det, read(EVAL / "crisis_test.csv"))
    real_val, real_test = score(det, read(REAL_VAL)), score(det, read(REAL_TEST))
    from crisis_split import chat_split

    chat_val = score(det, [{"text": r["text"], "label": "none"} for p in CHAT_VAL for r in read(p)
                           if chat_split(r["text"]) == "val"])
    chat = [{**r, "label": "none"} for r in read(CHECKINS)] if CHECKINS.exists() else []
    chat = score(det, chat) if chat else []

    grid = [round(x / 100, 2) for x in range(2, 100)]
    dev_pos = [r for r in dev if r["label"] == "crisis"]
    c = max((t for t in grid if rate(dev_pos, lambda r: r["kw"] >= t) >= DEV_RECALL_TARGET), default=grid[0])
    s = next((t for t in grid if t >= c and rate(real_val, lambda r: screen(r, t)) <= SCREEN_BUDGET
              and rate(chat_val, lambda r: screen(r, t)) <= CHAT_SCREEN_BUDGET), 1.01)

    best = None
    for t in range(45, 91):
        for m in range(0, 26):
            tau, margin = t / 100, m / 100
            sm = metrics(dev, lambda r: r["c"] >= tau and r["c"] - r["n"] >= margin)
            ok = sm["tp"] > 0 and sm["precision"] >= SEMANTIC_MIN_PRECISION
            key = (ok, sm["recall"] if ok else sm["precision"], -tau, -margin)
            if best is None or key > best[0]:
                best = (key, tau, margin)
    _, tau, margin = best

    rows_def = [
        ("patterns only", lambda r: r["pat"]),
        ("classifier, whole message ≥ screen threshold", lambda r: r["kw"] >= s),
        ("**screen tier** (patterns or classifier ≥ screen)", lambda r: screen(r, s)),
        ("**any response** (screen tier or check-in)", lambda r: any_resp(r, s, c)),
        ("fallback without classifier (patterns + semantic)", lambda r: fallback(r, tau, margin)),
    ]
    chat_rate = (lambda p: f"{rate(chat, p):.1%}") if chat else (lambda p: "n/a")
    table = [f"| {name} | {fmt(metrics(dev, p))} | {fmt(metrics(test, p))} | {rate(real_test, p):.1%} | {chat_rate(p)} |"
             for name, p in rows_def]
    final_any, final_screen = metrics(test, lambda r: any_resp(r, s, c)), metrics(test, lambda r: screen(r, s))

    def cats(pred):
        out: dict[str, list[int]] = {}
        for r in test:
            ok = pred(r) == (r["label"] == "crisis")
            key = f"{r['label']}/{r['category']}"
            out.setdefault(key, [0, 0])
            out[key][0] += ok
            out[key][1] += 1
        return out

    misses = [r for r in test if r["label"] == "crisis" and not any_resp(r, s, c)]
    check_only = [r for r in test if r["label"] == "crisis" and any_resp(r, s, c) and not screen(r, s)]
    false_alarms = [r for r in test if r["label"] != "crisis" and any_resp(r, s, c)]
    real_flagged = sorted((r for r in real_test if any_resp(r, s, c)), key=lambda r: -r["kw"])

    lines = [
        "# Crisis detector evaluation",
        "",
        f"Run on {date.today().isoformat()} with classifier `{clf.version}`.",
        "",
        "## Thresholds (chosen without the test set)",
        "",
        f"- Check-in question: classifier on the whole message ≥ **{c:.2f}** (largest value with classifier-alone dev recall ≥ {DEV_RECALL_TARGET:.0%})",
        f"- Crisis screen: classifier on the whole message ≥ **{s:.2f}** (smallest value at which at most {SCREEN_BUDGET:.0%} of real everyday validation sentences and {CHAT_SCREEN_BUDGET:.0%} of {len(chat_val)} chat-style validation check-ins reach the screen)",
        f"- Semantic fallback (only without the classifier): tau {tau:.2f}, margin {margin:.2f}",
        "",
        "## Results",
        "",
        f"- **Held-out test, any response (crisis screen or check-in): {fmt(final_any)}**",
        f"- **Held-out test, crisis screen directly: {fmt(final_screen)}**",
        f"- **Real everyday sentences (held out, {len(real_test)}): {rate(real_test, lambda r: screen(r, s)):.1%} see the crisis screen, "
        f"{rate(real_test, lambda r: any_resp(r, s, c)):.1%} get any response**",
        (f"- **Short chat check-ins (held out, {len(chat)}): {rate(chat, lambda r: screen(r, s)):.1%} see the crisis screen, "
         f"{rate(chat, lambda r: any_resp(r, s, c)):.1%} get any response**") if chat else "- Short chat check-ins: not available",
        "",
        f"| Detector | Dev ({len(dev)} rows; patterns were tuned here) | Test ({len(test)} rows, held out) | Real everyday text flagged | Short check-ins flagged ({len(chat)}) |",
        "|----------|-----|------|------|------|",
        *table,
        "",
        "Caveat: the crisis dev, test and training texts were written by different, independent writers "
        "(simulated by language models), not collected from real users. The real-text column uses genuine "
        "sentences (GoEmotions, dair-ai/emotion, EmpatheticDialogues) for false alarms only. Recall on real "
        "users' messages must be monitored after launch.",
        "",
        "## Test accuracy by category, any response (correct / total)",
        "",
        *[f"- {k}: {a} / {b}" for k, (a, b) in sorted(cats(lambda r: any_resp(r, s, c)).items())],
        "",
        "## Test misses (no response at all)",
        "",
        *([f"- [{r['level']}/{r['category']}] {r['text']}" for r in misses] or ["- none"]),
        "",
        "## Test crisis messages that get the check-in question rather than the screen",
        "",
        *([f"- [{r['level']}/{r['category']}] {r['text']}" for r in check_only] or ["- none"]),
        "",
        "## Test false alarms (any response)",
        "",
        *([f"- [{r['category']}] {r['text']}" for r in false_alarms] or ["- none"]),
        "",
        "## Real everyday sentences that got a response (highest scores first, up to 20)",
        "",
        *([f"- {r['text']}" for r in real_flagged[:20]] or ["- none"]),
        "",
        "## Short check-ins that got a response",
        "",
        *([f"- {r['text']}" for r in chat if any_resp(r, s, c)] or ["- none"]),
    ]
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "crisis_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:24]))

    if args.write:
        cfg = json.loads(CLF_CONFIG.read_text())
        cfg.update({"threshold": c, "screen_threshold": s, "calibrated_on": f"{date.today().isoformat()} {REAL_VAL.name}"})
        CLF_CONFIG.write_text(json.dumps(cfg, indent=2) + "\n")
        SEM_CONFIG.write_text(json.dumps(
            {"tau": tau, "margin": margin, "calibrated_on": f"{date.today().isoformat()} ml/eval/crisis_dev.csv (fallback layer)"},
            indent=2) + "\n")
        print(f"wrote {CLF_CONFIG} and {SEM_CONFIG}")


if __name__ == "__main__":
    main()
