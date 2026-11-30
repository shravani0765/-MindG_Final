"""Build the real-text negative sets used by the crisis classifier (from the emotion data splits).

Run with the backend venv (it uses the production crisis patterns), after ml/prepare_data.py:
    backend/.venv/bin/python ml/build_crisis_negatives.py

Writes to MINDGUARD_ML_HOME/data (default ~/.mindguard/ml/data):
  crisis_real_negatives_train.csv  12,000 real sentences from the emotion TRAIN split (any label,
                                   <= 40 words, rows the crisis patterns flag removed): training negatives
  crisis_real_negatives_val.csv    up to 3,000 sad/anxious/stressed/normal sentences from the VAL split
                                   (pattern-flagged removed): threshold selection in calibrate_crisis.py
  crisis_external_negatives.csv    1,500 sad/anxious/stressed/normal sentences from the TEST split
                                   (<= 40 words, not filtered): held-out false-alarm measurement
Seeded, so reruns reproduce the same files.
"""

import csv
import os
import random
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.services.crisis import CrisisDetector, load_patterns  # noqa: E402

ML_HOME = Path(os.environ.get("MINDGUARD_ML_HOME", Path.home() / ".mindguard" / "ml"))
DATA = ML_HOME / "data"
HARD_LABELS = ("sad", "anxious", "stressed", "normal")


def read(split: str) -> list[dict]:
    with (DATA / "processed" / f"{split}.csv").open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write(name: str, texts: list[str]) -> None:
    with (DATA / name).open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["text"])
        w.writerows([[t] for t in texts])
    print(f"{name}: {len(texts)} rows")


def main() -> None:
    det = CrisisDetector(load_patterns())
    short = lambda r: len(r["text"].split()) <= 40  # noqa: E731

    train = [r for r in read("train") if short(r)]
    random.Random(13).shuffle(train)
    write("crisis_real_negatives_train.csv",
          [r["text"] for r in train if det.check_patterns(r["text"]).level == "none"][:12000])

    val = [r for r in read("val") if r["label"] in HARD_LABELS and short(r)]
    random.Random(13).shuffle(val)
    write("crisis_real_negatives_val.csv",
          [r["text"] for r in val if det.check_patterns(r["text"]).level == "none"][:3000])

    test = [r for r in read("test") if r["label"] in HARD_LABELS and short(r)]
    idx = np.random.RandomState(13).permutation(len(test))[:1500]  # same draw as pandas .sample(random_state=13)
    write("crisis_external_negatives.csv", [test[i]["text"] for i in idx])


if __name__ == "__main__":
    main()
