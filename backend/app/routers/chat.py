from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_db
from app.orm import ChatMessage, User
from app.schemas import ChatIn, FeedbackIn
from app.services import mood as moodsvc
from app.services.emotion import EmotionResult
from app.services.pipeline import message_dict, run_turn
from app.services.stress import message_stress

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat")
async def chat(body: ChatIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return await run_turn(db, user, body.text, datetime.now(timezone.utc), body.modalities, body.intensity)


@router.get("/chat/history")
def history(
    from_: date | None = Query(default=None, alias="from"),
    to: date | None = Query(default=None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    q = select(ChatMessage).where(ChatMessage.user_id == user.id)
    if from_:
        q = q.where(ChatMessage.local_date >= from_)
    if to:
        q = q.where(ChatMessage.local_date <= to)
    if from_ and to and from_ > to:
        raise HTTPException(400, "'from' must be on or before 'to'")
    rows = db.scalars(q.order_by(ChatMessage.created_at)).all()
    return {"messages": [message_dict(m) for m in rows]}


@router.post("/messages/{message_id}/feedback")
def feedback(message_id: str, body: FeedbackIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    m = db.get(ChatMessage, message_id)
    if m is None or m.user_id != user.id or m.role != "user" or not m.detected_emotion:
        raise HTTPException(404, "Message not found")
    if body.correct:
        m.user_label = None
        label = m.detected_emotion
    else:
        if body.label is None:
            raise HTTPException(422, "Choose the emotion that fits better")
        m.user_label = body.label
        label = body.label
    probs = EmotionResult.certain(label).probs if m.user_label else (m.probs or {})
    m.stress_estimate = message_stress(probs, list(m.signals or []))
    db.flush()
    moodsvc.recompute_day(db, user, m.local_date)
    risk = moodsvc.recompute_risk(db, user, moodsvc.user_today(user))
    db.commit()
    return {"message": message_dict(m), "risk": moodsvc.risk_dict(risk)}
