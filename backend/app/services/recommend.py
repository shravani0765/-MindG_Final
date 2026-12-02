"""One recommendation at a time (design §7), plus the guarded comedy offer (G5)."""

from dataclasses import dataclass

from app.services.catalog import load_soundscapes
from app.services.emotion import LABELS as MOOD_LABELS
from app.services.risk import RiskResult


@dataclass
class RecItem:
    type: str
    title: str
    body: str
    content_id: str | None


LIBRARY: dict[str, RecItem] = {
    "rest": RecItem("rest", "Take a real break",
                    "Your recent check-ins suggest a lot of strain. A proper break can help: food, water, daylight or rest. "
                    "Talking to someone you trust or a counsellor is a good idea too.", "ex-rest"),
    "sleep": RecItem("sleep", "Wind down for sleep",
                     "Try Night mode and a short wind-down: dim the screen, slow your breathing and let today go for now.",
                     "ex-sleep"),
    "breathing": RecItem("breathing", "Two minutes of slow breathing",
                         "Breathe in for 4 seconds and out for 6, for two minutes. It can take the edge off.", "ex-breathing"),
    "grounding": RecItem("grounding", "5-4-3-2-1 grounding",
                         "Name 5 things you can see, 4 you can feel, 3 you can hear, 2 you can smell and 1 you can taste.",
                         "ex-grounding"),
    "two_minute_start": RecItem("two_minute_start", "The two-minute start",
                                "Pick the smallest piece of the task and do it for just two minutes. Stopping after that is allowed.",
                                "ex-two-minute-start"),
    "reach_out": RecItem("reach_out", "Reach out to someone",
                         "A short message to someone you feel safe with can help, even just 'Can we talk later?'.",
                         "ex-reach-out"),
    "journal": RecItem("journal", "Write it down",
                       "Try writing three lines about what's on your mind. Nobody else will see it.", "ex-journal"),
    "cooldown": RecItem("cooldown", "Cool down",
                        "Breathe out slowly a few times, then take a five-minute walk if you can.", "ex-cooldown"),
}

COMEDY_OFFER = RecItem("comedy", "Need a one-minute laugh break?",
                       "A short, light clip or joke. Only if you feel like it.", None)

COMEDY_BLOCKING_SIGNALS = {"hopelessness", "isolation"}


@dataclass
class RecPlan:
    primary: RecItem | None
    comedy_offer: RecItem | None
    counsellor: bool


def _candidates(emotion: str, signals: list[str], risk: RiskResult) -> list[str]:
    out: list[str] = []
    # Specific help beats generic: someone who can't sleep gets the wind-down first, even at High risk
    # (the counsellor card is shown at High risk regardless).
    if "sleep" in signals:
        out.append("sleep")
    if risk.level == "High":
        out.append("rest")
    if emotion == "stressed":
        out.append("breathing")
    if emotion == "anxious":
        out.append("grounding")
    if "low_motivation" in signals:
        out.append("two_minute_start")
    if "isolation" in signals:
        out.append("reach_out")
    if emotion == "sad":
        out.append("journal")
    if emotion == "angry":
        out.append("cooldown")
    if out and emotion in ("stressed", "anxious", "sad", "angry") and "breathing" not in out:
        out.append("breathing")  # fallback if the first choices were dismissed
    return out


def recommend(
    emotion: str,
    signals: list[str],
    risk: RiskResult,
    crisis_within_72h: bool,
    dismissed_24h: set[str],
) -> RecPlan:
    primary = next((LIBRARY[c] for c in _candidates(emotion, signals, risk) if c not in dismissed_24h), None)
    comedy_ok = (
        emotion in ("stressed", "anxious")
        and risk.level in ("Medium", "High")
        and not crisis_within_72h
        and not (COMEDY_BLOCKING_SIGNALS & set(signals))
        and "comedy" not in dismissed_24h
    )
    return RecPlan(primary=primary, comedy_offer=COMEDY_OFFER if comedy_ok else None, counsellor=risk.level == "High")


HEAVY = ("sad", "angry", "anxious", "stressed")


def valid_sound_moods(moods: object) -> dict[str, str]:
    """The stored per-mood sounds that still make sense: known moods mapped to presets that still
    exist. A preset later removed from the catalogue is simply forgotten (the mood's default applies)."""
    if not isinstance(moods, dict):
        return {}
    presets = {p["id"] for p in load_soundscapes()["presets"]}
    return {k: v for k, v in moods.items() if k in MOOD_LABELS and isinstance(v, str) and v in presets}


def sound_for(emotion: str, signals: list[str], intensity: int | None = None, overrides: dict | None = None) -> dict | None:
    """A calming sound to suggest alongside the reply (roadmap V1). Separate from the one recommendation:
    a sound is optional background, so every mood gets one, including happy and normal.

    In order: a sleep signal picks a sleep-friendly preset; then the user's own choice for this mood
    (Settings); then, for a heavy mood, the self-rated strength (roadmap V4): 4-5 picks deep, even
    brown noise, 1-2 something lighter; otherwise the mood's default. Never called on crisis, check or
    support turns (pipeline returns before it)."""
    data = load_soundscapes()
    preset_id = next((data["signals"][s] for s in signals if s in data.get("signals", {})), None)
    if preset_id is None:
        preset_id = valid_sound_moods(overrides).get(emotion)
    if preset_id is None and intensity is not None and emotion in HEAVY:
        preset_id = "brown-432" if intensity >= 4 else "forest-focus" if intensity <= 2 else None
    preset_id = preset_id or data["moods"].get(emotion)
    preset = next((p for p in data["presets"] if p["id"] == preset_id), None)
    return {"id": preset["id"], "label": preset["label"]} if preset else None
