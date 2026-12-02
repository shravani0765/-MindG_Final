"""Request models. Responses are plain dicts shaped per docs/plan.md "API response shapes"."""

import re
from datetime import date
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator

from app.services.emotion import LABELS
from app.services.fusion import FACE_LABELS, VOICE_LABELS

MAX_MESSAGE_CHARS = 2000
EmotionLabel = Literal["happy", "sad", "angry", "anxious", "stressed", "normal"]
assert set(EmotionLabel.__args__) == set(LABELS)  # type: ignore[attr-defined]

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _valid_tz(v: str | None) -> str | None:
    if v is None:
        return v
    try:
        ZoneInfo(v)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Unknown time zone")
    return v


def _valid_country(v: str | None) -> str | None:
    if v is None:
        return v
    if not re.fullmatch(r"[A-Za-z]{2}", v):
        raise ValueError("Country must be a 2-letter code")
    return v.upper()


class _Onboarding(BaseModel):
    age_confirmed: bool
    consent_version: str
    llm_consent: bool = False
    timezone: str | None = None
    country: str | None = None

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        return _valid_tz(v)

    @field_validator("country")
    @classmethod
    def _cc(cls, v: str | None) -> str | None:
        return _valid_country(v)


class RegisterIn(_Onboarding):
    email: str = Field(max_length=320)
    password: str = Field(min_length=8, max_length=200)
    display_name: str | None = Field(default=None, max_length=80)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL.match(v):
            raise ValueError("Enter a valid email address")
        return v


class AnonymousIn(_Onboarding):
    pass


class LoginIn(BaseModel):
    email: str | None = None
    password: str | None = None
    recovery_code: str | None = None


class SoundMixIn(BaseModel):
    """A saved mix (Library → Sounds): one nature or noise layer and one tone, each with its own volume."""

    model_config = ConfigDict(extra="forbid")
    nature: str | None = None
    nature_gain: float = Field(default=0.8, ge=0, le=1)
    tone: str | None = None
    tone_gain: float = Field(default=0.15, ge=0, le=1)

    @field_validator("nature")
    @classmethod
    def _nature(cls, v):
        return _layer_of_kind(v, ("nature", "noise"))

    @field_validator("tone")
    @classmethod
    def _tone(cls, v):
        return _layer_of_kind(v, ("tone", "binaural"))


def _layer_of_kind(v: str | None, kinds: tuple[str, ...]) -> str | None:
    if v is None:
        return None
    from app.services.catalog import load_soundscapes

    layer = load_soundscapes()["layers"].get(v)
    if layer is None or layer["kind"] not in kinds:
        raise ValueError(f"unknown {' or '.join(kinds)} layer")
    return v


class SettingsPatch(BaseModel):
    theme: Literal["calm", "focus", "night", "sanctuary"] | None = None
    country: str | None = None
    timezone: str | None = None
    content_prefs: list[Literal["motivation", "comedy", "calm", "sleep"]] | None = None
    llm_opt_in: bool | None = None
    voice_enabled: bool | None = None
    face_enabled: bool | None = None
    sound_autoplay: bool | None = None
    sound_mix: SoundMixIn | None = None  # explicit null clears the saved mix
    exercise_sound_cues: bool | None = None
    reply_language: str | None = None
    warmth: int | None = Field(default=None, ge=0, le=100)
    speak_replies: bool | None = None
    comfort_mode: bool | None = None
    # Merged one mood at a time (a null value goes back to the suggestion); explicit null clears all.
    sound_moods: dict[str, str | None] | None = None
    sound_volume: float | None = Field(default=None, ge=0, le=1)

    @field_validator("sound_volume", "warmth", mode="before")
    @classmethod
    def _no_bools(cls, v):
        if isinstance(v, bool):  # JSON true would otherwise be stored as 1
            raise ValueError("must be a number")
        return v
    sound_timer: Literal[0, 2, 5, 10, 20] | None = None

    @field_validator("sound_moods")
    @classmethod
    def _sound_moods(cls, v: dict[str, str | None] | None) -> dict[str, str | None] | None:
        if v is None:
            return None
        from app.services.catalog import load_soundscapes

        presets = {p["id"] for p in load_soundscapes()["presets"]}
        bad = [k for k, p in v.items() if k not in LABELS or (p is not None and p not in presets)]
        if bad:
            raise ValueError(f"unknown mood or sound: {', '.join(bad)}")
        return v
    tts_voice: Literal["af_heart", "af_bella", "bf_emma", "am_michael"] | None = None

    @field_validator("reply_language")
    @classmethod
    def _lang(cls, v: str | None) -> str | None:
        from app.services.reply.register import language_ids

        if v is not None and v not in language_ids():
            raise ValueError("unknown reply language")
        return v
    retention_days: Literal[30, 90] | None = None  # explicit null = keep until deleted
    display_name: str | None = Field(default=None, max_length=80)

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        return _valid_tz(v)

    @field_validator("country")
    @classmethod
    def _cc(cls, v: str | None) -> str | None:
        return _valid_country(v)


def _distribution(v: dict[str, float] | None, labels: tuple[str, ...]) -> dict[str, float] | None:
    if v is None:
        return None
    if set(v) != set(labels):
        raise ValueError(f"expected exactly these keys: {', '.join(labels)}")
    if any(not (0.0 <= x <= 1.0) for x in v.values()):
        raise ValueError("each probability must be between 0 and 1")
    if not 0.98 <= sum(v.values()) <= 1.02:
        raise ValueError("probabilities must add up to 1")
    return {k: float(v[k]) for k in labels}


class ModalitiesIn(BaseModel):
    """Optional readings sent with a check-in: face from the browser, voice tone from /api/voice/transcribe."""

    model_config = ConfigDict(extra="forbid")
    face: dict[str, float] | None = None
    voice: dict[str, float] | None = None

    @field_validator("face")
    @classmethod
    def _face(cls, v):
        return _distribution(v, FACE_LABELS)

    @field_validator("voice")
    @classmethod
    def _voice(cls, v):
        return _distribution(v, VOICE_LABELS)


class ChatIn(BaseModel):
    text: str
    modalities: ModalitiesIn | None = None
    intensity: StrictInt | None = Field(default=None, ge=1, le=5)  # optional "how strong is it", 1-5

    @field_validator("text")
    @classmethod
    def _text(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Message is empty")
        if len(v) > MAX_MESSAGE_CHARS:
            raise ValueError("Message is too long (2,000 characters max)")
        return v


class FeedbackIn(BaseModel):
    correct: bool
    label: EmotionLabel | None = None


class CheckinIn(BaseModel):
    mood: EmotionLabel | None = None
    stress_level: float | None = Field(default=None, ge=1, le=10)
    sleep_hours: float | None = Field(default=None, ge=0, le=24)


class RecStatusIn(BaseModel):
    status: Literal["accepted", "dismissed", "completed"]


class ConfirmIn(BaseModel):
    confirm: str


class DevCheckinIn(ChatIn):
    date: date
    stress_level: float | None = Field(default=None, ge=1, le=10)  # optional manual stress for that day


class CrisisCheckIn(BaseModel):
    answer: Literal["yes", "no"]
