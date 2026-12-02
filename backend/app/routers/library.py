"""Content library, crisis resources and public metadata."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.config import CONSENT_VERSION, DISCLAIMER, get_settings
from app.db import get_db
from app.orm import CrisisEvent, User
from app.schemas import CrisisCheckIn
from app.services.catalog import content_by_id, load_content, load_resources, load_soundscapes, supported_countries
from app.services import voice as voicesvc
from app.services.crisis import get_crisis_detector
from app.services.emotion import get_emotion_classifier

router = APIRouter(prefix="/api", tags=["library"])


@router.get("/health")
def health():
    return {"ok": True}


@router.get("/meta")
def meta():
    return {
        "disclaimer": DISCLAIMER,
        "consent_version": CONSENT_VERSION,
        "countries": supported_countries(),
        "llm_available": get_settings().llm_available,
        "emotion_model": get_emotion_classifier().name,
        "demo_mode": get_settings().mindguard_demo_mode,
        "models": model_status(),
    }


def model_status() -> dict:
    """What is actually loaded. Without `make models` the app still runs, on fallbacks: the emotion
    model on a keyword list and crisis detection on patterns (plus MiniLM if present)."""
    return {
        "emotion": "trained" if get_emotion_classifier().name.startswith("onnx:") else "keyword",
        "crisis": get_crisis_detector().mode,
        "speech_to_text": voicesvc.get_voice_service() is not None,
    }


@router.get("/registers")
def reply_registers():
    """Reply languages and warmth tiers for the Settings picker, with an example opener per tier."""
    from app.services.reply.register import catalogue

    return catalogue()


@router.get("/sounds")
def sounds():
    """The calming-sound catalogue: layers, presets and the mood mapping. Synthesised in the browser."""
    return load_soundscapes()


@router.get("/content")
def content(type: str | None = None, tag: str | None = None):
    items = load_content()
    if type:
        items = [i for i in items if i["type"] == type]
    if tag:
        items = [i for i in items if tag in i["tags"]]
    return {"items": items}


@router.get("/content/{content_id}")
def content_item(content_id: str):
    item = content_by_id(content_id)
    if item is None:
        raise HTTPException(404, "Not found")
    return item


@router.get("/crisis/resources")
def crisis_resources(country: str | None = Query(default=None, min_length=2, max_length=2)):
    code, res = load_resources(country)
    return {"country": code, "resources": res}


@router.get("/crisis/status")
def crisis_status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """An unacknowledged crisis in the last 12 hours keeps the crisis screen up (e.g. after a reload)."""
    from app.services.pipeline import SUPPORT_MODE_HOURS, crisis_payload

    now = datetime.now(timezone.utc)
    e = db.scalar(
        select(CrisisEvent)
        .where(CrisisEvent.user_id == user.id, CrisisEvent.acknowledged_at.is_(None), CrisisEvent.tier == "screen",
               CrisisEvent.created_at >= now - timedelta(hours=SUPPORT_MODE_HOURS))
        .order_by(CrisisEvent.created_at.desc())
        .limit(1)
    )
    return {"active": e is not None, "crisis": crisis_payload(e.level, user.country) if e else None}


@router.post("/crisis/check")
def crisis_check(body: CrisisCheckIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Answer to the check-in question. "yes" escalates to the full crisis screen."""
    from app.services.pipeline import crisis_payload

    now = datetime.now(timezone.utc)
    e = db.scalar(
        select(CrisisEvent)
        .where(CrisisEvent.user_id == user.id, CrisisEvent.tier == "check", CrisisEvent.acknowledged_at.is_(None),
               CrisisEvent.created_at >= now - timedelta(days=1))
        .order_by(CrisisEvent.created_at.desc())
        .limit(1)
    )
    if body.answer == "yes":
        level = e.level if e else "concern"
        if e:
            e.acknowledged_at = now
        db.add(CrisisEvent(user_id=user.id, message_id=e.message_id if e else None, level=level, layer="check_yes",
                           tier="screen", created_at=now))
        db.commit()
        return {"crisis": crisis_payload(level, user.country)}
    if e:
        e.acknowledged_at = now
        db.commit()
    return {"crisis": None}


@router.post("/crisis/ack")
def crisis_ack(user: User = Depends(current_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    for e in db.scalars(
        select(CrisisEvent).where(
            CrisisEvent.user_id == user.id, CrisisEvent.acknowledged_at.is_(None), CrisisEvent.created_at >= now - timedelta(days=1)
        )
    ):
        e.acknowledged_at = now
    db.commit()
    return {"ok": True}
