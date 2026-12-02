"""One chat turn, in the order fixed by design §3.1: crisis first, always."""

import asyncio
import random
import re
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.crypto import decrypt, encrypt
from app.orm import ChatMessage, CrisisEvent, Recommendation, User
from app.services import mood as moodsvc
from app.services.catalog import load_content, load_resources, primary_helpline
from app.services.crisis import CrisisResult, escalate, get_crisis_detector
from app.services.emotion import fuse_signals, get_emotion_classifier
from app.services.fusion import fuse_modalities
from app.services.recommend import RecItem, recommend, sound_for
from app.services.reply import ReplyContext, claude, generate_reply, llm_enabled
from app.services.reply.builtin import CHECK_REPLY, CRISIS_REPLY, support_reply, template_question
from app.services.reply.register import apply_register
from app.services.risk import local_date
from app.services.signals import detect_signals
from app.services.stress import message_stress

SUPPORT_MODE_HOURS = 12
HELP_WORDS = re.compile(r"\b(helpline|crisis line|tele-?manas|14416|counsell?or|therapist|emergency|112|988)\b", re.I)
COMEDY_BLOCK_HOURS = 72


def message_dict(m: ChatMessage) -> dict:
    emotion = None
    if m.role == "user" and m.detected_emotion:
        emotion = {"label": m.detected_emotion, "confidence": m.confidence, "probs": m.probs}
    return {
        "id": m.id,
        "role": m.role,
        "text": decrypt(m.text_enc),
        "created_at": m.created_at.isoformat(),
        "emotion": emotion,
        "user_label": m.user_label,
        "stress": m.stress_estimate,
        "signals": list(m.signals or []),
        "crisis_level": m.crisis_level,
        "provider": m.reply_provider,
        "kind": m.reply_kind,
        "modalities": m.modalities if m.role == "user" else None,
        "intensity": m.intensity if m.role == "user" else None,
    }


def rec_dict(r: Recommendation) -> dict:
    return {"id": r.id, "type": r.type, "title": r.title, "body": r.body, "content_id": r.content_id, "status": r.status,
            "created_at": r.created_at.isoformat()}


def crisis_payload(level: str, country: str, tier: str = "screen") -> dict:
    code, resources = load_resources(country)
    return {"level": level, "tier": tier, "country": code, "resources": resources}


def _history(db: Session, user: User, limit: int = 10) -> list[ChatMessage]:
    rows = db.scalars(
        select(ChatMessage).where(ChatMessage.user_id == user.id).order_by(ChatMessage.created_at.desc()).limit(limit)
    ).all()
    return list(reversed(rows))


def _recent_crisis(db: Session, user: User, now: datetime, hours: int, screen_only: bool = False) -> bool:
    q = select(CrisisEvent.id).where(CrisisEvent.user_id == user.id, CrisisEvent.created_at >= now - timedelta(hours=hours))
    if screen_only:
        q = q.where(CrisisEvent.tier == "screen")
    return db.scalar(q.limit(1)) is not None


def _dismissed_24h(db: Session, user: User, now: datetime) -> set[str]:
    return set(db.scalars(
        select(Recommendation.type).where(
            Recommendation.user_id == user.id, Recommendation.status == "dismissed",
            Recommendation.updated_at >= now - timedelta(hours=24),
        )
    ).all())


def _pick_comedy_content() -> str | None:
    pool = [c["id"] for c in load_content() if "comedy" in c["tags"]]
    return random.choice(pool) if pool else None


def _save_rec(db: Session, user: User, msg: ChatMessage, item: RecItem, emotion: str, risk_level: str, now: datetime) -> Recommendation:
    rec = Recommendation(
        user_id=user.id, message_id=msg.id, emotion=emotion, risk_level=risk_level, type=item.type,
        title=item.title, body=item.body, content_id=item.content_id or (_pick_comedy_content() if item.type == "comedy" else None),
        created_at=now, updated_at=now,
    )
    db.add(rec)
    return rec


def _assistant(db: Session, user: User, text: str, now: datetime, day, provider: str, kind: str, template_id: str | None) -> ChatMessage:
    m = ChatMessage(
        user_id=user.id, role="assistant", text_enc=encrypt(text), created_at=now + timedelta(microseconds=1),
        local_date=day, reply_provider=provider, reply_kind=kind, template_id=template_id,
    )
    db.add(m)
    return m


async def run_turn(db: Session, user: User, text: str, now: datetime, modalities=None, intensity: int | None = None) -> dict:
    """`modalities` (schemas.ModalitiesIn) carries optional face / voice-tone readings. Each is used only
    if the user has that feature switched on; crisis detection never looks at them."""
    day = local_date(now, user.timezone)
    prior = _history(db, user)
    history = [(m.role, decrypt(m.text_enc)) for m in prior] + [("user", text)]
    use_llm = llm_enabled(user.llm_opt_in)
    timeout = get_settings().llm_timeout_seconds

    # 1. Crisis check, local layers first.
    crisis: CrisisResult = get_crisis_detector().check(text)

    # 2-4. Emotion, signals, stress (cheap and local; discarded if the turn turns out to be a crisis).
    signals = detect_signals(text)
    emotion = fuse_signals(get_emotion_classifier().predict(text), signals)
    face_on = user.camera_permission and get_settings().mindguard_face_checkins
    face = modalities.face if modalities is not None and face_on else None
    voice = modalities.voice if modalities is not None and user.mic_permission else None
    emotion, modality_parts = fuse_modalities(emotion, face, voice)
    stress = message_stress(emotion.probs, signals)
    support_mode = _recent_crisis(db, user, now, SUPPORT_MODE_HOURS, screen_only=True)

    reply_task = None
    if crisis.tier != "screen" and use_llm:
        # Layer 3 (escalate only) runs alongside the reply; a crisis verdict discards the reply.
        async def llm_crisis() -> str | None:
            try:
                return await asyncio.wait_for(claude.claude_crisis_check(history), timeout=timeout)
            except Exception:
                return None

        current_risk = moodsvc.assess_risk(moodsvc.day_stats(db, user, day - timedelta(days=6), day), day).level
        ctx = ReplyContext(text=text, emotion=emotion, signals=signals, risk_level=current_risk, history=history,
                           llm_opt_in=True, recent_template_ids=[m.template_id for m in prior if m.template_id][-3:])
        if support_mode:
            llm_level = await llm_crisis()
        else:
            reply_task = asyncio.ensure_future(generate_reply(ctx))
            llm_level = await llm_crisis()
        if llm_level in ("concern", "urgent"):
            crisis = escalate(crisis, CrisisResult(level=llm_level, layer="llm", tier="screen"))

    user_msg = ChatMessage(user_id=user.id, role="user", text_enc=encrypt(text), created_at=now, local_date=day,
                           intensity=intensity)
    db.add(user_msg)

    if crisis.tier == "screen":
        if reply_task:
            reply_task.cancel()
        user_msg.crisis_level = crisis.level
        db.flush()
        db.add(CrisisEvent(user_id=user.id, message_id=user_msg.id, level=crisis.level, layer=crisis.layer, tier="screen",
                           created_at=now))
        reply = _assistant(db, user, CRISIS_REPLY, now, day, "builtin", "crisis", None)
        risk = moodsvc.recompute_risk(db, user, day)
        db.commit()
        return {
            "message": message_dict(user_msg), "reply": message_dict(reply),
            "crisis": crisis_payload(crisis.level, user.country),
            "recommendation": None, "comedy_offer": None, "counsellor": True, "risk": moodsvc.risk_dict(risk),
            "sound": None,
        }

    user_msg.detected_emotion = emotion.label
    user_msg.confidence = emotion.confidence
    user_msg.probs = emotion.probs
    user_msg.modalities = modality_parts
    user_msg.signals = signals
    user_msg.stress_estimate = stress
    db.flush()
    moodsvc.recompute_day(db, user, day)
    risk = moodsvc.recompute_risk(db, user, day)

    if crisis.tier == "check":
        # Not sure enough for the full screen: ask directly (design §6.2). Mood is still logged.
        if reply_task:
            reply_task.cancel()
        user_msg.crisis_level = "check"
        db.add(CrisisEvent(user_id=user.id, message_id=user_msg.id, level=crisis.level, layer=crisis.layer, tier="check",
                           created_at=now))
        reply = _assistant(db, user, CHECK_REPLY, now, day, "builtin", "check", None)
        db.commit()
        return {
            "message": message_dict(user_msg), "reply": message_dict(reply),
            "crisis": crisis_payload(crisis.level, user.country, tier="check"),
            "recommendation": None, "comedy_offer": None, "counsellor": False, "risk": moodsvc.risk_dict(risk),
            "sound": None,
        }

    if support_mode:
        if reply_task:
            reply_task.cancel()
        reply = _assistant(db, user, support_reply(primary_helpline(user.country)), now, day, "builtin", "support", None)
        db.commit()
        return {
            "message": message_dict(user_msg), "reply": message_dict(reply), "crisis": None,
            "recommendation": None, "comedy_offer": None, "counsellor": True, "risk": moodsvc.risk_dict(risk),
            "sound": None,
        }

    plan = recommend(
        emotion.label, signals, risk,
        crisis_within_72h=_recent_crisis(db, user, now, COMEDY_BLOCK_HOURS),
        dismissed_24h=_dismissed_24h(db, user, now),
    )
    rec = _save_rec(db, user, user_msg, plan.primary, emotion.label, risk.level, now) if plan.primary else None
    comedy = _save_rec(db, user, user_msg, plan.comedy_offer, emotion.label, risk.level, now) if plan.comedy_offer else None

    if reply_task is not None:
        out = await reply_task
    else:
        out = await generate_reply(ReplyContext(
            text=text, emotion=emotion, signals=signals, risk_level=risk.level, history=history,
            llm_opt_in=use_llm, recent_template_ids=[m.template_id for m in prior if m.template_id][-3:],
        ))
    # The user's register (language and warmth) is applied here, to normal replies only: the crisis,
    # check and support paths above have already returned with their fixed text. It is also skipped
    # when the person may be in distress (High risk, hopelessness) or the reply points to help, so
    # casual warmth never softens that.
    if risk.level == "High" or "hopelessness" in signals or HELP_WORDS.search(out.text):
        text_out = out.text
    else:
        turn_index = db.scalar(
            select(func.count()).select_from(ChatMessage).where(ChatMessage.user_id == user.id, ChatMessage.role == "user")
        ) or 0
        question = template_question(out.template_id) if out.provider == "builtin" else None
        text_out = apply_register(out.text, user.reply_language, user.warmth, turn_index, question)
    reply = _assistant(db, user, text_out, now, day, out.provider, "reply", out.template_id)
    db.commit()
    return {
        "message": message_dict(user_msg), "reply": message_dict(reply), "crisis": None,
        "recommendation": rec_dict(rec) if rec else None,
        "sound": sound_for(emotion.label, signals, intensity, user.sound_moods),
        "comedy_offer": rec_dict(comedy) if comedy else None,
        "counsellor": plan.counsellor, "risk": moodsvc.risk_dict(risk),
    }
