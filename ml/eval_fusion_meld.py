"""Paper §15, fusion ablation: does adding the face or the tone of voice to the words help?

Pre-specified in the paper: "text-only versus text-plus-voice versus full tri-modal fusion, to
establish empirically whether fusion earns its added complexity". Run on MELD's test set (Poria et
al. 2019): 2,610 utterances from the TV series Friends, each with its transcript, video and audio and
one of seven emotion labels. RAVDESS (used for the tone model) can't serve here: its sentences are
emotionally neutral by design, so text-only would be at chance by construction.

Fixed before the first run, not tuned on MELD:
  labels     joy -> happy, sadness -> sad, anger and disgust -> angry, fear -> anxious,
             neutral -> normal; surprise has no counterpart and is left out. MindGuard's "stressed"
             has no MELD label: predicting it is always an error. The team's labels map through
             LEX_TO_APP (ml/eval_calibration.py: calm and neutral -> normal, fatigued -> stressed).
  metric     macro-F1 over the five gold classes, with 1,000-resample bootstrap 95% intervals, and
             for every fusion arm the paired difference from its own text-only arm (same resamples);
             fusion "helps" only if that interval lies above zero.
  face       three frames per utterance (30/50/70% of the clip, ml/prepare_meld.py), read by
             e2e/tools/face_eval.mjs. MindGuard's reader uses a frame only when it holds exactly one
             face, as the app does, and averages the expression scores of those frames; no usable
             frame means no face reading, and the words decide alone. The team's heuristic reads every
             frame; per utterance its reported emotion is the majority and tension, fatigue, valence
             and confidence are averaged, then scored by their backend's facial scoring
             (their_lexicon.facial_scores).
  voice      MindGuard: the tone candidate measured in ml/export_voice_tone.py (dimensional model +
             its 3 -> 4 mapping, refitted here on all 24 RAVDESS actors exactly as there; it was not
             shipped because it missed the bar on acted speech). The team: their voice path reads the
             transcript with the text analyser and lets prosody move only the confidence, never the
             label (analyze_audio, _apply_acoustic_adjustment), so text+voice equals text-only by
             construction. Their equation (9) is run as written as a separate arm.
  fusion     MindGuard: backend/app/services/fusion.py unchanged (words keep at least 70% of the
             weight; the face may only raise distress, "raise-only", as shipped), plus a two-way face
             variant for comparison. The team: equation (9), S = sum_k lambda_k s_k with text 0.35,
             face 0.95, voice 1.10. Equation (9) doesn't say how score vectors are scaled; each is
             normalised to sum to 1, so the lambdas alone set the balance. Their voice score vector is
             the transcript's text scores, as analyze_audio computes it.

Data (local only, never committed): see ml/prepare_meld.py and ml/tone_features.py, which must run
first; face readings come from

    node e2e/tools/face_eval.mjs ~/.mindguard/ml/meld/frames ~/.mindguard/ml/paper_eval/meld/face_pipeline.json
    node e2e/tools/face_eval.mjs ~/.mindguard/ml/meld/frames ~/.mindguard/ml/paper_eval/meld/face_heuristic.json --heuristic

Writes ml/reports/paper_eval/fusion.json (summary, with its rendered section) and per-item details
under MINDGUARD_ML_HOME/paper_eval. Run:
    ~/.mindguard/ml/venv/bin/python ml/eval_fusion_meld.py
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

ML = Path(__file__).resolve().parent
sys.path.insert(0, str(ML))
sys.path.insert(0, str(ML.parent / "backend"))

from common import ML_HOME  # noqa: E402
from eval_calibration import LEX_TO_APP  # noqa: E402
from export_voice_tone import LABELS as TONE_LABELS  # noqa: E402
from export_voice_tone import RAVDESS_MAP, cross_validate, fit_mapping  # noqa: E402
from paper_eval_io import save  # noqa: E402
from their_lexicon import analyze_scores, facial_scores  # noqa: E402

CSV = ML_HOME / "raw" / "meld" / "MELD.Raw" / "test_sent_emo.csv"
WORK = ML_HOME / "paper_eval" / "meld"
MELD_TO_APP = {"joy": "happy", "sadness": "sad", "anger": "angry", "disgust": "angry", "fear": "anxious", "neutral": "normal"}
GOLD = ["happy", "sad", "angry", "anxious", "normal"]
LAMBDA = {"text": 0.35, "face": 0.95, "voice": 1.10}  # paper eq. (9)
BOOTSTRAP = 1000
# MELD's CSV holds Windows-1252 punctuation as C1 control characters (\x92 for an apostrophe).
C1 = {c: bytes([c]).decode("cp1252", errors="ignore") for c in range(0x80, 0xA0)}


def utterances() -> list[dict]:
    rows = []
    with CSV.open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            label = MELD_TO_APP.get(r["Emotion"])
            if label is None:
                continue
            stem = f"dia{r['Dialogue_ID']}_utt{r['Utterance_ID']}"
            text = " ".join(r["Utterance"].translate(C1).split())
            rows.append({"id": stem, "text": text, "gold": label})
    return rows


# --- face ---------------------------------------------------------------------------------------

def faceapi_readings() -> dict[str, dict[str, float]]:
    raw = json.loads((WORK / "face_pipeline.json").read_text())["out"]
    per: dict[str, list[dict[str, float]]] = {}
    for name, r in raw.items():
        if "faces" in r:  # zero or several faces: the app reads nothing from this frame
            continue
        per.setdefault(name.rsplit("_", 1)[0], []).append(r)
    return {stem: {k: float(np.mean([f[k] for f in frames])) for k in frames[0]} for stem, frames in per.items()}


def heuristic_readings() -> dict[str, dict]:
    raw = json.loads((WORK / "face_heuristic.json").read_text())["out"]
    per: dict[str, list[dict]] = {}
    for name, r in raw.items():
        per.setdefault(name.rsplit("_", 1)[0], []).append(r)
    out = {}
    for stem, frames in per.items():
        votes = Counter(f["emotion"] for f in frames)
        top = max(votes.values())
        tied = {e for e, n in votes.items() if n == top}
        emotion = max((f for f in frames if f["emotion"] in tied), key=lambda f: f["confidence"])["emotion"]
        mean = lambda k: float(np.mean([f[k] for f in frames]))  # noqa: E731
        out[stem] = {"emotion": emotion, "tension": mean("tension"), "fatigue": mean("fatigue"),
                     "valence": mean("valence"), "confidence": mean("confidence")}
    return out


# --- voice --------------------------------------------------------------------------------------

def tone_readings() -> tuple[dict[str, dict[str, float]], dict]:
    rav = np.load(WORK / "adv_ravdess.npz")
    names = rav["names"].tolist()
    gold = np.array([RAVDESS_MAP[n.split("-")[2]] for n in names])
    actor = np.array([int(n.split("-")[6]) for n in names])
    check = cross_validate(rav["feats"], gold, actor)  # must match ml/reports/voice_tone_report.md
    coef, intercept = fit_mapping(rav["feats"], gold)
    meld = np.load(WORK / "adv_meld.npz")
    logits = meld["feats"] @ coef.T + intercept
    probs = np.exp(logits - logits.max(axis=1, keepdims=True))
    probs /= probs.sum(axis=1, keepdims=True)
    readings = {n: dict(zip(TONE_LABELS, map(float, p))) for n, p in zip(meld["names"].tolist(), probs)}
    return readings, {"ravdess_cv_macro_f1": check["macro_f1"], "ravdess_cv_recall": check["recall"]}


# --- systems ------------------------------------------------------------------------------------

def norm(scores: dict[str, float]) -> dict[str, float]:
    total = sum(max(0.0, v) for v in scores.values())
    return {k: max(0.0, v) / total for k, v in scores.items()} if total > 0 else scores


def eq9(parts: list[tuple[str, dict[str, float]]]) -> str:
    fused: dict[str, float] = {}
    for modality, scores in parts:
        for k, v in norm(scores).items():
            fused[k] = fused.get(k, 0.0) + LAMBDA[modality] * v
    return LEX_TO_APP[max(fused, key=lambda k: fused[k])]


def run(rows: list[dict], face: dict, heur: dict, tone: dict) -> dict[str, list[str]]:
    from app.services import fusion
    from app.services.emotion import fuse_signals, get_emotion_classifier
    from app.services.signals import detect_signals

    clf = get_emotion_classifier()
    assert clf.name.startswith("onnx:"), f"trained emotion model not loaded ({clf.name}): run make models"
    arms: dict[str, list[str]] = {k: [] for k in (
        "ours_text", "ours_face", "ours_face_two_way", "ours_voice", "ours_all",
        "theirs_text", "theirs_voice", "theirs_face_eq9", "theirs_all_eq9")}
    shipped_raise_only = fusion.RAISE_ONLY
    for r in rows:
        text = fuse_signals(clf.predict(r["text"]), detect_signals(r["text"]))
        f, v = face.get(r["id"]), tone.get(r["id"])
        arms["ours_text"].append(text.label)
        arms["ours_face"].append(fusion.fuse_modalities(text, f, None)[0].label)
        arms["ours_voice"].append(fusion.fuse_modalities(text, None, v)[0].label)
        arms["ours_all"].append(fusion.fuse_modalities(text, f, v)[0].label)
        fusion.RAISE_ONLY = frozenset()
        try:
            arms["ours_face_two_way"].append(fusion.fuse_modalities(text, f, None)[0].label)
        finally:
            fusion.RAISE_ONLY = shipped_raise_only

        scores, _ = analyze_scores(r["text"])
        their_text = LEX_TO_APP[max(scores, key=lambda k: scores[k])]
        arms["theirs_text"].append(their_text)
        arms["theirs_voice"].append(their_text)  # analyze_audio: the transcript decides the label
        h = heur.get(r["id"])
        face_part = [("face", facial_scores(h))] if h else []
        arms["theirs_face_eq9"].append(eq9([("text", scores), *face_part]))
        arms["theirs_all_eq9"].append(eq9([("text", scores), ("voice", scores), *face_part]))
    return arms


# --- scoring ------------------------------------------------------------------------------------

BASE = {"ours_face": "ours_text", "ours_face_two_way": "ours_text", "ours_voice": "ours_text", "ours_all": "ours_text",
        "theirs_voice": "theirs_text", "theirs_face_eq9": "theirs_text", "theirs_all_eq9": "theirs_text"}


def macro(g: np.ndarray, p: np.ndarray) -> float:
    return float(f1_score(g, p, labels=GOLD, average="macro", zero_division=0))


def score(gold: list[str], arms: dict[str, list[str]]) -> dict:
    g = np.array(gold)
    preds = {k: np.array(v) for k, v in arms.items()}
    rng = np.random.RandomState(13)
    idx = [rng.randint(0, len(g), len(g)) for _ in range(BOOTSTRAP)]
    boots = {k: np.array([macro(g[i], p[i]) for i in idx]) for k, p in preds.items()}
    out = {}
    for k, p in preds.items():
        f = f1_score(g, p, labels=GOLD, average=None, zero_division=0)
        out[k] = {
            "macro_f1": round(macro(g, p), 4),
            "macro_f1_ci95": [round(float(np.percentile(boots[k], 2.5)), 4), round(float(np.percentile(boots[k], 97.5)), 4)],
            "accuracy": round(float(accuracy_score(g, p)), 4),
            "per_class_f1": {lab: round(float(x), 4) for lab, x in zip(GOLD, f)},
            "predicted_share": {lab: round(float(np.mean(p == lab)), 4) for lab in [*GOLD, "stressed"]},
            "confusion": confusion_matrix(g, p, labels=[*GOLD, "stressed"]).tolist(),
        }
        if k in BASE:
            d = boots[k] - boots[BASE[k]]
            out[k]["vs_text"] = {
                "delta": round(out[k]["macro_f1"] - macro(g, preds[BASE[k]]), 4),
                "delta_ci95": [round(float(np.percentile(d, 2.5)), 4), round(float(np.percentile(d, 97.5)), 4)],
                "labels_changed": round(float(np.mean(p != preds[BASE[k]])), 4),
            }
    return out


NAMES = {
    "ours_text": "MindGuard, words only",
    "ours_face": "MindGuard, words + face (raise-only, as shipped)",
    "ours_face_two_way": "MindGuard, words + face (two-way)",
    "ours_voice": "MindGuard, words + tone of voice (candidate)",
    "ours_all": "MindGuard, words + face + tone",
    "theirs_text": "Team, lexicon only (eq. 1-3)",
    "theirs_voice": "Team, words + voice (analyze_audio)",
    "theirs_face_eq9": "Team, eq. (9): words + face heuristic",
    "theirs_all_eq9": "Team, eq. (9): words + voice + face",
}


def markdown(res: dict) -> list[str]:
    s, cov = res["systems"], res["coverage"]
    f3 = lambda x: f"{x:.3f}"  # noqa: E731
    lines = [
        f"MELD test set: {res['n']} utterances with a usable label (surprise left out; gold: "
        + ", ".join(f"{k} {v:.0%}" for k, v in res["gold_share"].items()) + "). "
        f"A face reading was available for {cov['faceapi']:.0%} of utterances with MindGuard's reader (exactly one face "
        f"in at least one frame) and {cov['heuristic']:.0%} with the team's heuristic; the tone of voice for {cov['tone']:.0%}. "
        f"The tone mapping refitted on RAVDESS gives actor-disjoint macro-F1 {f3(res['tone_check']['ravdess_cv_macro_f1'])}, "
        "against 0.552 in ml/reports/voice_tone_report.md (PyTorch here, the exported graph there), so it is the same candidate.",
        "",
        "| System | Macro-F1 (95% CI) | Accuracy | Change vs its words-only arm (95% CI) | Labels changed |",
        "|---|---|---|---|---|",
    ]
    for k, name in NAMES.items():
        r = s[k]
        ci = f"{f3(r['macro_f1'])} ({f3(r['macro_f1_ci95'][0])}-{f3(r['macro_f1_ci95'][1])})"
        vs = r.get("vs_text")
        if vs and vs["labels_changed"] == 0:
            delta = "identical (by construction)"
        else:
            delta = f"{vs['delta']:+.3f} ({vs['delta_ci95'][0]:+.3f} to {vs['delta_ci95'][1]:+.3f})" if vs else "-"
        changed = f"{vs['labels_changed']:.1%}" if vs else "-"
        lines.append(f"| {name} | {ci} | {f3(r['accuracy'])} | {delta} | {changed} |")
    lines += ["", "Per-class F1 (happy / sad / angry / anxious / normal):", ""]
    for k in ("ours_text", "ours_face", "ours_voice", "ours_all", "theirs_text", "theirs_face_eq9"):
        f = s[k]["per_class_f1"]
        lines.append(f"- {NAMES[k]}: " + " / ".join(f3(f[lab]) for lab in GOLD))
    lines += ["", *res["findings"], ""]
    return lines


def findings(res: dict) -> list[str]:
    s = res["systems"]

    def verdict(k: str) -> str:
        v = s[k]["vs_text"]
        lo, hi = v["delta_ci95"]
        word = "helps" if lo > 0 else "hurts" if hi < 0 else "makes no measurable difference"
        return f"{word} ({v['delta']:+.3f} macro-F1, {v['labels_changed']:.1%} of labels changed)"

    eq9 = s["theirs_face_eq9"]["predicted_share"]
    return [
        f"- **MindGuard:** the face as shipped (raise-only) {verdict('ours_face')}; two-way it {verdict('ours_face_two_way')}; "
        f"the tone candidate {verdict('ours_voice')}; with all three together it {verdict('ours_all')}. Because words keep at "
        "least 70% of the weight, fusion can only nudge close calls: it is safe, and on this data worth very little.",
        "- **The team's design:** their voice path cannot change a label, so words + voice is identical to words only. "
        f"Equation (9) with the face heuristic {verdict('theirs_face_eq9')}: the face's weight (0.95) is almost three times "
        f"the words' (0.35), and the heuristic reads most frames as fatigued or stressed, so {eq9['stressed']:.0%} of "
        f"utterances come out stressed. With voice as well it {verdict('theirs_all_eq9')}.",
        f"- **Words:** MindGuard's text model scores {s['ours_text']['macro_f1']:.3f} against the lexicon's "
        f"{s['theirs_text']['macro_f1']:.3f} on this conversational English, outside both systems' training data; the "
        f"lexicon calls {s['theirs_text']['predicted_share']['normal']:.0%} of utterances neutral or calm and never angry.",
        "- The paper asked whether fusion earns its complexity and called \"it does not\" a live possibility. On this data, "
        f"with MindGuard's components it barely does (at best {s['ours_face_two_way']['vs_text']['delta']:+.3f} macro-F1, from "
        "the two-way face, which is not what ships), and as specified in equation (9) it does harm. Friends clips are not "
        "selfie check-ins (several faces, studio lighting, a laugh track), so this bounds, rather than predicts, the effect "
        "in the app.",
    ]


def main() -> None:
    for need in ("face_pipeline.json", "face_heuristic.json", "adv_ravdess.npz", "adv_meld.npz"):
        if not (WORK / need).exists():
            sys.exit(f"missing {WORK / need}: see the module docstring")
    rows = utterances()
    face, heur = faceapi_readings(), heuristic_readings()
    tone, tone_check = tone_readings()
    missing_audio = [r["id"] for r in rows if r["id"] not in tone]
    arms = run(rows, face, heur, tone)
    gold = [r["gold"] for r in rows]
    res = {
        "set": "MELD test (Poria et al. 2019)",
        "n": len(rows),
        "gold_share": {lab: round(gold.count(lab) / len(gold), 4) for lab in GOLD},
        "coverage": {
            "faceapi": round(sum(r["id"] in face for r in rows) / len(rows), 4),
            "heuristic": round(sum(r["id"] in heur for r in rows) / len(rows), 4),
            "tone": round((len(rows) - len(missing_audio)) / len(rows), 4),
        },
        "tone_check": tone_check,
        "lambda_eq9": LAMBDA,
        "systems": score(gold, arms),
        "_ids": [r["id"] for r in rows],
        "_gold": gold,
        "_pred": arms,
    }
    res["findings"] = findings(res)
    res["_markdown"] = markdown(res)
    # The rendered section is committed with the summary, so the report needs no local data.
    res["markdown"] = res.pop("_markdown")
    save("fusion", res)
    print("\n".join(res["markdown"]))


if __name__ == "__main__":
    main()
