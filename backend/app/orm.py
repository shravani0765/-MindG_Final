"""ORM tables (design §9). Message text is stored encrypted in ChatMessage.text_enc."""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Date, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base, UTCDateTime


def uid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _user_fk() -> ForeignKey:
    return ForeignKey("users.id", ondelete="CASCADE")


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    email: Mapped[str | None] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    recovery_code_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    display_name: Mapped[str | None] = mapped_column(String(80))
    age_confirmed_at: Mapped[datetime] = mapped_column(UTCDateTime)
    country: Mapped[str] = mapped_column(String(2), default="IN")
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    theme: Mapped[str] = mapped_column(String(16), default="calm")
    content_prefs: Mapped[list] = mapped_column(JSON, default=list)
    llm_opt_in: Mapped[bool] = mapped_column(Boolean, default=False)
    retention_days: Mapped[int | None] = mapped_column(Integer)
    camera_permission: Mapped[bool] = mapped_column(Boolean, default=False)  # face check-ins on (design §4.6)
    mic_permission: Mapped[bool] = mapped_column(Boolean, default=False)  # voice check-ins on
    sound_autoplay: Mapped[bool | None] = mapped_column(Boolean)  # play the suggested sound on send (default off)
    sound_mix: Mapped[dict | None] = mapped_column(JSON)  # the user's saved mix: one nature layer + one tone
    exercise_sound_cues: Mapped[bool | None] = mapped_column(Boolean)  # chimes in breathing/grounding (default off)
    reply_language: Mapped[str | None] = mapped_column(String(8))  # register id from data/registers.yaml; None = plain English
    warmth: Mapped[int | None] = mapped_column(Integer)  # 0-100 register slider; None = 45 (friendly)
    speak_replies: Mapped[bool | None] = mapped_column(Boolean)  # read normal replies aloud (default off)
    tts_voice: Mapped[str | None] = mapped_column(String(16))  # Kokoro voice id; None = af_heart
    comfort_mode: Mapped[bool | None] = mapped_column(Boolean)  # sound + amber theme on hard check-ins (default off)
    sound_moods: Mapped[dict | None] = mapped_column(JSON)  # the user's sound for each mood, overriding the defaults
    sound_volume: Mapped[float | None] = mapped_column(Float)  # default volume 0-1 (None = 0.6)
    sound_timer: Mapped[int | None] = mapped_column(Integer)  # default sleep timer in minutes (None/0 = none)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ConsentRecord(Base):
    __tablename__ = "consent_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36), _user_fk(), index=True)
    version: Mapped[str] = mapped_column(String(32))
    purposes: Mapped[list] = mapped_column(JSON)
    granted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    withdrawn_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class AuthSession(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256 of the cookie token
    user_id: Mapped[str] = mapped_column(String(36), _user_fk(), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36), _user_fk(), index=True)
    role: Mapped[str] = mapped_column(String(10))  # user | assistant
    text_enc: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    local_date: Mapped[date] = mapped_column(Date, index=True)
    detected_emotion: Mapped[str | None] = mapped_column(String(16))
    confidence: Mapped[float | None] = mapped_column(Float)
    probs: Mapped[dict | None] = mapped_column(JSON)
    user_label: Mapped[str | None] = mapped_column(String(16))
    stress_estimate: Mapped[float | None] = mapped_column(Float)
    signals: Mapped[list] = mapped_column(JSON, default=list)
    crisis_level: Mapped[str] = mapped_column(String(10), default="none")
    reply_provider: Mapped[str | None] = mapped_column(String(16))
    reply_kind: Mapped[str | None] = mapped_column(String(10))
    template_id: Mapped[str | None] = mapped_column(String(64))
    modalities: Mapped[dict | None] = mapped_column(JSON)  # face/voice breakdown when used (design §4.6)
    intensity: Mapped[int | None] = mapped_column(Integer)  # optional self-rated strength 1-5 (roadmap V4)


class MoodLog(Base):
    __tablename__ = "mood_logs"
    __table_args__ = (UniqueConstraint("user_id", "date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36), _user_fk(), index=True)
    date: Mapped[date] = mapped_column(Date)
    mood: Mapped[str | None] = mapped_column(String(16))
    stress_level: Mapped[float | None] = mapped_column(Float)
    sleep_hours: Mapped[float | None] = mapped_column(Float)
    signals: Mapped[list] = mapped_column(JSON, default=list)
    checkins: Mapped[int] = mapped_column(Integer, default=0)
    manual_mood: Mapped[str | None] = mapped_column(String(16))
    manual_stress: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(8), default="auto")  # auto | manual
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class BurnoutPrediction(Base):
    __tablename__ = "burnout_predictions"
    __table_args__ = (UniqueConstraint("user_id", "date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36), _user_fk(), index=True)
    date: Mapped[date] = mapped_column(Date)
    risk_level: Mapped[str] = mapped_column(String(8))
    insufficient: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str] = mapped_column(Text)
    factors: Mapped[list] = mapped_column(JSON, default=list)


class Recommendation(Base):
    __tablename__ = "recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36), _user_fk(), index=True)
    message_id: Mapped[str | None] = mapped_column(String(36))
    emotion: Mapped[str | None] = mapped_column(String(16))
    risk_level: Mapped[str | None] = mapped_column(String(8))
    type: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    content_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="shown")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class CrisisEvent(Base):
    __tablename__ = "crisis_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    user_id: Mapped[str] = mapped_column(String(36), _user_fk(), index=True)
    message_id: Mapped[str | None] = mapped_column(String(36))
    level: Mapped[str] = mapped_column(String(10))
    layer: Mapped[str | None] = mapped_column(String(16))
    tier: Mapped[str] = mapped_column(String(8), default="screen")  # screen | check
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    acknowledged_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
