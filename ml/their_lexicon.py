"""The team's text emotion classifier, exactly as the paper describes it (§4), for evaluation only.

Copied verbatim from shravani0765/MindGaurd_ django_backend/wellness/services.py (constants and
_analyze_text_heuristics, without the optional LLM step), with the authors' agreement; see NOTICE.
The web client (web/src/services/wellnessIntelligence.js) uses a slightly different lexicon; the
paper's equations (1)-(3) describe this backend one, so this is the one evaluated.

Do not import this from the app: MindGuard's own emotion model is backend/app/services/emotion.py.
"""

import re

EMOTION_SCORES = {
    "happy": 0.18,
    "calm": 0.12,
    "neutral": 0.42,
    "sad": 0.58,
    "fatigued": 0.66,
    "anxious": 0.78,
    "stressed": 0.9,
}

TEXT_RULES = {
    "stressed": [
        ("stress", 2.5),
        ("burnout", 3.2),
        ("deadline", 2.5),
        ("panic", 2.4),
        ("overwhelm", 3.0),
        ("overwhelmed", 3.0),
        ("pressure", 2.2),
        ("workload", 2.0),
        ("unmanageable", 2.4),
        ("unrealistic", 1.6),
    ],
    "anxious": [
        ("anxious", 3.0),
        ("worry", 2.0),
        ("nervous", 2.0),
        ("afraid", 2.1),
        ("scared", 2.4),
        ("racing thoughts", 2.8),
        ("presentation", 1.6),
    ],
    "fatigued": [
        ("tired", 2.5),
        ("exhausted", 3.1),
        ("drained", 2.8),
        ("heavy", 1.5),
        ("sleepy", 2.1),
        ("no energy", 2.9),
        ("worn out", 2.8),
    ],
    "happy": [
        ("happy", 2.8),
        ("great", 2.0),
        ("good", 1.5),
        ("grateful", 2.6),
        ("joy", 2.4),
        ("proud", 2.4),
        ("milestone", 2.3),
    ],
    "calm": [
        ("calm", 2.6),
        ("rested", 2.1),
        ("peaceful", 2.5),
        ("relaxed", 2.4),
        ("grounded", 2.4),
        ("steady", 1.7),
    ],
    "sad": [
        ("sad", 2.7),
        ("lonely", 2.8),
        ("alone", 2.5),
        ("empty", 2.4),
        ("numb", 2.3),
        ("low", 1.4),
    ],
}

INTENSIFIERS = ("very", "really", "extremely", "deeply", "so", "totally", "completely")
SOFTENERS = ("a bit", "a little", "kind of", "slightly", "somewhat")
MODE_WEIGHTS = {"text": 1.0, "voice": 1.05, "video": 0.95, "combo": 1.15}

TOPIC_FLAGS = {
    "workPressure": ("work", "deadline", "meeting", "boss", "presentation", "project", "task"),
    "sleepDepletion": ("sleep", "rest", "exhausted", "drained", "tired", "no energy"),
    "grounding": ("breathe", "breathing", "panic", "racing thoughts", "calm me down"),
    "celebration": ("proud", "milestone", "happy", "grateful", "achieved"),
    "loneliness": ("alone", "lonely", "isolated", "disconnected"),
    "heartbreak": (
        "breakup", "broke up", "break up", "ex ", "dumped", "left me", "cheated",
        "love failed", "love failure", "she left", "he left", "divorce", "rejected me",
        "heartbreak", "heart broken", "broken heart", "move on from her", "move on from him",
    ),
    "grief": ("passed away", "died", "death of", "lost my", "funeral", "no longer with us"),
    "selfHarm": ("hurt myself", "kill myself", "end it all", "want to disappear", "not worth living"),
}


def _apply_intensity(content, weight):
    multiplier = 1.0
    for word in INTENSIFIERS:
        if re.search(rf"\b{re.escape(word)}\b", content):
            multiplier += 0.1
    for phrase in SOFTENERS:
        if phrase in content:
            multiplier -= 0.08
    return weight * multiplier


def _clamp(value, minimum, maximum):
    return max(minimum, min(maximum, value))


def analyze(text):
    """(emotion, confidence, topic_flags), as _analyze_text_heuristics computes them."""
    scores, topic_flags = analyze_scores(text)
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    emotion = ranked[0][0]
    confidence = _clamp(0.58 + ((ranked[0][1] - ranked[1][1]) / 6), 0.58, 0.97)
    return emotion, round(confidence, 2), topic_flags


def analyze_scores(text):
    """The raw per-emotion score vector behind analyze() (eq. 1-2), and the topic flags."""
    lowered = (text or "").strip().lower()
    scores = {emotion: 0.45 for emotion in EMOTION_SCORES.keys()}
    scores["neutral"] += 0.6
    topic_flags = {flag: any(pattern in lowered for pattern in patterns) for flag, patterns in TOPIC_FLAGS.items()}

    for emotion, patterns in TEXT_RULES.items():
        for pattern, weight in patterns:
            if pattern in lowered:
                scores[emotion] += _apply_intensity(lowered, weight)

    if topic_flags["workPressure"]:
        scores["stressed"] += 0.9
    if topic_flags["sleepDepletion"]:
        scores["fatigued"] += 0.8
    if topic_flags["grounding"]:
        scores["anxious"] += 0.8
    if topic_flags["celebration"]:
        scores["happy"] += 0.8
    if topic_flags["loneliness"]:
        scores["sad"] += 0.9
    if topic_flags["heartbreak"]:
        scores["sad"] += 1.8
    if topic_flags["grief"]:
        scores["sad"] += 2.0
    if topic_flags["selfHarm"]:
        scores["stressed"] += 2.6
    return scores, topic_flags


def facial_scores(signals):
    """The score vector the team's backend gives a video check-in's facial measurements
    (_analyze_facial_signals in their services.py, verbatim): the client's reported emotion is a
    1.6 prior, then tension, fatigue and valence (0-100) each add to their emotions."""
    tension = _clamp(signals.get("tension", 20.0), 0.0, 100.0)
    fatigue = _clamp(signals.get("fatigue", 20.0), 0.0, 100.0)
    valence = _clamp(signals.get("valence", 60.0), 0.0, 100.0)
    reported = signals.get("emotion")
    scores = {emotion: 0.0 for emotion in EMOTION_SCORES}
    if reported:
        scores[reported] += 1.6
    scores["stressed"] += (tension / 100) * 2.4
    scores["fatigued"] += (fatigue / 100) * 2.4
    scores["happy"] += (valence / 100) * 1.8
    scores["sad"] += ((100 - valence) / 100) * 1.6
    scores["calm"] += ((100 - tension) / 100) * 1.2
    scores["neutral"] += 0.7
    return scores
