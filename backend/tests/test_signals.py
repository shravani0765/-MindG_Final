import pytest

from app.services.signals import SIGNALS, detect_signals
from app.services.stress import message_stress


@pytest.mark.parametrize(
    "text,expected",
    [
        ("I can't sleep", ["sleep"]),
        ("I can’t sleep at all", ["sleep"]),
        ("Assignments are too much", ["overload"]),
        ("I don't feel like studying", ["low_motivation"]),
        ("I'm okay", []),
        ("I feel so alone and nothing will ever change", ["isolation", "hopelessness"]),
        ("Exhausted and overwhelmed with deadlines", ["exhaustion", "overload"]),
        ("Had a great day with friends", []),
    ],
)
def test_detect_signals(text, expected):
    assert detect_signals(text) == expected


def test_signals_order_is_canonical():
    found = detect_signals("hopeless, lonely, can't focus, so tired, too much work, no sleep")
    assert found == [s for s in SIGNALS if s in found]
    assert set(found) == set(SIGNALS)


def _probs(**kw):
    base = {k: 0.0 for k in ("happy", "sad", "angry", "anxious", "stressed", "normal")}
    base.update(kw)
    return base


def test_message_stress_bounds():
    assert message_stress(_probs(stressed=1.0), ["sleep", "overload", "exhaustion"]) == 10.0
    assert message_stress(_probs(happy=1.0), []) == 1.0


def test_message_stress_weights_and_signal_cap():
    assert message_stress(_probs(normal=1.0), []) == 2.0
    assert message_stress(_probs(stressed=0.5, normal=0.5), []) == 4.5
    # +1.5 per signal, capped at +3
    assert message_stress(_probs(sad=1.0), ["sleep"]) == 6.5
    assert message_stress(_probs(sad=1.0), ["sleep", "isolation", "hopelessness"]) == 8.0
