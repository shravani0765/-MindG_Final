"""Text emotion estimate (design §4).

The release classifier is a fine-tuned transformer exported to ONNX (see ml/). When the
model files are absent (fresh checkout, unit tests) a small keyword classifier stands in,
so the app always runs; a warning is logged once.
"""

import json
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Protocol

import numpy as np

from app.config import get_settings
from app.services.signals import basic_normalize

log = logging.getLogger(__name__)

LABELS = ("happy", "sad", "angry", "anxious", "stressed", "normal")


@dataclass
class EmotionResult:
    label: str
    confidence: float
    probs: dict[str, float]

    @classmethod
    def from_probs(cls, probs: dict[str, float]) -> "EmotionResult":
        label = max(LABELS, key=lambda k: probs[k])
        return cls(label=label, confidence=round(probs[label], 4), probs=probs)

    @classmethod
    def certain(cls, label: str) -> "EmotionResult":
        """A user-confirmed label: all probability on it."""
        return cls.from_probs({k: (1.0 if k == label else 0.0) for k in LABELS})


class EmotionClassifier(Protocol):
    name: str

    def predict(self, text: str) -> EmotionResult: ...


def _softmax(x: np.ndarray) -> np.ndarray:
    z = x - x.max()
    e = np.exp(z)
    return e / e.sum()


def _round_probs(p: np.ndarray) -> dict[str, float]:
    probs = {label: float(v) for label, v in zip(LABELS, p)}
    # keep an exact sum of 1.0 after rounding by assigning the residual to the top label
    rounded = {k: round(v, 4) for k, v in probs.items()}
    top = max(rounded, key=lambda k: rounded[k])
    rounded[top] = round(rounded[top] + (1.0 - sum(rounded.values())), 4)
    return rounded


class OnnxEmotionClassifier:
    def __init__(self, model_dir: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        cfg = json.loads((model_dir / "config.json").read_text())
        if tuple(cfg["labels"]) != LABELS:
            raise ValueError(f"model labels {cfg['labels']} != {LABELS}")
        self.temperature = float(cfg.get("temperature", 1.0))
        self.version = cfg.get("version", "unknown")
        self.name = f"onnx:{self.version}"
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=int(cfg.get("max_length", 128)))
        self.tokenizer.no_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.session = ort.InferenceSession(
            str(model_dir / "model.onnx"), sess_options=opts, providers=["CPUExecutionProvider"]
        )

    def predict(self, text: str) -> EmotionResult:
        enc = self.tokenizer.encode(text)
        feeds = {
            "input_ids": np.array([enc.ids], dtype=np.int64),
            "attention_mask": np.array([enc.attention_mask], dtype=np.int64),
        }
        (logits,) = self.session.run(["logits"], feeds)
        return EmotionResult.from_probs(_round_probs(_softmax(logits[0] / self.temperature)))


_LEXICON: dict[str, list[str]] = {
    "happy": [r"happy", r"great", r"good day", r"excited", r"glad", r"joy\w*", r"grateful", r"thankful",
              r"awesome", r"amazing", r"proud", r"relieved", r"wonderful", r"fantastic", r"yay", r"cheerful",
              r"love (it|this|my)", r"went well", r"passed", r"got (the|an?) (job|offer|placement)"],
    "sad": [r"sad", r"lonely", r"alone", r"down", r"depressed", r"cry\w*", r"upset", r"hurt", r"heartbroken",
            r"miss (him|her|them|home|my)", r"empty", r"hopeless", r"unhappy", r"gloomy", r"worthless",
            r"feel(ing)? low", r"disappointed", r"failed"],
    "angry": [r"angry", r"furious", r"mad at", r"annoyed", r"irritated", r"frustrat\w*", r"hate", r"pissed",
              r"rage", r"fed up", r"unfair"],
    "anxious": [r"anxious", r"anxiety", r"nervous", r"worr(y|ied|ying)", r"scared", r"afraid", r"fear\w*",
                r"panic\w*", r"uneasy", r"tense", r"restless", r"dread\w*", r"what if"],
    "stressed": [r"stress\w*", r"pressure", r"too much", r"too many", r"overwhelm\w*", r"deadlines?",
                 r"workload", r"so much (work|to do)", r"burn(t|ed)? ?out", r"exhausted", r"swamped",
                 r"no time", r"piling up", r"can'?t keep up", r"hectic"],
    "normal": [r"okay", r"ok", r"fine", r"alright", r"all right", r"normal", r"nothing much", r"usual",
               r"meh", r"so-so", r"not bad"],
}


class LexiconEmotionClassifier:
    """Keyword fallback. Low confidence by construction; never the release model."""

    name = "lexicon-fallback"

    def __init__(self) -> None:
        self._pats = {k: [re.compile(rf"\b{p}\b") for p in v] for k, v in _LEXICON.items()}
        self._negated_happy = re.compile(r"\bnot (feeling |very |so |that )?(happy|great|good|okay|ok|fine)\b")

    def predict(self, text: str) -> EmotionResult:
        norm = basic_normalize(text)
        scores = {k: float(sum(1 for p in pats if p.search(norm))) for k, pats in self._pats.items()}
        if self._negated_happy.search(norm):
            scores["sad"] += 1.0
            scores["happy"] = 0.0
            scores["normal"] = 0.0
        total = sum(scores.values())
        if total == 0:
            raw = np.array([0.06, 0.06, 0.06, 0.06, 0.06, 0.70])
        else:
            raw = np.array([scores[k] + 0.05 for k in LABELS])
            raw = raw / raw.sum()
        return EmotionResult.from_probs(_round_probs(raw))


STRESS_SIGNALS = {"overload", "exhaustion", "sleep", "low_motivation"}
STRESS_SIGNAL_FACTOR = 2.0


def fuse_signals(result: EmotionResult, signals: list[str]) -> EmotionResult:
    """Explicit workload, exhaustion, sleep or motivation phrases (the signal lexicon) are evidence of
    stress: multiply p(stressed) by 2 and renormalise. On the held-out check-ins this lifts macro-F1
    0.928 -> 0.934 with no change on the public test split (ml/reports/emotion_report.md)."""
    if not (STRESS_SIGNALS & set(signals)):
        return result
    p = dict(result.probs)
    p["stressed"] *= STRESS_SIGNAL_FACTOR
    z = sum(p.values())
    return EmotionResult.from_probs(_round_probs(np.array([p[k] / z for k in LABELS])))


@lru_cache
def get_emotion_classifier() -> EmotionClassifier:
    model_dir = get_settings().models_dir / "emotion"
    if (model_dir / "model.onnx").exists():
        try:
            clf = OnnxEmotionClassifier(model_dir)
            log.info("emotion model loaded: %s", clf.name)
            return clf
        except Exception:  # pragma: no cover - logged, then fall back
            log.exception("failed to load ONNX emotion model; using keyword fallback")
    else:
        log.warning("no emotion model at %s; using keyword fallback (run scripts/fetch_models.py)", model_dir)
    return LexiconEmotionClassifier()
