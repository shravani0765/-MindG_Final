"""Render ml/reports/paper_evaluation.md from the evaluation results (ml/reports/paper_eval/*.json).

Every number in the report comes from those files, which the eval_* scripts write; nothing is typed
by hand. Sections whose results don't exist yet say so.

    ~/.mindguard/ml/venv/bin/python ml/paper_report.py
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

ML = Path(__file__).resolve().parent
EVAL = ML / "reports" / "paper_eval"
OUT = ML / "reports" / "paper_evaluation.md"


def load(name: str) -> dict | None:
    p = EVAL / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else None


def f3(x: float) -> str:
    return f"{x:.3f}"


def text_section(t: dict | None) -> list[str]:
    if not t:
        return ["*Not run yet: `ml/eval_text_sentimix.py`.*", ""]
    pub = t["published"]
    s = t["sets"]["sentimix_hinglish"]
    lines = [
        f"SentiMix Hinglish test, {s['n']:,} tweets (pre-registered). Official metric: support-weighted F1. Published: mBERT",
        f"baseline {f3(pub['baseline_mbert_weighted_f1'])}, best system {f3(pub['best_system_weighted_f1'])}. Gold share: "
        + ", ".join(f"{k} {v:.0%}" for k, v in s["gold_share"].items()) + ".",
        "",
        "| System | Weighted F1 (95% CI) | Macro-F1 | Accuracy | Predicted positive / neutral / negative |",
        "|---|---|---|---|---|",
    ]
    names = {"team_lexicon": "Team lexicon (paper §4)", "mindguard": "MindGuard model"}
    for key, r in s["systems"].items():
        ps = r["predicted_share"]
        lines.append(f"| {names[key]} | {f3(r['weighted_f1'])} ({f3(r['weighted_f1_ci95'][0])}-{f3(r['weighted_f1_ci95'][1])}) | "
                     f"{f3(r['macro_f1'])} | {f3(r['accuracy'])} | {ps['positive']:.0%} / {ps['neutral']:.0%} / {ps['negative']:.0%} |")
    lines += ["", "Per class (precision / recall / F1):", "", "| System | Positive | Neutral | Negative |", "|---|---|---|---|"]
    for key, r in s["systems"].items():
        pc = r["per_class"]
        lines.append(f"| {names[key]} | " + " | ".join(
            f"{pc[c]['precision']:.2f} / {pc[c]['recall']:.2f} / {pc[c]['f1']:.2f}" for c in ("positive", "neutral", "negative")) + " |")
    extra = [k for k in t["sets"] if k != "sentimix_hinglish"]
    if extra:
        lines += ["", "Not pre-registered, added because the app offers these registers (DravidianCodeMix test sets, "
                  "Mixed_feelings and not-language comments left out):", "",
                  "| Set | n | Team lexicon weighted F1 | MindGuard weighted F1 |", "|---|---|---|---|"]
        for k in extra:
            v = t["sets"][k]
            lines.append(f"| {v['set']} | {v['n']:,} | {f3(v['systems']['team_lexicon']['weighted_f1'])} | "
                         f"{f3(v['systems']['mindguard']['weighted_f1'])} |")
    lines += ["", "Mappings from emotions to sentiment were fixed before the run (see `ml/eval_text_sentimix.py`). Neither "
              "system was trained on code-mixed sentiment, so both sit below the task's published systems; the lexicon "
              "mostly answers \"neutral\" because few of its English terms occur in Hinglish.", ""]
    return lines


def face_section(f: dict | None) -> list[str]:
    if not f:
        return ["*Not run yet: `ml/eval_face_fer.py`.*", ""]
    names = {"team_heuristic": "Team heuristic (paper §5)", "faceapi_pipeline": "face-api, app pipeline (detector + expression)",
             "faceapi_expression_only": "face-api, expression network on the crop"}
    lines = [
        f"FER-2013 PrivateTest: {f['n_all']:,} faces; {f['n_subset']:,} on the heuristic's four labels (surprise left out). "
        "Mapping fixed before the run: stressed ← angry, disgust, fear; happy ← happy; fatigued ← sad; calm ← neutral. "
        "Chance is 0.25.",
        "",
        "| System | Accuracy | Macro-F1 | Recall stressed / happy / fatigued / calm | 7-class macro-F1 |",
        "|---|---|---|---|---|",
    ]
    for key, r in f["systems"].items():
        rc = r["recall"]
        seven = f3(r["seven_class"]["macro_f1"]) if "seven_class" in r else "n/a"
        lines.append(f"| {names[key]} | {f3(r['accuracy'])} | {f3(r['macro_f1'])} | "
                     f"{rc['stressed']:.2f} / {rc['happy']:.2f} / {rc['fatigued']:.2f} / {rc['calm']:.2f} | {seven} |")
    h = f["systems"]["team_heuristic"]
    pipe = f["systems"].get("faceapi_pipeline", {})
    lines += ["",
              f"The heuristic flagged {h['low_signal']:,} images as low-signal. The face-api pipeline found no single face in "
              f"{pipe.get('no_reading', 0):,} of the {f['n_all']:,} padded crops (FER faces are tightly cropped and low "
              "resolution), so the expression network alone is the fairer measure of the learned model. The paper asked for "
              f"\"the size of the gap\": macro-F1 {f3(h['macro_f1'])} for the heuristic against "
              f"{f3(f['systems']['faceapi_expression_only']['macro_f1'])} for the learned network.", "",
              "RAVDESS video results for the app's face reader (raise-only use, development and fresh actors) are in "
              "`ml/reports/face_report.md`.", ""]
    return lines


def calibration_section(c: dict | None) -> list[str]:
    if not c:
        return ["*Not run yet: `ml/eval_calibration.py`.*", ""]
    lines = [f"Expected calibration error, {c['bins']} equal-width bins. Lower is better; 0 means stated confidence equals "
             "accuracy.", "", "| Confidence | n | Accuracy | Mean confidence | ECE |", "|---|---|---|---|---|"]
    for e in c["entries"]:
        lines.append(f"| {e['name']} | {e['n']:,} | {f3(e['accuracy'])} | {f3(e['mean_confidence'])} | {f3(e['ece'])} |")
    lines += ["", "Reliability diagrams: " + ", ".join(f"`{p}`" for p in c["figures"]) + ".", "",
              "The paper expected margin-derived confidence to be monotone but not calibrated. Both of the team's "
              "confidences (equations 3 and 7) state far more confidence than their accuracy supports; the trained text "
              "model's temperature-scaled probability is close to calibrated on in-app check-ins.", ""]
    return lines


def pending(name: str, what: str, script: str) -> list[str]:
    r = load(name)
    if r is None:
        return [f"*Not run yet: {what} (`{script}`).*", ""]
    return r.get("markdown", ["(results present; renderer pending)"]) + [""]


def fusion_bullets(f: dict | None) -> list[str]:
    if not f:
        return []
    s = f["systems"]
    face_arms = [v["macro_f1"] for k, v in s.items() if k.startswith("theirs_face_eq9")]
    return [
        f"- **§6 (late fusion, eq. 9)**: run on MELD, adding the face heuristic takes macro-F1 from "
        f"{f3(s['theirs_text']['macro_f1'])} to {f3(s['theirs_face_eq9']['macro_f1'])} ({f3(min(face_arms))}-{f3(max(face_arms))} across",
        "  the readings of how eq. (9) scales its scores), because the face's weight outweighs the words and the heuristic reads most frames as fatigued",
        "  or stressed; the voice path cannot change a label, so text+voice equals text-only. State how eq. (9) scales",
        "  each modality's scores, and whether voice contributes a score vector.",
    ]


def latency_bullets(lat: dict | None) -> list[str]:
    if not lat:
        return []
    w = lat["warm"]
    return [
        f"- **§8.4 (latency)**: on one {lat['environment']['cpu']} with WASM, q8 and one thread, synthesis is slower than real",
        f"  time (real-time factor {w['medium']['rtf_median']}); a short clause starts after {w['short']['ttfa_ms_median'] / 1000:.1f} s (median)",
        f"  and a full breath group after {w['long']['ttfa_ms_median'] / 1000:.1f} s. WebGPU and threads (cross-origin isolation) are",
        "  untested; the hardware matrix is still to do.",
    ]


def main() -> None:
    text, face, cal = load("text"), load("face"), load("calibration")
    lines = [
        "# Evaluation of the paper's systems (ICIDA 2026, §15 protocol)",
        "",
        f"Generated by `ml/paper_report.py` on {dt.date.today().isoformat()} from `ml/reports/paper_eval/*.json`.",
        "",
        "The paper (§13) states that no component was evaluated and pre-registers a protocol (§15): text on SentiMix, the",
        "visual estimator on FER-2013, a fusion ablation, synthesis latency, and calibration. This report runs that",
        "protocol on the team's estimators exactly as the paper describes them (copied verbatim: `ml/their_lexicon.py`,",
        "`e2e/tools/their_face_heuristic.js`) and, alongside, on MindGuard's trained models. Mappings were fixed in each",
        "script before its first run. Deviations from the protocol are marked.",
        "",
        "## 1. Text (paper eq. 1-3)",
        "",
        *text_section(text),
        "## 2. Visual estimator (paper §5, eq. 4-8)",
        "",
        *face_section(face),
        "## 3. Fusion ablation (paper §6, eq. 9)",
        "",
        *pending("fusion", "MELD test set, text vs text+face vs text+voice", "ml/eval_fusion_meld.py"),
        "## 4. Synthesis latency (paper §8.4)",
        "",
        *pending("latency", "Kokoro-82M in the browser, by execution provider and clause length", "e2e/tools/tts_bench.mjs"),
        "## 5. Calibration (paper eq. 3 and 7)",
        "",
        *calibration_section(cal),
        "## What this changes in the paper and report",
        "",
        "For the authors to revise in their own words:",
        "",
        "- **Abstract and §13 (\"no accuracy evaluation of any component\")**: there now is one; cite these numbers.",
        "- **§14 Limitations 2, 3 and 6**: accuracy, the visual estimator, fusion and latency are measured.",
        "- **§15 Planned Evaluation Protocol**: becomes Results. Note the deviations: weighted F1 is SentiMix's official",
        "  metric (macro-F1 also reported); FER-2013 is scored on the heuristic's label subset as planned; the fusion",
        "  ablation uses MELD because RAVDESS text carries no emotion.",
        "- **§4 and §5**: the text lexicon mostly predicts neutral on Hinglish, and the visual heuristic is near chance on",
        "  FER-2013; both are far less confident in reality than equations (3) and (7) state.",
        *fusion_bullets(load("fusion")),
        *latency_bullets(load("latency")),
        "- **Implementation (report §1, §4; paper §3, §11)**: the merged MindGuard runs on FastAPI with trained models; the",
        "  architecture sections describe the earlier Django prototype.",
        "",
    ]
    OUT.write_text("\n".join(lines))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
