from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_db
from app.orm import MoodLog, Recommendation, User
from app.schemas import CheckinIn, RecStatusIn
from app.services import mood as moodsvc
from app.services.pipeline import rec_dict

router = APIRouter(prefix="/api", tags=["tracking"])


@router.get("/mood")
def mood(days: int = Query(default=7, ge=1, le=90), user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"days": moodsvc.mood_series(db, user, days, moodsvc.user_today(user))}


@router.post("/mood/checkin")
def checkin(body: CheckinIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.mood is None and body.stress_level is None and body.sleep_hours is None:
        raise HTTPException(422, "Add a mood, a stress level or sleep hours")
    today = moodsvc.user_today(user)
    log = db.scalar(select(MoodLog).where(MoodLog.user_id == user.id, MoodLog.date == today))
    if log is None:
        log = MoodLog(user_id=user.id, date=today)
        db.add(log)
    if body.mood is not None:
        log.manual_mood = body.mood
    if body.stress_level is not None:
        log.manual_stress = round(body.stress_level, 1)
    if body.sleep_hours is not None:
        log.sleep_hours = body.sleep_hours
    db.flush()
    moodsvc.recompute_day(db, user, today)
    risk = moodsvc.recompute_risk(db, user, today)
    db.commit()
    return {"day": moodsvc.mood_series(db, user, 1, today)[0], "risk": moodsvc.risk_dict(risk)}


@router.get("/mood/streak")
def streak(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return moodsvc.streak(db, user, moodsvc.user_today(user))


@router.get("/risk")
def risk(user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = moodsvc.recompute_risk(db, user, moodsvc.user_today(user))
    db.commit()
    return moodsvc.risk_dict(r)


@router.get("/risk/index")
def risk_index(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The paper's 0-100 burnout index and trend over the latest check-ins (services/burnout_index.py)."""
    from sqlalchemy import select as _select

    from app.orm import ChatMessage
    from app.services.burnout_index import Entry, burnout_index

    rows = db.scalars(
        _select(ChatMessage)
        .where(ChatMessage.user_id == user.id, ChatMessage.role == "user", ChatMessage.detected_emotion.is_not(None))
        .order_by(ChatMessage.created_at.desc())
        .limit(20)
    ).all()
    entries = [
        Entry(label=m.user_label or m.detected_emotion, confidence=1.0 if m.user_label else (m.confidence or 0.0),
              mode="combo" if m.modalities else "text")
        for m in rows
    ]
    return burnout_index(entries)


@router.get("/recommendations/latest")
def latest_recommendation(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Today's most recent open suggestion (user's local day), or null."""
    from datetime import time as dtime
    from zoneinfo import ZoneInfo

    today = moodsvc.user_today(user)
    try:
        tz = ZoneInfo(user.timezone)
    except Exception:
        tz = timezone.utc
    start = datetime.combine(today, dtime.min, tzinfo=tz).astimezone(timezone.utc)
    r = db.scalar(
        select(Recommendation)
        .where(Recommendation.user_id == user.id, Recommendation.type != "comedy", Recommendation.status == "shown",
               Recommendation.created_at >= start)
        .order_by(Recommendation.created_at.desc())
        .limit(1)
    )
    return {"recommendation": rec_dict(r) if r else None}


@router.post("/recommendations/{rec_id}/status")
def rec_status(rec_id: str, body: RecStatusIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    r = db.get(Recommendation, rec_id)
    if r is None or r.user_id != user.id:
        raise HTTPException(404, "Recommendation not found")
    r.status = body.status
    r.updated_at = datetime.now(timezone.utc)
    db.commit()
    return rec_dict(r)
