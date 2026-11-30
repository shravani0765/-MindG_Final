"""Per-message stress estimate on a 1-10 scale (design §5.1)."""

EMOTION_WEIGHTS = {"happy": 1.0, "normal": 2.0, "sad": 5.0, "angry": 5.0, "anxious": 6.0, "stressed": 7.0}
SIGNAL_BONUS = 1.5
SIGNAL_CAP = 3.0


def message_stress(probs: dict[str, float], signals: list[str]) -> float:
    base = sum(EMOTION_WEIGHTS[label] * p for label, p in probs.items() if label in EMOTION_WEIGHTS)
    bonus = min(SIGNAL_BONUS * len(set(signals)), SIGNAL_CAP)
    return round(min(10.0, max(1.0, base + bonus)), 1)
