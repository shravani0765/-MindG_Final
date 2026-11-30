"""Demo/test helpers. Registered only when MINDGUARD_DEMO_MODE=1; never in production."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user
from app.db import get_db
from app.orm import MoodLog, User
from app.services import mood as moodsvc
from app.schemas import DevCheckinIn
from app.services.pipeline import run_turn

router = APIRouter(prefix="/api/dev", tags=["dev"])


@router.post("/checkin")
async def backdated_checkin(body: DevCheckinIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Runs the full chat pipeline as if the message were sent at noon (user's time zone) on `date`."""
    when = datetime.combine(body.date, time(12, 0), tzinfo=ZoneInfo(user.timezone))
    result = await run_turn(db, user, body.text, when)
    if body.stress_level is not None:
        log = db.scalar(select(MoodLog).where(MoodLog.user_id == user.id, MoodLog.date == body.date))
        if log is None:
            log = MoodLog(user_id=user.id, date=body.date)
            db.add(log)
        log.manual_stress = round(body.stress_level, 1)
        db.flush()
        moodsvc.recompute_day(db, user, body.date)
        result["risk"] = moodsvc.risk_dict(moodsvc.recompute_risk(db, user, moodsvc.user_today(user)))
        db.commit()
    return result
