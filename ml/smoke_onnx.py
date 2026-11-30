"""M3 smoke test: run the exported emotion model with onnxruntime + tokenizers + numpy
only (no torch, no transformers), the same way the backend will.

Usage:
    python ml/smoke_onnx.py [MODEL_DIR] [sentence ...]
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

DEFAULT_DIR = Path(os.environ.get(
    "MINDGUARD_EMOTION_MODEL_DIR",
    Path(__file__).resolve().parent.parent / "backend" / "app" / "models" / "emotion"))
SENTENCES = [
    "I'm okay.",
    "Assignments are too much.",
    "I can't sleep.",
    "I don't feel like studying.",
    "I feel lonely.",
]


def main() -> None:
    model_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DIR
    sentences = sys.argv[2:] or SENTENCES
    cfg = json.loads((model_dir / "config.json").read_text())
    tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
    tok.enable_truncation(max_length=cfg["max_length"])
    sess = ort.InferenceSession(str(model_dir / "model.onnx"),
                                providers=["CPUExecutionProvider"])
    print(f"model {cfg['version']}  T={cfg['temperature']}  labels={cfg['labels']}")
    for text in sentences:
        enc = tok.encode(text)
        feeds = {"input_ids": np.array([enc.ids], dtype=np.int64),
                 "attention_mask": np.array([enc.attention_mask], dtype=np.int64)}
        logits = sess.run(["logits"], feeds)[0][0] / cfg["temperature"]
        p = np.exp(logits - logits.max())
        p /= p.sum()
        top = int(p.argmax())
        probs = " ".join(f"{lab}={p[i]:.3f}" for i, lab in enumerate(cfg["labels"]))
        print(f"{text!r:32} -> {cfg['labels'][top]:8} {p[top]:.3f}   [{probs}]")
    leaked = [m for m in ("torch", "transformers") if m in sys.modules]
    assert not leaked, f"smoke test imported {leaked}"
    print("ok: ran with onnxruntime + tokenizers + numpy only")


if __name__ == "__main__":
    main()
