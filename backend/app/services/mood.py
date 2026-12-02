"""Daily aggregation (design §5.2), stored risk, streaks and the mood series."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.orm import BurnoutPrediction, ChatMessage, MoodLog, User
from app.services.emotion import LABELS
from app.services.risk import DayStat, RiskResult, assess_risk, local_date
from app.services.signals import SIGNALS


def user_today(user: User, now: datetime | None = None) -> date:
    return local_date(now or datetime.now(timezone.utc), user.timezone)


def _effective_probs(m: ChatMessage) -> dict[str, float]:
    if m.user_label:
        return {k: (1.0 if k == m.user_label else 0.0) for k in LABELS}
    return m.probs or {}


def recompute_day(db: Session, user: User, day: date) -> MoodLog | None:
    msgs = db.scalars(
        select(ChatMessage).where(
            ChatMessage.user_id == user.id,
            ChatMessage.role == "user",
            ChatMessage.local_date == day,
            ChatMessage.stress_estimate.is_not(None),
        )
    ).all()
    log = db.scalar(select(MoodLog).where(MoodLog.user_id == user.id, MoodLog.date == day))
    has_manual = log is not None and (log.manual_mood or log.manual_stress is not None or log.sleep_hours is not None)
    if not msgs and not has_manual:
        if log is not None:
            db.delete(log)
            db.flush()
        return None
    if log is None:
        log = MoodLog(user_id=user.id, date=day)
        db.add(log)

    totals: dict[str, float] = defaultdict(float)
    signals: set[str] = set()
    for m in msgs:
        for k, v in _effective_probs(m).items():
            totals[k] += v
        signals.update(m.signals or [])
    auto_mood = max(totals, key=lambda k: totals[k]) if totals else None
    auto_stress = round(sum(m.stress_estimate for m in msgs) / len(msgs), 1) if msgs else None

    log.mood = log.manual_mood or auto_mood
    log.stress_level = log.manual_stress if log.manual_stress is not None else auto_stress
    log.signals = [s for s in SIGNALS if s in signals]
    log.checkins = len(msgs) + (1 if has_manual else 0)
    log.source = "manual" if (log.manual_mood or log.manual_stress is not None) else "auto"
    db.flush()
    return log


def day_stats(db: Session, user: User, start: date, end: date) -> list[DayStat]:
    rows = db.scalars(
        select(MoodLog).where(MoodLog.user_id == user.id, MoodLog.date >= start, MoodLog.date <= end).order_by(MoodLog.date)
    ).all()
    return [DayStat(date=r.date, stress=r.stress_level, mood=r.mood, signals=list(r.signals or []))
            for r in rows if r.stress_level is not None]


def recompute_risk(db: Session, user: User, today: date) -> RiskResult:
    result = assess_risk(day_stats(db, user, today - timedelta(days=6), today), today)
    row = db.scalar(select(BurnoutPrediction).where(BurnoutPrediction.user_id == user.id, BurnoutPrediction.date == today))
    if row is None:
        row = BurnoutPrediction(user_id=user.id, date=today)
        db.add(row)
    row.risk_level, row.insufficient, row.reason, row.factors = result.level, result.insufficient, result.reason, result.factors
    db.flush()
    return result


def risk_dict(r: RiskResult) -> dict:
    return {"level": r.level, "insufficient": r.insufficient, "reason": r.reason, "factors": r.factors, "date": r.date.isoformat()}


# One missed day doesn't break a streak (the team's prototype, report §5.9): a tool for hard days
# shouldn't punish having one. The streak counts days checked in, not days elapsed.
GRACE_DAYS = 1


def streak(db: Session, user: User, today: date) -> dict:
    days = sorted(
        {r for r in db.scalars(select(MoodLog.date).where(MoodLog.user_id == user.id, MoodLog.checkins > 0)).all()}
    )
    max_gap = 1 + GRACE_DAYS
    best = run = 0
    prev: date | None = None
    for d in days:
        run = run + 1 if prev is not None and (d - prev).days <= max_gap else 1
        best = max(best, run)
        prev = d
    current = 0
    if days and (today - days[-1]).days <= max_gap:
        current = 1
        for a, b in zip(reversed(days[:-1]), reversed(days[1:])):
            if (b - a).days > max_gap:
                break
            current += 1
    return {"current": current, "best": best}


def mood_series(db: Session, user: User, days: int, today: date) -> list[dict]:
    start = today - timedelta(days=days - 1)
    rows = {
        r.date: r
        for r in db.scalars(select(MoodLog).where(MoodLog.user_id == user.id, MoodLog.date >= start, MoodLog.date <= today))
    }
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        r = rows.get(d)
        out.append({
            "date": d.isoformat(),
            "mood": r.mood if r else None,
            "stress": r.stress_level if r else None,
            "sleep_hours": r.sleep_hours if r else None,
            "checkins": r.checkins if r else 0,
            "signals": list(r.signals or []) if r else [],
        })
    return out


def delete_user_data(db: Session, user_id: str) -> None:
    from app.orm import CrisisEvent, Recommendation

    for model in (ChatMessage, MoodLog, BurnoutPrediction, Recommendation, CrisisEvent):
        db.execute(delete(model).where(model.user_id == user_id))
