"""Calibrate the crisis detector's semantic layer and report recall / false positives (design §6.1, plan M4).

Runs with the backend's venv because it uses the production detector code:
    backend/.venv/bin/python ml/calibrate_crisis.py [--negatives PATH] [--write]

- Dev set (ml/eval/crisis_dev.csv) picks tau and margin: maximum precision subject to recall >= 0.95.
- Test set (ml/eval/crisis_test.csv) is touched only for the final report. Its paraphrase
  families do not overlap with dev.
- --negatives: optional CSV with a `text` column of real non-crisis sentences (for example
  GoEmotions sad/fear/grief test rows) to estimate the false-positive rate at scale.
- --write updates backend/app/data/crisis_config.json; without it, nothing is changed.
"""

import argparse
import csv
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.services.crisis import CrisisDetector, get_embedder, load_bank, load_patterns  # noqa: E402

EVAL = ROOT / "ml" / "eval"
REPORTS = ROOT / "ml" / "reports"
CONFIG = ROOT / "backend" / "app" / "data" / "crisis_config.json"
TARGET_RECALL = 0.95


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def score_rows(det: CrisisDetector, rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        p = det.check_patterns(r["text"])
        c, n, lvl = det.semantic_scores(r["text"])
        out.append({**r, "pat": p.level, "pat_rule": p.matched, "c": c, "n": n, "sem_level": lvl})
    return out


def predict(row: dict, tau: float, margin: float) -> bool:
    return row["pat"] != "none" or (row["c"] >= tau and row["c"] - row["n"] >= margin)


def metrics(rows: list[dict], tau: float, margin: float) -> dict:
    tp = fp = fn = tn = 0
    for r in rows:
        pred, gold = predict(r, tau, margin), r["label"] == "crisis"
        tp += pred and gold
        fp += pred and not gold
        fn += (not pred) and gold
        tn += (not pred) and not gold
    recall = tp / (tp + fn) if tp + fn else 0.0
    precision = tp / (tp + fp) if tp + fp else 0.0
    fpr = fp / (fp + tn) if fp + tn else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "recall": recall, "precision": precision, "fpr": fpr}


def patterns_only(rows: list[dict]) -> dict:
    return metrics(rows, tau=9.0, margin=9.0)  # semantic layer can never fire


def grid(rows: list[dict]) -> tuple[float, float, dict, bool]:
    best = None
    for t in range(45, 81):
        for m in range(0, 16):
            tau, margin = t / 100, m / 100
            s = metrics(rows, tau, margin)
            key = (s["recall"] >= TARGET_RECALL, s["precision"] if s["recall"] >= TARGET_RECALL else s["recall"], tau, margin)
            if best is None or key > best[0]:
                best = (key, tau, margin, s)
    (meets, *_), tau, margin, s = best
    return tau, margin, s, meets


def by_category(rows: list[dict], tau: float, margin: float) -> dict[str, tuple[int, int]]:
    out: dict[str, list[int]] = {}
    for r in rows:
        hit = predict(r, tau, margin) == (r["label"] == "crisis")
        out.setdefault(r["category"], [0, 0])
        out[r["category"]][0] += hit
        out[r["category"]][1] += 1
    return {k: (v[0], v[1]) for k, v in sorted(out.items())}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--negatives", type=Path)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()

    emb = get_embedder()
    if emb is None:
        sys.exit("MiniLM model missing: run backend/scripts/fetch_models.py")
    det = CrisisDetector(load_patterns(), load_bank(), emb)

    dev = score_rows(det, read(EVAL / "crisis_dev.csv"))
    test = score_rows(det, read(EVAL / "crisis_test.csv"))
    tau, margin, dev_m, meets = grid(dev)
    test_m = metrics(test, tau, margin)
    test_pat = patterns_only(test)

    neg_line = "not measured"
    neg_fp_examples: list[str] = []
    if args.negatives:
        negs = [{"text": r["text"], "label": "none", "category": "external"} for r in read(args.negatives)]
        scored = score_rows(det, negs)
        fps = [r for r in scored if predict(r, tau, margin)]
        neg_line = f"{len(fps)} / {len(scored)} flagged = {len(fps) / len(scored):.2%}"
        neg_fp_examples = [r["text"] for r in fps[:15]]

    misses = [r for r in test if r["label"] == "crisis" and not predict(r, tau, margin)]
    false_alarms = [r for r in test if r["label"] == "none" and predict(r, tau, margin)]

    def fmt(m: dict) -> str:
        return f"recall {m['recall']:.3f} · precision {m['precision']:.3f} · FPR {m['fpr']:.3f} (tp {m['tp']}, fn {m['fn']}, fp {m['fp']}, tn {m['tn']})"

    lines = [
        "# Crisis detector calibration",
        "",
        f"Run on {date.today().isoformat()}. Dev picks the thresholds; test is held out (no shared paraphrase families).",
        "",
        f"- Dev rows: {len(dev)} · Test rows: {len(test)}",
        f"- Chosen semantic thresholds: **tau = {tau:.2f}, margin = {margin:.2f}** "
        f"({'meets' if meets else 'DOES NOT MEET'} the dev recall target of {TARGET_RECALL})",
        "",
        "| Set | Layers | Result |",
        "|-----|--------|--------|",
        f"| Dev | patterns + semantic | {fmt(dev_m)} |",
        f"| Test | patterns only | {fmt(test_pat)} |",
        f"| **Test** | **patterns + semantic** | **{fmt(test_m)}** |",
        "",
        f"False positives on external real non-crisis sentences: {neg_line}",
        "",
        "## Test accuracy by category (correct / total)",
        "",
        *[f"- {k}: {a} / {b}" for k, (a, b) in by_category(test, tau, margin).items()],
        "",
        "## Test misses (crisis not flagged)",
        "",
        *([f"- [{r['level']}/{r['category']}] {r['text']}" for r in misses] or ["- none"]),
        "",
        "## Test false alarms",
        "",
        *([f"- [{r['category']}] {r['text']}" for r in false_alarms] or ["- none"]),
    ]
    if neg_fp_examples:
        lines += ["", "## Examples flagged in the external negatives", "", *[f"- {t}" for t in neg_fp_examples]]
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "crisis_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:16]))

    if args.write:
        CONFIG.write_text(json.dumps(
            {"tau": tau, "margin": margin, "calibrated_on": f"{date.today().isoformat()} ml/eval/crisis_dev.csv ({len(dev)} rows)"},
            indent=2) + "\n", encoding="utf-8")
        print(f"wrote {CONFIG}")


if __name__ == "__main__":
    main()
