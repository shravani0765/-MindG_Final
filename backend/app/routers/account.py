"""Account settings and privacy rights (design §8): notice, export, erasure, retention."""

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user, end_session
from app.config import CONSENT_VERSION, get_settings
from app.db import get_db
from app.orm import BurnoutPrediction, ChatMessage, ConsentRecord, CrisisEvent, MoodLog, Recommendation, User
from app.schemas import ConfirmIn, SettingsPatch
from app.services import voice as voicesvc
from app.services.mood import delete_user_data, user_today
from app.services.reply.register import DEFAULT_WARMTH
from app.services.pipeline import message_dict, rec_dict
from app.services.recommend import valid_sound_moods

router = APIRouter(prefix="/api", tags=["account"])
NOTICE = Path(__file__).resolve().parent.parent / "data" / "privacy_notice.json"


def me_dict(db: Session, user: User) -> dict:
    consents = db.scalars(
        select(ConsentRecord).where(ConsentRecord.user_id == user.id).order_by(ConsentRecord.granted_at)
    ).all()
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "anonymous": user.email is None,
        "settings": {
            "theme": user.theme,
            "country": user.country,
            "timezone": user.timezone,
            "content_prefs": list(user.content_prefs or []),
            "llm_opt_in": user.llm_opt_in,
            "retention_days": user.retention_days,
            "voice_enabled": user.mic_permission,
            "face_enabled": user.camera_permission and get_settings().mindguard_face_checkins,
            "face_available": get_settings().mindguard_face_checkins,
            "voice_available": voicesvc.get_voice_service() is not None,
            "sound_autoplay": bool(user.sound_autoplay),
            "sound_mix": user.sound_mix,
            "exercise_sound_cues": bool(user.exercise_sound_cues),
            "reply_language": user.reply_language or "en",
            "warmth": DEFAULT_WARMTH if user.warmth is None else user.warmth,
            "speak_replies": bool(user.speak_replies),
            "tts_voice": user.tts_voice or "af_heart",
            "comfort_mode": bool(user.comfort_mode),
            "sound_moods": valid_sound_moods(user.sound_moods),
            "sound_volume": 0.6 if user.sound_volume is None else user.sound_volume,
            "sound_timer": user.sound_timer or 0,
            "speech_available": (get_settings().models_dir / "tts" / "Kokoro-82M-v1.0-ONNX" / "onnx" / "model_quantized.onnx").exists(),
        },
        "consents": [
            {"version": c.version, "purposes": c.purposes, "granted_at": c.granted_at.isoformat(),
             "withdrawn_at": c.withdrawn_at.isoformat() if c.withdrawn_at else None}
            for c in consents
        ],
        "llm_available": get_settings().llm_available,
    }


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return me_dict(db, user)


@router.get("/session")
def session(request: Request, db: Session = Depends(get_db)):
    """Session probe that answers 200 either way, so a first visit doesn't produce a 401."""
    try:
        user = current_user(request, db)
    except HTTPException:
        return {"signed_in": False, "user": None}
    return {"signed_in": True, "user": me_dict(db, user)}


@router.patch("/me/settings")
def update_settings(body: SettingsPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    fields = body.model_fields_set
    now = datetime.now(timezone.utc)
    for name in ("theme", "country", "timezone", "content_prefs", "display_name", "sound_autoplay", "exercise_sound_cues", "reply_language", "warmth",
                 "speak_replies", "tts_voice", "comfort_mode", "sound_volume", "sound_timer"):
        if name in fields and getattr(body, name) is not None:
            setattr(user, name, getattr(body, name))
    if "sound_moods" in fields:
        if body.sound_moods is None:
            user.sound_moods = None
        else:
            # One mood at a time, so two quick changes can't overwrite each other; stale entries
            # (a preset since removed) are dropped on the way.
            merged = valid_sound_moods(user.sound_moods)
            for mood, preset in body.sound_moods.items():
                if preset is None:
                    merged.pop(mood, None)
                else:
                    merged[mood] = preset
            user.sound_moods = merged or None
    if "sound_mix" in fields:
        user.sound_mix = body.sound_mix.model_dump() if body.sound_mix else None
    if "retention_days" in fields:
        user.retention_days = body.retention_days
    if "llm_opt_in" in fields and body.llm_opt_in is not None and body.llm_opt_in != user.llm_opt_in:
        if body.llm_opt_in and not get_settings().llm_available:
            raise HTTPException(400, "AI replies are not available on this server.")
        user.llm_opt_in = body.llm_opt_in
        _set_consent(db, user, "llm", body.llm_opt_in, now)
    if "voice_enabled" in fields and body.voice_enabled is not None and body.voice_enabled != user.mic_permission:
        if body.voice_enabled and voicesvc.get_voice_service() is None:
            raise HTTPException(400, "Voice check-ins are not available on this server.")
        user.mic_permission = body.voice_enabled
        _set_consent(db, user, "voice", body.voice_enabled, now)
    if "face_enabled" in fields and body.face_enabled is not None and body.face_enabled != user.camera_permission:
        if body.face_enabled and not get_settings().mindguard_face_checkins:
            raise HTTPException(400, "Face check-ins are not switched on on this server.")
        user.camera_permission = body.face_enabled
        _set_consent(db, user, "face", body.face_enabled, now)
    db.commit()
    return me_dict(db, user)


def _set_consent(db: Session, user: User, purpose: str, granted: bool, now: datetime) -> None:
    """Optional purposes (llm, voice, face) each get their own consent record; switching off withdraws it."""
    if granted:
        db.add(ConsentRecord(user_id=user.id, version=CONSENT_VERSION, purposes=[purpose], granted_at=now))
        return
    active = db.scalars(select(ConsentRecord).where(ConsentRecord.user_id == user.id, ConsentRecord.withdrawn_at.is_(None))).all()
    for c in active:
        if purpose not in c.purposes:
            continue
        c.withdrawn_at = now
        rest = [p for p in c.purposes if p != purpose]
        if rest:  # e.g. the sign-up record ["core", "llm"]: core consent stays in force
            db.add(ConsentRecord(user_id=user.id, version=c.version, purposes=rest, granted_at=c.granted_at))


@router.get("/privacy/notice")
def privacy_notice():
    notice = json.loads(NOTICE.read_text(encoding="utf-8"))
    notice["version"] = CONSENT_VERSION
    notice["grievance_contact"] = get_settings().grievance_contact
    return notice


@router.get("/privacy/export")
def export(user: User = Depends(current_user), db: Session = Depends(get_db)):
    def rows(model):
        return db.scalars(select(model).where(model.user_id == user.id)).all()

    profile = me_dict(db, user)
    data = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "profile": profile,
        "messages": [message_dict(m) for m in sorted(rows(ChatMessage), key=lambda m: m.created_at)],
        "mood_logs": [
            {"date": r.date.isoformat(), "mood": r.mood, "stress_level": r.stress_level, "sleep_hours": r.sleep_hours,
             "signals": r.signals, "checkins": r.checkins, "source": r.source}
            for r in sorted(rows(MoodLog), key=lambda r: r.date)
        ],
        "risk_estimates": [
            {"date": r.date.isoformat(), "risk_level": r.risk_level, "insufficient": r.insufficient, "reason": r.reason,
             "factors": r.factors}
            for r in sorted(rows(BurnoutPrediction), key=lambda r: r.date)
        ],
        "recommendations": [rec_dict(r) | {"created_at": r.created_at.isoformat()} for r in rows(Recommendation)],
        "crisis_events": [
            {"level": e.level, "layer": e.layer, "created_at": e.created_at.isoformat(),
             "acknowledged_at": e.acknowledged_at.isoformat() if e.acknowledged_at else None}
            for e in rows(CrisisEvent)
        ],
    }
    return Response(
        content=json.dumps(data, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="mindguard-export-{user_today(user).isoformat()}.json"'},
    )


def _confirmed(body: ConfirmIn) -> None:
    if body.confirm != "DELETE":
        raise HTTPException(400, 'Type DELETE to confirm.')


@router.delete("/privacy/history")
def delete_history(body: ConfirmIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _confirmed(body)
    delete_user_data(db, user.id)
    db.commit()
    return {"ok": True}


@router.delete("/privacy/account")
def delete_account(body: ConfirmIn, request: Request, response: Response, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    _confirmed(body)
    end_session(db, request, response)
    delete_user_data(db, user.id)
    db.delete(user)  # sessions and consent records cascade
    db.commit()
    return {"ok": True}
