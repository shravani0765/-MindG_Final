"""Shared constants and paths for the MindGuard ML pipeline.

Large files (raw downloads, the Hugging Face cache, processed splits and
checkpoints) live outside the repo, under MINDGUARD_ML_HOME
(default ~/.mindguard/ml). Small outputs (reports, the check-in eval set)
live in the repo under ml/.
"""

from __future__ import annotations

import os
import random
from pathlib import Path

LABELS = ["happy", "sad", "angry", "anxious", "stressed", "normal"]
LABEL2ID = {label: i for i, label in enumerate(LABELS)}

ML_DIR = Path(__file__).resolve().parent
ML_HOME = Path(os.environ.get("MINDGUARD_ML_HOME", Path.home() / ".mindguard" / "ml"))
RAW_DIR = Path(os.environ.get("MINDGUARD_RAW_DIR", ML_HOME / "raw"))
DATA_DIR = Path(os.environ.get("MINDGUARD_DATA_DIR", ML_HOME / "data" / "processed"))
CKPT_DIR = Path(os.environ.get("MINDGUARD_CKPT_DIR", ML_HOME / "checkpoints"))
REPORTS_DIR = ML_DIR / "reports"
CHECKINS_CSV = ML_DIR / "eval" / "checkins.csv"

# The HF cache goes under ML_HOME unless the caller set HF_HOME already.
os.environ.setdefault("HF_HOME", str(ML_HOME / "hf"))

SEED = 13


def seed_everything(seed: int = SEED) -> None:
    random.seed(seed)
    try:
        import numpy as np

        np.random.seed(seed)
    except ImportError:
        pass
    try:
        import torch

        torch.manual_seed(seed)
    except ImportError:
        pass


def load_split(name: str):
    """Load a processed split (train/val/test) or 'checkins' as a DataFrame."""
    import pandas as pd

    path = CHECKINS_CSV if name == "checkins" else DATA_DIR / f"{name}.csv"
    df = pd.read_csv(path, keep_default_na=False)
    unknown = set(df["label"]) - set(LABELS)
    if unknown:
        raise ValueError(f"{path}: unknown labels {unknown}")
    if "source" not in df.columns:
        df["source"] = name
    return df
