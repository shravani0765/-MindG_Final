"""The paper's burnout index (§7) and the streak grace day (report §5.9)."""

from datetime import date, timedelta

import pytest

from app.services.burnout_index import APP_BURDEN, PAPER_BURDEN, Entry, burnout_index


def test_reproduces_the_papers_worked_example():
    # Table 1: stressed, anxious, calm at c = 0.8 → B = 100 × 1.227 / 1.835 = 67 (Moderate)
    r = burnout_index([Entry("stressed", 0.8), Entry("anxious", 0.8), Entry("calm", 0.8)], PAPER_BURDEN)
    assert r["index"] == 67 and r["band"] == "Moderate" and r["trend"] is None


def test_bands_and_low_confidence_floor():
    assert burnout_index([Entry("stressed", 0.9)] * 3)["band"] == "High"
    assert burnout_index([Entry("happy", 0.9)] * 3)["band"] == "Low"
    # a near-zero confidence is floored at 0.45, so it still counts as weak evidence
    weak = burnout_index([Entry("happy", 0.95), Entry("stressed", 0.01)])
    assert 18 < weak["index"] < 90


def test_trend_with_dead_band():
    calm_then_hard = [Entry("stressed", 0.9)] * 10 + [Entry("happy", 0.9)] * 10  # newest first
    assert burnout_index(calm_then_hard)["trend"] == "rising"
    assert burnout_index(list(reversed(calm_then_hard)))["trend"] == "improving"
    assert burnout_index([Entry("sad", 0.9)] * 20)["trend"] == "steady"


def test_only_the_newest_ten_count_for_the_index():
    r = burnout_index([Entry("happy", 0.9)] * 10 + [Entry("stressed", 0.9)] * 10)
    assert r["index"] == round(100 * APP_BURDEN["happy"]) and r["n"] == 10


def test_combo_entries_weigh_more():
    a = burnout_index([Entry("stressed", 0.8, "combo"), Entry("happy", 0.8)])
    b = burnout_index([Entry("stressed", 0.8), Entry("happy", 0.8)])
    assert a["index"] > b["index"]


def test_empty_history():
    assert burnout_index([]) == {"index": None, "band": None, "trend": None, "n": 0}


def test_index_endpoint(anon):
    assert anon.get("/api/risk/index").json()["index"] is None
    for t in ("Assignments are too much.", "Deadlines everywhere.", "So stressed today."):
        anon.post("/api/chat", json={"text": t})
    r = anon.get("/api/risk/index").json()
    assert r["n"] == 3 and 0 <= r["index"] <= 100 and r["band"] in ("Low", "Moderate", "High")


# --- streak grace -------------------------------------------------------------------------------

def _days(db, user_id, offsets, today):
    from app.orm import MoodLog

    for o in offsets:
        db.add(MoodLog(user_id=user_id, date=today - timedelta(days=o), checkins=1))
    db.commit()


@pytest.mark.parametrize("offsets,current,best", [
    ([0, 2, 3], 3, 3),        # one missed day (yesterday) is absorbed
    ([0, 3, 4], 1, 2),        # two missed days break it
    ([2, 3], 2, 2),           # last check-in two days ago: still alive
    ([3, 4], 0, 2),           # three days ago: gone
])
def test_streak_absorbs_one_missed_day(db, offsets, current, best):
    from app.orm import User
    from app.services.mood import streak

    from datetime import datetime, timezone

    user = User(age_confirmed_at=datetime.now(timezone.utc))
    db.add(user)
    db.commit()
    today = date(2026, 12, 2)
    _days(db, user.id, offsets, today)
    assert streak(db, user, today) == {"current": current, "best": best}
