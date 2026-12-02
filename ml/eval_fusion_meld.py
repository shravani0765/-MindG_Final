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
  face       up to three frames per utterance (30/50/70% of the clip, ml/prepare_meld.py; a few
             utterances have one or two because a frame couldn't be decoded), read by
             e2e/tools/face_eval.mjs. MindGuard's reader uses a frame only when it holds exactly one
             face, as the app does, and averages the expression scores of those frames; no usable
             frame means no face reading, and the words decide alone. The team's heuristic reads every
             frame; per utterance its reported emotion is the majority (a tie goes to the frame read
             with more confidence) and tension, fatigue, valence and confidence are averaged, then
             scored by their backend's facial scoring (their_lexicon.facial_scores).
  voice      MindGuard: the tone candidate measured in ml/export_voice_tone.py (dimensional model +
             its 3 -> 4 mapping, refitted here on all 24 RAVDESS actors exactly as there; it was not
             shipped because it missed the bar on acted speech). The team: their voice path reads the
             transcript with the text analyser and lets prosody move only the confidence, never the
             label (analyze_audio, _apply_acoustic_adjustment), so text+voice equals text-only by
             construction. Their equation (9) is run as written as a separate arm.
  fusion     MindGuard: backend/app/services/fusion.py unchanged (words keep at least 70% of the
             weight; the face may only raise distress, "raise-only", as shipped), plus a two-way face
             variant for comparison. The team: equation (9), S = sum_k lambda_k s_k with text 0.35,
             face 0.95, voice 1.10. Equation (9) doesn't say how score vectors are scaled; the main
             reading normalises each to sum to 1, so the lambdas alone set the balance, and four other
             readings (raw scores, softmax, min-max, confidence-weighted one-hot) are reported as a
             robustness check. analyze_audio returns a label, not a score vector; using the
             transcript's text scores as the voice vector is our reading (the paper's Fig. 2 calls the
             voice path unscored, which is also reported).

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


def heuristic_readings() -> tuple[dict[str, dict], dict[str, dict]]:
    raw = json.loads((WORK / "face_heuristic.json").read_text())["out"]
    per: dict[str, list[dict]] = {}
    for name, r in raw.items():
        per.setdefault(name.rsplit("_", 1)[0], []).append(r)
    out, meta = {}, {}
    for stem, frames in per.items():
        votes = Counter(f["emotion"] for f in frames)
        top = max(votes.values())
        tied = {e for e, n in votes.items() if n == top}
        meta[stem] = {"frames": len(frames), "tie": len(tied) > 1}
        emotion = max((f for f in frames if f["emotion"] in tied), key=lambda f: f["confidence"])["emotion"]
        mean = lambda k: float(np.mean([f[k] for f in frames]))  # noqa: E731
        out[stem] = {"emotion": emotion, "tension": mean("tension"), "fatigue": mean("fatigue"),
                     "valence": mean("valence"), "confidence": mean("confidence")}
    return out, meta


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


def softmax(scores: dict[str, float]) -> dict[str, float]:
    top = max(scores.values())
    e = {k: float(np.exp(v - top)) for k, v in scores.items()}
    total = sum(e.values())
    return {k: v / total for k, v in e.items()}


def min_max(scores: dict[str, float]) -> dict[str, float]:
    lo, hi = min(scores.values()), max(scores.values())
    return {k: (v - lo) / (hi - lo) if hi > lo else 0.0 for k, v in scores.items()}


READINGS = {"sum_to_1": norm, "raw": lambda x: x, "softmax": softmax, "min_max": min_max}


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def one_hot(scores: dict[str, float], conf: float) -> dict[str, float]:
    return {max(scores, key=lambda k: scores[k]): conf}


def text_conf(scores: dict[str, float]) -> float:  # analyze(), eq. (3)
    r = sorted(scores.values(), reverse=True)
    return clamp(0.58 + (r[0] - r[1]) / 6, 0.58, 0.97)


def face_conf(scores: dict[str, float], reported: float) -> float:  # _analyze_facial_signals, eq. (7)
    r = sorted(scores.values(), reverse=True)
    return clamp((clamp(0.6 + (r[0] - r[1]) / 5, 0.6, 0.9) + clamp(reported, 0.0, 1.0)) / 2, 0.6, 0.9)


def eq9(parts: list[tuple[str, dict[str, float]]], transform=norm) -> str:
    """Equation (9) on the team's own labels (mapped to the app's afterwards)."""
    fused: dict[str, float] = {}
    for modality, scores in parts:
        for k, v in transform(scores).items():
            fused[k] = fused.get(k, 0.0) + LAMBDA[modality] * v
    return max(fused, key=lambda k: fused[k])


def run(rows: list[dict], face: dict, heur: dict, tone: dict) -> tuple[dict[str, list[str]], dict]:
    from app.services import fusion
    from app.services.emotion import fuse_signals, get_emotion_classifier
    from app.services.signals import detect_signals

    clf = get_emotion_classifier()
    assert clf.name.startswith("onnx:"), f"trained emotion model not loaded ({clf.name}): run make models"
    arms: dict[str, list[str]] = {k: [] for k in (
        "ours_text", "ours_face", "ours_face_two_way", "ours_voice", "ours_all",
        "theirs_text", "theirs_voice", "theirs_face_eq9", "theirs_all_eq9")}
    shipped_raise_only = fusion.RAISE_ONLY
    raw_face_eq9: list[str] = []
    no_hit = 0
    base_scores, _ = analyze_scores("")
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
        no_hit += scores == base_scores
        their_text = LEX_TO_APP[max(scores, key=lambda k: scores[k])]
        arms["theirs_text"].append(their_text)
        arms["theirs_voice"].append(their_text)  # analyze_audio: the transcript decides the label
        h = heur.get(r["id"])
        fs = facial_scores(h) if h else None
        face_part = [("face", fs)] if fs else []
        raw = eq9([("text", scores), *face_part])
        raw_face_eq9.append(raw)
        arms["theirs_face_eq9"].append(LEX_TO_APP[raw])
        arms["theirs_all_eq9"].append(LEX_TO_APP[eq9([("text", scores), ("voice", scores), *face_part])])
        # Robustness: other readings of how eq. (9) scales its score vectors.
        for name, transform in READINGS.items():
            if name == "sum_to_1":
                continue
            arms.setdefault(f"theirs_face_eq9@{name}", []).append(LEX_TO_APP[eq9([("text", scores), *face_part], transform)])
            arms.setdefault(f"theirs_all_eq9@{name}", []).append(
                LEX_TO_APP[eq9([("text", scores), ("voice", scores), *face_part], transform)])
        t1 = one_hot(scores, text_conf(scores))
        f1 = [("face", one_hot(fs, face_conf(fs, h["confidence"])))] if fs else []
        arms.setdefault("theirs_face_eq9@confidence_one_hot", []).append(LEX_TO_APP[eq9([("text", t1), *f1], lambda x: x)])
        arms.setdefault("theirs_all_eq9@confidence_one_hot", []).append(
            LEX_TO_APP[eq9([("text", t1), ("voice", t1), *f1], lambda x: x)])
    extra = {
        "lexicon_no_term": no_hit,
        "eq9_face_raw_share": {k: round(v / len(rows), 4) for k, v in Counter(raw_face_eq9).most_common()},
    }
    return arms, extra


# --- scoring ------------------------------------------------------------------------------------

BASE = {"ours_face": "ours_text", "ours_face_two_way": "ours_text", "ours_voice": "ours_text", "ours_all": "ours_text",
        "theirs_voice": "theirs_text", "theirs_face_eq9": "theirs_text", "theirs_all_eq9": "theirs_text"}


def base_of(arm: str) -> str | None:
    return "theirs_text" if arm.startswith("theirs_") and "@" in arm else BASE.get(arm)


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
        b = base_of(k)
        if b:
            d = boots[k] - boots[b]
            out[k]["vs_text"] = {
                "delta": round(out[k]["macro_f1"] - macro(g, preds[b]), 4),
                "delta_ci95": [round(float(np.percentile(d, 2.5)), 4), round(float(np.percentile(d, 97.5)), 4)],
                "labels_changed": round(float(np.mean(p != preds[b])), 4),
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


READING_NAMES = {"sum_to_1": "each normalised to sum to 1 (main)", "raw": "raw scores", "softmax": "softmax",
                 "min_max": "min-max", "confidence_one_hot": "confidence-weighted one-hot"}


def markdown(res: dict) -> list[str]:
    s, cov, fr = res["systems"], res["coverage"], res["frames"]
    f3 = lambda x: f"{x:.3f}"  # noqa: E731

    def delta(r: dict) -> str:
        vs = r["vs_text"]
        if vs["labels_changed"] == 0:
            return "identical (by construction)"
        return f"{vs['delta']:+.3f} ({vs['delta_ci95'][0]:+.3f} to {vs['delta_ci95'][1]:+.3f})"

    lines = [
        f"MELD test set: {res['n']} utterances with a usable label (surprise left out; gold: "
        + ", ".join(f"{k} {v:.0%}" for k, v in res["gold_share"].items()) + "). "
        f"A face reading was available for {cov['faceapi']:.0%} of utterances with MindGuard's reader (exactly one face "
        f"in at least one frame) and {cov['heuristic']:.0%} with the team's heuristic; the tone of voice for {cov['tone']:.0%}. "
        f"{fr['fewer_than_three']} utterances have fewer than three frames (a frame ffmpeg couldn't decode), and the team's "
        f"per-utterance face label is a tie broken by confidence for {fr['heuristic_ties']}. Where the archive holds two clips "
        f"of an utterance ({fr['two_clips']}), the one matching the annotated length is used (ml/prepare_meld.py). "
        f"The tone mapping refitted on RAVDESS gives actor-disjoint macro-F1 {f3(res['tone_check']['ravdess_cv_macro_f1'])}, "
        "against 0.552 in ml/reports/voice_tone_report.md (PyTorch here, the exported graph there), so it is the same candidate.",
        "",
        "| System | Macro-F1 (95% CI) | Accuracy | Change vs its words-only arm (95% CI) | Labels changed |",
        "|---|---|---|---|---|",
    ]
    for k, name in NAMES.items():
        r = s[k]
        ci = f"{f3(r['macro_f1'])} ({f3(r['macro_f1_ci95'][0])}-{f3(r['macro_f1_ci95'][1])})"
        lines.append(f"| {name} | {ci} | {f3(r['accuracy'])} | {delta(r) if 'vs_text' in r else '-'} | "
                     f"{r['vs_text']['labels_changed']:.1%} |" if "vs_text" in r else f"| {name} | {ci} | {f3(r['accuracy'])} | - | - |")
    lines += [
        "",
        "Equation (9) doesn't say how its score vectors are scaled. The same arms under other readings (the voice vector is",
        "the transcript's text scores throughout; with the voice path unscored, as the paper's Fig. 2 has it, words + voice",
        "+ face is simply words + face):",
        "",
        "| Reading of eq. (9) | Words + face: macro-F1, change | Words + voice + face: macro-F1, change |",
        "|---|---|---|",
    ]
    for key, label in READING_NAMES.items():
        a = s["theirs_face_eq9" if key == "sum_to_1" else f"theirs_face_eq9@{key}"]
        b = s["theirs_all_eq9" if key == "sum_to_1" else f"theirs_all_eq9@{key}"]
        lines.append(f"| {label} | {f3(a['macro_f1'])}, {delta(a)} | {f3(b['macro_f1'])}, {delta(b)} |")
    lines += ["", "Per-class F1 (happy / sad / angry / anxious / normal):", ""]
    for k in ("ours_text", "ours_face", "ours_voice", "ours_all", "theirs_text", "theirs_face_eq9"):
        f = s[k]["per_class_f1"]
        lines.append(f"- {NAMES[k]}: " + " / ".join(f3(f[lab]) for lab in GOLD))
    lines += ["", *res["findings"], ""]
    return lines


def findings(res: dict) -> list[str]:
    s, x = res["systems"], res["extra"]

    def word(k: str) -> str:
        lo, hi = s[k]["vs_text"]["delta_ci95"]
        return "helps" if lo > 0 else "hurts" if hi < 0 else "makes no measurable difference"

    def verdict(k: str) -> str:
        v = s[k]["vs_text"]
        return f"{word(k)} ({v['delta']:+.3f} macro-F1, {v['labels_changed']:.1%} of labels changed)"

    raw = x["eq9_face_raw_share"]
    face_robust = all(word(k) == "hurts" for k in s if k.startswith("theirs_face_eq9"))
    all_hurts = sum(word(k) == "hurts" for k in s if k.startswith("theirs_all_eq9"))
    all_n = sum(1 for k in s if k.startswith("theirs_all_eq9"))
    return [
        f"- **MindGuard:** the face as shipped (raise-only) {verdict('ours_face')}; two-way it {verdict('ours_face_two_way')}; "
        f"the tone candidate {verdict('ours_voice')}; with all three together it {verdict('ours_all')}. Words keep at least "
        "70% of the weight, so fusion only nudges close calls, and on this data it is worth very little. The shipped face "
        f"never made a label lighter than the words alone ({res['lighter_with_face']} utterances), the guarantee raise-only "
        "is meant to give: this run found a gap in it (a distressed face's neutral share could tip anxious to normal), now "
        "closed in backend/app/services/fusion.py.",
        "- **The team's design:** their voice path cannot change a label, so words + voice is identical to words only. "
        f"Equation (9) with the face heuristic {verdict('theirs_face_eq9')}: the face's weight (0.95) is almost three times "
        f"the words' (0.35), and the heuristic reads most frames as fatigued or stressed, so "
        f"{raw.get('fatigued', 0):.0%} of utterances come out fatigued and {raw.get('stressed', 0):.0%} stressed (both "
        f"count as stressed here). {'This holds under every reading of eq. (9) tried above. ' if face_robust else ''}"
        f"With voice as well it {verdict('theirs_all_eq9')}; that arm hurts under {all_hurts} of {all_n} readings and "
        "makes no difference under the rest, so it depends on how eq. (9) is read.",
        f"- **Words:** MindGuard's text model scores {s['ours_text']['macro_f1']:.3f} against the lexicon's "
        f"{s['theirs_text']['macro_f1']:.3f} on this conversational English, outside both systems' training data. "
        f"{x['lexicon_no_term']} of {res['n']} utterances contain none of the lexicon's terms, so it answers neutral for "
        f"most of them, and its label set has no angry, so angry utterances ({res['gold_share']['angry']:.0%} here) score zero by "
        "construction.",
        "- The paper asked whether fusion earns its complexity and called \"it does not\" a live possibility. On this data, "
        f"with MindGuard's components it barely does (at best {s['ours_face_two_way']['vs_text']['delta']:+.3f} macro-F1, from "
        "the two-way face, which is not what ships), and as specified in equation (9) the face makes it worse. Friends clips "
        "are not selfie check-ins (several faces, studio lighting, a laugh track), so this indicates, rather than predicts, "
        "the effect in the app.",
    ]


def main() -> None:
    from app.services.fusion import _heaviness

    for need in ("face_pipeline.json", "face_heuristic.json", "adv_ravdess.npz", "adv_meld.npz"):
        if not (WORK / need).exists():
            sys.exit(f"missing {WORK / need}: see the module docstring")
    rows = utterances()
    face = faceapi_readings()
    heur, heur_meta = heuristic_readings()
    tone, tone_check = tone_readings()
    missing_audio = [r["id"] for r in rows if r["id"] not in tone]
    arms, extra = run(rows, face, heur, tone)
    gold = [r["gold"] for r in rows]
    chosen = ML_HOME / "meld" / "chosen.json"
    ids = {r["id"] for r in rows}
    res = {
        "set": "MELD test (Poria et al. 2019)",
        "n": len(rows),
        "gold_share": {lab: round(gold.count(lab) / len(gold), 4) for lab in GOLD},
        "coverage": {
            "faceapi": round(sum(r["id"] in face for r in rows) / len(rows), 4),
            "heuristic": round(sum(r["id"] in heur for r in rows) / len(rows), 4),
            "tone": round((len(rows) - len(missing_audio)) / len(rows), 4),
        },
        "frames": {
            "fewer_than_three": sum(1 for r in rows if heur_meta.get(r["id"], {}).get("frames", 0) < 3),
            "heuristic_ties": sum(1 for r in rows if heur_meta.get(r["id"], {}).get("tie")),
            "two_clips": sum(1 for k in (json.loads(chosen.read_text()) if chosen.exists() else {}) if k in ids),
        },
        "lighter_with_face": sum(_heaviness(f) < _heaviness(t) for f, t in zip(arms["ours_face"], arms["ours_text"])),
        "tone_check": tone_check,
        "lambda_eq9": LAMBDA,
        "extra": extra,
        "systems": score(gold, arms),
        "_ids": [r["id"] for r in rows],
        "_gold": gold,
        "_pred": arms,
    }
    res["findings"] = findings(res)
    # The rendered section is committed with the summary, so the report needs no local data.
    res["markdown"] = markdown(res)
    save("fusion", res)
    print("\n".join(res["markdown"]))


if __name__ == "__main__":
    main()
