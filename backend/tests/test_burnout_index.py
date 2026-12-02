"""The paper's burnout index (§7) and the streak grace day (report §5.9)."""

from datetime import date, timedelta

import pytest

from app.services.burnout_index import APP_BURDEN, PAPER_BURDEN, Entry, burnout_index


def test_reproduces_the_papers_worked_example():
    # Table 1: stressed, anxious, calm at c = 0.8 → B = 100 × 1.227 / 1.835 = 67 (Moderate)
    r = burnout_index([Entry("stressed", 0.8), Entry("anxious", 0.8), Entry("calm", 0.8)], PAPER_BURDEN)
    assert r["index"] == 67 and r["band"] == "Moderate" and r["trend"] is None


def test_the_worked_example_exactly():
    # Unrounded, so a different recency constant (0.40 gives 0.6713) can't hide behind the rounding.
    from app.services.burnout_index import _weighted

    v = _weighted([Entry("stressed", 0.8), Entry("anxious", 0.8), Entry("calm", 0.8)], PAPER_BURDEN)
    assert v == pytest.approx(0.6688, abs=1e-3)


def test_bands_at_their_edges():
    from app.services.burnout_index import burnout_index as bi

    assert bi([Entry("x", 0.9)] * 3, {"x": 0.70})["band"] == "High"
    assert bi([Entry("x", 0.9)] * 3, {"x": 0.69})["band"] == "Moderate"
    assert bi([Entry("x", 0.9)] * 3, {"x": 0.45})["band"] == "Moderate"
    assert bi([Entry("x", 0.9)] * 3, {"x": 0.44})["band"] == "Low"


def test_low_confidence_is_floored_at_045():
    # happy 0.18 at weight 0.95, stressed 0.90 at recency 1/1.38 × max(0.01, 0.45):
    # (0.18·0.95 + 0.90·0.326) / (0.95 + 0.326) = 0.364 → 36 (without the floor it would be 19)
    assert burnout_index([Entry("happy", 0.95), Entry("stressed", 0.01)])["index"] == 36


def test_trend_with_dead_band():
    calm_then_hard = [Entry("stressed", 0.9)] * 10 + [Entry("happy", 0.9)] * 10  # newest first
    assert burnout_index(calm_then_hard)["trend"] == "rising"
    assert burnout_index(list(reversed(calm_then_hard)))["trend"] == "improving"
    assert burnout_index([Entry("sad", 0.9)] * 20)["trend"] == "steady"
    # Differences just inside and just outside the ±0.08 dead band.
    burden = {"now": 0.50, "small": 0.45, "big": 0.40}
    assert burnout_index([Entry("now", 0.9)] * 10 + [Entry("small", 0.9)] * 10, burden)["trend"] == "steady"
    assert burnout_index([Entry("now", 0.9)] * 10 + [Entry("big", 0.9)] * 10, burden)["trend"] == "rising"


def test_trend_needs_five_earlier_entries():
    ten_happy = [Entry("happy", 0.9)] * 10
    assert burnout_index(ten_happy + [Entry("sad", 0.9)])["trend"] is None  # one old message decides nothing
    assert burnout_index(ten_happy + [Entry("sad", 0.9)] * 4)["trend"] is None
    assert burnout_index(ten_happy + [Entry("sad", 0.9)] * 5)["trend"] == "improving"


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


def test_index_endpoint_reads_the_right_messages(anon, db):
    """Newest first, corrected labels at full confidence, fused readings as combo, crisis screens left out."""
    from datetime import datetime, timedelta, timezone

    from app.orm import ChatMessage, User

    user = db.query(User).one()
    t0 = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)

    def add(minutes, label, conf=0.9, **kw):
        db.add(ChatMessage(user_id=user.id, role="user", text_enc="x", local_date=date(2026, 12, 1), detected_emotion=label, confidence=conf,
                           created_at=t0 + timedelta(minutes=minutes), **kw))

    for i in range(10):
        add(i, "stressed")                     # the older ten: stressed
    for i in range(10, 19):
        add(i, "happy")                        # the newest ten: happy, ...
    add(19, "stressed", conf=0.3, user_label="happy")  # ...the newest corrected to happy
    db.add(ChatMessage(user_id=user.id, role="user", text_enc="x", local_date=date(2026, 12, 1), detected_emotion=None,
                       created_at=t0 + timedelta(minutes=30)))  # a crisis-screen message: no emotion
    db.commit()
    r = anon.get("/api/risk/index").json()
    assert r["index"] == round(100 * APP_BURDEN["happy"]) and r["n"] == 10 and r["trend"] == "improving"

    from app.services.burnout_index import Entry as E, burnout_index as bi

    db.add(ChatMessage(user_id=user.id, role="user", text_enc="x", local_date=date(2026, 12, 1), detected_emotion="stressed", confidence=0.9,
                       modalities={"face": {"label": "sad"}}, created_at=t0 + timedelta(minutes=40)))
    db.commit()
    newest = [E("stressed", 0.9, "combo")] + [E("happy", 1.0)] + [E("happy", 0.9)] * 8
    assert anon.get("/api/risk/index").json()["index"] == bi(newest)["index"]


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
