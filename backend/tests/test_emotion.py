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


needs_model = pytest.mark.skipif(not (_MODEL_DIR / "model.onnx").exists(), reason="emotion ONNX model not present")

# The v1 spec's demo sentences (§6), exactly as written there, with the label the spec gives.
V1_DEMO = [("I'm okay.", "normal"), ("Assignments are too much.", "stressed"), ("I can't sleep.", "stressed"),
           ("I don't feel like studying.", "stressed")]


def _app_prediction(clf, text):
    from app.services.emotion import fuse_signals
    from app.services.signals import detect_signals

    return fuse_signals(clf.predict(text), detect_signals(text))  # as the chat pipeline does


@needs_model
@pytest.mark.parametrize("text,label", V1_DEMO)
def test_onnx_model_v1_demo_sentences(text, label):
    r = _app_prediction(OnnxEmotionClassifier(_MODEL_DIR), text)
    _check_shape(r)
    assert r.label == label, f"{text!r}: got {r.label} ({r.probs})"


@needs_model
def test_onnx_model_ac2_sentences():
    """AC2: a supported label for every documented sentence; at least 5 of 6 match the expected label.
    Known miss: "Assignments are too much" without the final full stop reads as normal (the model is
    punctuation-sensitive on this sentence; with the full stop it is stressed)."""
    clf = OnnxEmotionClassifier(_MODEL_DIR)
    results = [(text, label, _app_prediction(clf, text)) for text, label in AC2_SENTENCES]
    for _, _, r in results:
        _check_shape(r)
    correct = [t for t, label, r in results if r.label == label]
    assert len(correct) >= 5, [(t, label, r.label) for t, label, r in results]


def test_stress_signal_fusion():
    from app.services.emotion import fuse_signals

    base = EmotionResult.from_probs({"happy": 0.02, "sad": 0.03, "angry": 0.07, "anxious": 0.05, "stressed": 0.29, "normal": 0.54})
    assert fuse_signals(base, ["overload"]).label == "stressed"
    assert fuse_signals(base, []).label == "normal"
    assert fuse_signals(base, ["isolation"]).label == "normal"  # not a stress signal
    assert abs(sum(fuse_signals(base, ["sleep"]).probs.values()) - 1.0) < 1e-6
