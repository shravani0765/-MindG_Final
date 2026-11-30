from datetime import date

import pytest

from app.services.recommend import recommend
from app.services.risk import RiskResult


def risk(level: str) -> RiskResult:
    return RiskResult(level=level, insufficient=False, reason="", factors=[], date=date(2026, 11, 30))


def rec(emotion, signals=(), level="Low", crisis=False, dismissed=()):
    return recommend(emotion, list(signals), risk(level), crisis, set(dismissed))


@pytest.mark.parametrize(
    "emotion,signals,level,expected",
    [
        ("stressed", [], "Low", "breathing"),
        ("anxious", [], "Low", "grounding"),
        ("normal", ["sleep"], "Low", "sleep"),
        ("sad", [], "Low", "journal"),
        ("sad", ["isolation"], "Low", "reach_out"),
        ("angry", [], "Low", "cooldown"),
        ("normal", ["low_motivation"], "Low", "two_minute_start"),
        ("stressed", ["overload"], "High", "rest"),
    ],
)
def test_primary(emotion, signals, level, expected):
    assert rec(emotion, signals, level).primary.type == expected


def test_happy_and_normal_get_no_intervention():
    assert rec("happy").primary is None
    assert rec("normal").primary is None


def test_high_risk_with_sleep_trouble_gets_sleep_first():
    plan = rec("stressed", ["sleep"], "High")
    assert plan.primary.type == "sleep" and plan.counsellor is True


def test_high_risk_shows_counsellor():
    plan = rec("stressed", ["overload"], "High")
    assert plan.counsellor is True and plan.primary.type == "rest"
    assert rec("stressed", [], "Medium").counsellor is False


def test_comedy_offered_when_safe():
    assert rec("stressed", [], "Medium").comedy_offer is not None
    assert rec("anxious", [], "High").comedy_offer is not None


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(emotion="stressed", level="Low"),  # risk too low
        dict(emotion="sad", level="High"),  # wrong emotion
        dict(emotion="stressed", level="Medium", crisis=True),  # crisis in last 72h (G5)
        dict(emotion="stressed", level="High", signals=["hopelessness"]),  # G5
        dict(emotion="anxious", level="Medium", signals=["isolation"]),  # G5
        dict(emotion="stressed", level="Medium", dismissed=["comedy"]),
    ],
)
def test_comedy_not_offered(kwargs):
    assert rec(**kwargs).comedy_offer is None


def test_dismissed_type_is_skipped():
    plan = rec("normal", ["sleep", "low_motivation"], dismissed=["sleep"])
    assert plan.primary.type == "two_minute_start"
