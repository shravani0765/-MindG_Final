from datetime import date, datetime, timedelta, timezone

from app.services.risk import DayStat, assess_risk, local_date

TODAY = date(2026, 11, 30)


def days(*specs, end=TODAY, gaps=None):
    """specs: (stress, signals) oldest first, ending on `end`. gaps: indexes to skip a day before."""
    out, d = [], end
    for i, (stress, signals) in enumerate(reversed(specs)):
        out.append(DayStat(date=d, stress=stress, mood=None, signals=list(signals)))
        d -= timedelta(days=1)
        if gaps and (len(specs) - 1 - i) in gaps:
            d -= timedelta(days=1)
    return list(reversed(out))


def test_demo_scenario_high_on_day4():
    r = assess_risk(
        days((2.0, []), (7.9, ["overload"]), (6.5, ["sleep"]), (5.2, ["low_motivation"])), TODAY
    )
    assert r.level == "High" and not r.insufficient
    assert "3 check-in days in a row" in r.reason
    assert r.factors[:3] == ["overload", "sleep", "low_motivation"]


def test_rising_three_days_high():  # AC4
    r = assess_risk(days((4.0, []), (5.5, []), (7.0, [])), TODAY)
    assert r.level == "High"
    assert "risen" in r.reason and "4 → 5.5 → 7" in r.reason


def test_rising_but_latest_below_6_is_not_high():
    r = assess_risk(days((2.0, []), (3.0, []), (4.0, [])), TODAY)
    assert r.level == "Low"


def test_two_strained_medium():
    r = assess_risk(days((3.0, []), (6.5, []), (6.0, [])), TODAY)  # strained pair, not rising
    assert r.level == "Medium"
    assert "last 2 check-in days" in r.reason


def test_spike_8_medium():
    r = assess_risk(days((2.0, []), (8.4, []), (3.0, [])), TODAY)
    assert r.level == "Medium"


def test_three_strained_in_week_medium_when_recovering():
    r = assess_risk(days((6.5, []), (7.0, []), (6.2, []), (2.0, [])), TODAY)
    assert r.level == "Medium"


def test_steady_low():
    r = assess_risk(days((2.0, []), (3.0, []), (2.5, [])), TODAY)
    assert r.level == "Low" and not r.insufficient


def test_single_checkin_insufficient():
    r = assess_risk(days((3.0, [])), TODAY)
    assert r.level == "Low" and r.insufficient
    assert "Not enough check-ins" in r.reason


def test_no_data_insufficient():
    r = assess_risk([], TODAY)
    assert r.level == "Low" and r.insufficient


def test_one_missing_day_keeps_run():
    # strained on Nov 26, 27 and 29 (28 missing), Nov 30 has no check-in
    d = [
        DayStat(date(2026, 11, 26), 6.5, None, []),
        DayStat(date(2026, 11, 27), 7.0, None, []),
        DayStat(date(2026, 11, 29), 6.8, None, []),
    ]
    assert assess_risk(d, TODAY).level == "High"


def test_two_missing_days_break_run():
    d = [
        DayStat(date(2026, 11, 25), 6.5, None, []),
        DayStat(date(2026, 11, 26), 6.2, None, []),
        DayStat(date(2026, 11, 29), 6.1, None, []),
    ]
    assert assess_risk(d, TODAY).level == "Medium"  # 3 strained days in the week, but no run


def test_old_data_outside_week_ignored():
    d = [DayStat(TODAY - timedelta(days=10 + i), 9.0, None, ["sleep"]) for i in range(4)]
    r = assess_risk(d, TODAY)
    assert r.level == "Low" and r.insufficient


def test_local_date_ist():  # Review Focus 2
    assert local_date(datetime(2026, 11, 30, 18, 30, tzinfo=timezone.utc), "Asia/Kolkata") == date(2026, 12, 1)
    assert local_date(datetime(2026, 11, 30, 18, 29, tzinfo=timezone.utc), "Asia/Kolkata") == date(2026, 11, 30)


def test_local_date_bad_timezone_falls_back_to_utc():
    assert local_date(datetime(2026, 11, 30, 23, 0, tzinfo=timezone.utc), "Not/AZone") == date(2026, 11, 30)
