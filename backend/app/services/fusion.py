"""Late fusion of the words with optional face and voice-tone readings (design §4.6).

Each modality gives a probability distribution over its own classes:
  text   the app's six labels (emotion model + stress-signal fusion)
  face   seven expression classes, read in the browser; only these numbers reach the server
  voice  four tone classes from the speech emotion model (neu, hap, ang, sad)

Face and voice are mapped onto the app's labels. Labels a modality cannot observe (face has no
"stressed"; voice has no "anxious" or "stressed") take the text model's probability, so a modality
never votes on something it cannot see. A face reading counts only when it reads distress (sad,
angry or anxious), and only if the result is not lighter than the words alone (happy < normal < any
heavy feeling): it can raise concern, never lower it. The fused distribution is a weighted average in which the
words always carry at least 70% of the weight (people smile at cameras; tone is a rough guess). Crisis detection never uses face or voice.
"""

import numpy as np

from app.services.emotion import LABELS, EmotionResult, _round_probs

FACE_LABELS = ("neutral", "happy", "sad", "angry", "fearful", "disgusted", "surprised")
VOICE_LABELS = ("neu", "hap", "ang", "sad")

# "surprised" has no counterpart (it can be good or bad news), so it is dropped and the rest renormalised.
FACE_MAP = {"neutral": "normal", "happy": "happy", "sad": "sad", "angry": "angry", "disgusted": "angry", "fearful": "anxious"}
VOICE_MAP = {"neu": "normal", "hap": "happy", "ang": "angry", "sad": "sad"}

# Face is raise-only (ml/reports/face_report.md): when it reads sad, angry or fearful it is usually
# right, but fearful and sad faces are often read as neutral, so a reading that looks "fine" is
# ignored rather than allowed to pull distress towards normal or happy. Same rule as the crisis layers.
DISTRESS = frozenset({"sad", "angry", "anxious"})
RAISE_ONLY = frozenset({"face"})
WEIGHTS = {"text": 0.7, "face": 0.15, "voice": 0.15}  # words: 70% with both, 82% with one
MIN_EVIDENCE = 0.05  # a reading that puts less mass than this on mappable classes is ignored
# How light a label is, for the raise-only check: every other label (sad, angry, anxious, stressed) is 2.
# A distressed face still carries some neutral mass, which could otherwise tip a close call from
# anxious to normal (seen on MELD, ml/reports/paper_evaluation.md); such a face is dropped instead.
LIGHTNESS = {"happy": 0, "normal": 1}


def _heaviness(label: str) -> int:
    return LIGHTNESS.get(label, 2)


def _mapped(raw: dict[str, float], mapping: dict[str, str]) -> tuple[dict[str, float], float] | None:
    """The reading on the app's labels, and its coverage: the share of the reading that mapped.

    Coverage scales the reading's weight, so a face that is 94% "surprised" (no counterpart) counts
    for 6% of a face's weight instead of being renormalised into a confident vote.
    """
    out: dict[str, float] = {}
    for src, dst in mapping.items():
        out[dst] = out.get(dst, 0.0) + max(0.0, float(raw.get(src, 0.0)))
    mapped = sum(out.values())
    total = sum(max(0.0, float(v)) for v in raw.values())
    if mapped < MIN_EVIDENCE or total <= 0:
        return None
    return {k: v / mapped for k, v in out.items()}, min(1.0, mapped / total)


def map_face(raw: dict[str, float]) -> dict[str, float] | None:
    m = _mapped(raw, FACE_MAP)
    return m[0] if m else None


def map_voice(raw: dict[str, float]) -> dict[str, float] | None:
    m = _mapped(raw, VOICE_MAP)
    return m[0] if m else None


def _defer_to_text(partial: dict[str, float], text: dict[str, float]) -> dict[str, float]:
    unseen = [k for k in LABELS if k not in partial]
    unseen_mass = sum(text[k] for k in unseen)
    full = {k: text[k] for k in unseen}
    full.update({k: v * (1.0 - unseen_mass) for k, v in partial.items()})
    return full


def _summary(probs: dict[str, float]) -> dict:
    label = max(probs, key=lambda k: probs[k])
    return {"label": label, "confidence": round(probs[label], 4), "probs": {k: round(v, 4) for k, v in probs.items()}}


def _combine(text: EmotionResult, readings: dict[str, dict[str, float]], coverage: dict[str, float]) -> tuple[EmotionResult, dict[str, float]]:
    weights = {"text": WEIGHTS["text"], **{k: WEIGHTS[k] * coverage[k] for k in readings}}
    total = sum(weights.values())
    weights = {k: v / total for k, v in weights.items()}
    fused = np.zeros(len(LABELS))
    fused += weights["text"] * np.array([text.probs[k] for k in LABELS])
    for name, partial in readings.items():
        full = _defer_to_text(partial, text.probs)
        fused += weights[name] * np.array([full[k] for k in LABELS])
    return EmotionResult.from_probs(_round_probs(fused / fused.sum())), weights


def fuse_modalities(
    text: EmotionResult, face: dict[str, float] | None, voice: dict[str, float] | None
) -> tuple[EmotionResult, dict | None]:
    """Returns the fused result and a per-modality breakdown (None when only the words were used)."""
    readings: dict[str, dict[str, float]] = {}
    coverage: dict[str, float] = {}
    for name, raw, mapping in (("face", face, FACE_MAP), ("voice", voice, VOICE_MAP)):
        if raw is None or (m := _mapped(raw, mapping)) is None:
            continue
        if name in RAISE_ONLY and max(m[0], key=lambda k: m[0][k]) not in DISTRESS:
            continue
        readings[name], coverage[name] = m
    if not readings:
        return text, None
    result, weights = _combine(text, readings, coverage)
    if any(n in RAISE_ONLY for n in readings) and _heaviness(result.label) < _heaviness(text.label):
        readings = {k: v for k, v in readings.items() if k not in RAISE_ONLY}
        if not readings:
            return text, None
        result, weights = _combine(text, readings, coverage)

    parts: dict = {"text": _summary(text.probs), "weights": {k: round(v, 4) for k, v in weights.items()}}
    for name, partial in readings.items():
        parts[name] = _summary(partial)
    return result, parts
