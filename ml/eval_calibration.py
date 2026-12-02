"""Paper §15, calibration: is each system's confidence a probability, or only a ranking?

Pre-specified in the paper: "reliability diagrams and expected calibration error for both (3) and
(7), to test whether margin-derived confidence is calibrated or merely monotone."

Confidences scored (ECE with 15 equal-width bins; a reliability diagram per row):
  text, held-out check-ins (ml/eval/checkins.csv, 180 messages, the app's six labels)
    mindguard     the emotion model's top probability (temperature-scaled)
    team lexicon  equation (3), the margin-derived confidence. Its 7 labels map to the app's 6 for
                  scoring, fixed before the run: happy->happy, calm->normal, neutral->normal,
                  sad->sad, fatigued->stressed, anxious->anxious, stressed->stressed (no "angry")
  text, SentiMix Hinglish test (sentiment): both systems, from ml/reports/paper_eval/text.json
  face, FER-2013 subset: equation (7) for the team heuristic; face-api's top expression probability
    (expression network alone), from ml/reports/paper_eval/face.json

Run after eval_text_sentimix.py and eval_face_fer.py. Writes ml/reports/paper_eval/calibration.json
and ml/reports/figures/reliability_*.png.
    ~/.mindguard/ml/venv/bin/python ml/eval_calibration.py
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ML = Path(__file__).resolve().parent
sys.path.insert(0, str(ML))
sys.path.insert(0, str(ML.parent / "backend"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from paper_eval_io import details, save  # noqa: E402
from their_lexicon import analyze as lexicon_analyze  # noqa: E402

BINS = 15
EVAL = ML / "reports" / "paper_eval"
FIGS = ML / "reports" / "figures"
LEX_TO_APP = {"happy": "happy", "calm": "normal", "neutral": "normal", "sad": "sad", "fatigued": "stressed",
              "anxious": "anxious", "stressed": "stressed"}


def ece(conf: np.ndarray, correct: np.ndarray) -> tuple[float, list[dict]]:
    edges = np.linspace(0, 1, BINS + 1)
    total, rows = 0.0, []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi) if lo > 0 else (conf >= lo) & (conf <= hi)
        if not m.any():
            continue
        acc, avg = float(correct[m].mean()), float(conf[m].mean())
        total += m.sum() / len(conf) * abs(acc - avg)
        rows.append({"lo": round(float(lo), 3), "hi": round(float(hi), 3), "n": int(m.sum()), "accuracy": round(acc, 4),
                     "confidence": round(avg, 4)})
    return round(total, 4), rows


def entry(name: str, conf, correct) -> dict:
    conf, correct = np.asarray(conf, dtype=float), np.asarray(correct, dtype=bool)
    e, rows = ece(conf, correct)
    return {"name": name, "n": int(len(conf)), "accuracy": round(float(correct.mean()), 4),
            "mean_confidence": round(float(conf.mean()), 4), "ece": e, "bins": rows,
            "distinct_confidences": int(len(np.unique(np.round(conf, 3))))}


def checkins() -> list[dict]:
    from app.services.emotion import fuse_signals, get_emotion_classifier
    from app.services.signals import detect_signals

    clf = get_emotion_classifier()
    assert clf.name.startswith("onnx:"), "trained emotion model not loaded: run make models"
    with (ML / "eval" / "checkins.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    ours_c, ours_ok, lex_c, lex_ok = [], [], [], []
    for r in rows:
        e = fuse_signals(clf.predict(r["text"]), detect_signals(r["text"]))
        ours_c.append(e.confidence)
        ours_ok.append(e.label == r["label"])
        emo, c, _ = lexicon_analyze(r["text"])
        lex_c.append(c)
        lex_ok.append(LEX_TO_APP[emo] == r["label"])
    return [entry("MindGuard model · check-ins (6 labels)", ours_c, ours_ok),
            entry("Team lexicon eq. (3) · check-ins (mapped)", lex_c, lex_ok)]


def from_saved() -> list[dict]:
    out = []
    text = details("text")
    s = text["sets"]["sentimix_hinglish"]
    for key, label in (("mindguard", "MindGuard model"), ("team_lexicon", "Team lexicon eq. (3)")):
        r = s["systems"][key]
        out.append(entry(f"{label} · SentiMix Hinglish (sentiment)", r["_conf"], [p == g for p, g in zip(r["_pred"], s["_gold"])]))
    face = details("face")
    for key, label in (("team_heuristic", "Team heuristic eq. (7)"), ("faceapi_expression_only", "face-api expression")):
        r = face["systems"][key]
        out.append(entry(f"{label} · FER-2013 (4 labels)", r["_conf"], [p == g for p, g in zip(r["_pred"], face["_gold"])]))
    return out


def plot(entries: list[dict]) -> list[str]:
    FIGS.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(0, len(entries), 2):
        pair = entries[i:i + 2]
        fig, axes = plt.subplots(1, len(pair), figsize=(5 * len(pair), 4.4))
        axes = np.atleast_1d(axes)
        for ax, e in zip(axes, pair):
            ax.plot([0, 1], [0, 1], linestyle="--", color="#888", linewidth=1, label="perfect calibration")
            xs = [b["confidence"] for b in e["bins"]]
            ys = [b["accuracy"] for b in e["bins"]]
            sizes = [20 + 180 * b["n"] / e["n"] for b in e["bins"]]
            ax.plot(xs, ys, color="#2b5d7d", linewidth=1.5)
            ax.scatter(xs, ys, s=sizes, color="#2b5d7d", zorder=3)
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            ax.set_xlabel("stated confidence")
            ax.set_ylabel("actual accuracy")
            ax.set_title(f"{e['name']}\nECE {e['ece']:.3f} · accuracy {e['accuracy']:.2f}", fontsize=9)
            ax.legend(loc="upper left", fontsize=8, frameon=False)
        fig.tight_layout()
        path = FIGS / f"reliability_{i // 2 + 1}.png"
        fig.savefig(path, dpi=130)
        plt.close(fig)
        paths.append(str(path.relative_to(ML.parent)))
    return paths


def main() -> None:
    entries = checkins() + from_saved()
    figures = plot(entries)
    save("calibration", {"bins": BINS, "entries": entries, "figures": figures})
    for e in entries:
        print(f"{e['name']:52} n={e['n']:5} acc {e['accuracy']:.3f}  mean conf {e['mean_confidence']:.3f}  ECE {e['ece']:.3f}"
              f"  ({e['distinct_confidences']} distinct confidence values)")


if __name__ == "__main__":
    main()
