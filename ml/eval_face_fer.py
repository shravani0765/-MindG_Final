"""Paper §15, visual: both facial estimators on FER-2013 PrivateTest (3,589 faces).

Pre-specified in the paper: "evaluation against FER-2013 on the label subset the heuristic emits,
with the explicit expectation that a heuristic will underperform learned models. The quantity of
interest is the size of that gap."

Systems
  team heuristic  e2e/tools/their_face_heuristic.js: the paper's §5 estimator, verbatim
  face-api        the app's reader (@vladmandic/face-api TinyFaceDetector + FaceExpressionNet), run two
                  ways: the app pipeline (detector, then expression) on each face padded onto a
                  320x320 canvas, and the expression network alone on the raw crop

Label subset, fixed before the first run. The heuristic emits four labels; FER-2013 has seven:
  stressed <- angry, disgust, fear      happy <- happy      fatigued <- sad      calm <- neutral
  surprise has no counterpart and is left out (3,173 of 3,589 images remain).
face-api's seven classes are collapsed the same way, so all three are scored on the same four.
face-api is also scored on all seven classes for reference.

Data (local only; the FER-2013 licence is unclear, so aggregate numbers only, no images in any
report): fer2013.tar.gz from the Hugging Face mirror DerrickUnleashed/FER-2013, extracted to
MINDGUARD_ML_HOME/raw/fer2013/fer2013/fer2013.csv (md5 f8428a1edbd21e88f42c73edd2a14f95, checked).

Writes ml/reports/paper_eval/face.json (summary); per-image predictions and confidences, used by the
calibration step, stay under MINDGUARD_ML_HOME/paper_eval (ml/paper_eval_io.py). Run:
    ~/.mindguard/ml/venv/bin/python ml/eval_face_fer.py
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ML = Path(__file__).resolve().parent
sys.path.insert(0, str(ML))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, recall_score  # noqa: E402

from common import ML_HOME  # noqa: E402
from paper_eval_io import save  # noqa: E402

REPO = ML.parent
CSV = ML_HOME / "raw" / "fer2013" / "fer2013" / "fer2013.csv"
MD5 = "f8428a1edbd21e88f42c73edd2a14f95"
WORK = ML_HOME / "fer_eval"
FER = ["angry", "disgust", "fear", "happy", "sad", "surprise", "neutral"]
TO_HEUR = {"angry": "stressed", "disgust": "stressed", "fear": "stressed", "happy": "happy", "sad": "fatigued", "neutral": "calm"}
FACEAPI_TO_FER = {"angry": "angry", "disgusted": "disgust", "fearful": "fear", "happy": "happy", "sad": "sad",
                  "surprised": "surprise", "neutral": "neutral"}
HEUR = ["stressed", "happy", "fatigued", "calm"]


def images() -> tuple[list[str], list[str]]:
    if hashlib.md5(CSV.read_bytes()).hexdigest() != MD5:
        sys.exit(f"{CSV} does not match the published md5 {MD5}")
    raw, padded = WORK / "raw", WORK / "padded"
    raw.mkdir(parents=True, exist_ok=True)
    padded.mkdir(parents=True, exist_ok=True)
    names, gold = [], []
    with CSV.open(newline="") as f:
        for i, row in enumerate(r for r in csv.DictReader(f) if r["Usage"] == "PrivateTest"):
            name = f"{i:05d}.png"
            if not (raw / name).exists():
                px = np.array(row["pixels"].split(), dtype=np.uint8).reshape(48, 48)
                img = Image.fromarray(px, "L").convert("RGB")
                img.save(raw / name)
                canvas = Image.new("RGB", (320, 320), (128, 128, 128))
                canvas.paste(img.resize((192, 192), Image.BICUBIC), (64, 64))
                canvas.save(padded / name)
            names.append(name)
            gold.append(FER[int(row["emotion"])])
    return names, gold


def harness(folder: Path, mode: str, tag: str) -> dict:
    out = WORK / f"{tag}.json"
    subprocess.run(["node", str(REPO / "e2e" / "tools" / "face_eval.mjs"), str(folder), str(out), mode], check=True, cwd=REPO / "e2e")
    return json.loads(out.read_text())


def score(gold: list[str], pred: list[str], labels: list[str]) -> dict:
    rec = recall_score(gold, pred, labels=labels, average=None, zero_division=0)
    return {
        "n": len(gold),
        "accuracy": round(float(accuracy_score(gold, pred)), 4),
        "macro_f1": round(float(f1_score(gold, pred, labels=labels, average="macro", zero_division=0)), 4),
        "recall": {lab: round(float(r), 4) for lab, r in zip(labels, rec)},
        "confusion": confusion_matrix(gold, pred, labels=labels + ["no reading"]).tolist(),
        "predicted_share": {lab: round(pred.count(lab) / len(pred), 4) for lab in labels + ["no reading"]},
    }


def faceapi_preds(result: dict, names: list[str]) -> tuple[list[str], list[float]]:
    preds, confs = [], []
    for n in names:
        r = result["out"][n]
        if "faces" in r:
            preds.append("no reading")
            confs.append(0.0)
            continue
        top = max(FACEAPI_TO_FER, key=lambda k: r[k])
        preds.append(FACEAPI_TO_FER[top])
        confs.append(float(r[top]))
    return preds, confs


def main() -> None:
    names, gold7 = images()
    print(f"FER-2013 PrivateTest: {len(names)} images")
    keep = [i for i, g in enumerate(gold7) if g in TO_HEUR]
    gold4 = [TO_HEUR[gold7[i]] for i in keep]

    heur = harness(WORK / "raw", "--heuristic", "heuristic")
    pipe = harness(WORK / "padded", "--pipeline", "faceapi_pipeline")
    expr = harness(WORK / "raw", "--expression-only", "faceapi_expression")

    heur_pred = [heur["out"][names[i]]["emotion"] for i in keep]
    heur_conf = [heur["out"][names[i]]["confidence"] for i in keep]
    low_signal = sum(heur["out"][names[i]]["lowSignal"] for i in keep)

    results = {"set": "FER-2013 PrivateTest", "n_all": len(names), "n_subset": len(keep), "mapping_to_heuristic": TO_HEUR,
               "systems": {}}
    results["systems"]["team_heuristic"] = score(gold4, heur_pred, HEUR) | {"low_signal": int(low_signal),
                                                                            "_pred": heur_pred, "_conf": heur_conf}
    for tag, res in (("faceapi_pipeline", pipe), ("faceapi_expression_only", expr)):
        p7, c7 = faceapi_preds(res, names)
        p4 = [TO_HEUR.get(p7[i], "no reading" if p7[i] == "no reading" else "other") for i in keep]
        p4 = [p if p in HEUR or p == "no reading" else "no reading" for p in p4]  # a 'surprise' reading counts as wrong
        results["systems"][tag] = score(gold4, p4, HEUR) | {
            "seven_class": score(gold7, p7, FER), "_pred": p4, "_conf": [c7[i] for i in keep],
            "no_reading": sum(p == "no reading" for p in p7), "backend": res["backend"]}
    results["_gold"] = gold4
    save("face", results)
    for k, v in results["systems"].items():
        print(f"{k:24} 4-class acc {v['accuracy']:.3f} macro-F1 {v['macro_f1']:.3f} recall {v['recall']}"
              + (f"  7-class macro-F1 {v['seven_class']['macro_f1']:.3f}" if "seven_class" in v else ""))


if __name__ == "__main__":
    main()
