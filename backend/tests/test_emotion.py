import math

import pytest

from app.config import get_settings
from app.services.emotion import LABELS, EmotionResult, LexiconEmotionClassifier, OnnxEmotionClassifier

# AC2: the documented test sentences (at least five) and their expected labels.
AC2_SENTENCES = [
    ("I feel lonely", "sad"),
    ("Assignments are too much", "stressed"),
    ("I'm okay", "normal"),
    ("I got the internship, I'm so happy!", "happy"),
    ("My roommate keeps eating my food and I'm furious", "angry"),
    ("I'm really nervous about my interview tomorrow", "anxious"),
]


def _check_shape(r: EmotionResult):
    assert set(r.probs) == set(LABELS)
    assert math.isclose(sum(r.probs.values()), 1.0, abs_tol=1e-6)
    assert r.confidence == max(r.probs.values())
    assert r.label == max(r.probs, key=r.probs.get)


@pytest.mark.parametrize("text,label", AC2_SENTENCES)
def test_fallback_labels(text, label):
    r = LexiconEmotionClassifier().predict(text)
    _check_shape(r)
    assert r.label == label


def test_fallback_unknown_text_is_normal():
    r = LexiconEmotionClassifier().predict("went to the market")
    assert r.label == "normal"


def test_certain_label():
    r = EmotionResult.certain("sad")
    assert r.label == "sad" and r.confidence == 1.0 and r.probs["happy"] == 0.0


_MODEL_DIR = get_settings().models_dir / "emotion"


@pytest.mark.skipif(not (_MODEL_DIR / "model.onnx").exists(), reason="emotion ONNX model not present")
@pytest.mark.parametrize("text,label", AC2_SENTENCES)
def test_onnx_model_ac2(text, label):
    clf = OnnxEmotionClassifier(_MODEL_DIR)
    r = clf.predict(text)
    _check_shape(r)
    assert r.label == label, f"{text!r}: got {r.label} ({r.probs})"
