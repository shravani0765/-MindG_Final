"""Rule-based burnout-risk estimate (design §5.2-5.3). First matching rule wins."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services.signals import SIGNAL_NAMES

STRAINED_STRESS = 6.0
SPIKE_STRESS = 8.0
WINDOW_DAYS = 7
MAX_GAP_DAYS = 2  # one missing calendar day does not break a run; two do


@dataclass
class DayStat:
    date: date
    stress: float
    mood: str | None
    signals: list[str] = field(default_factory=list)


@dataclass
class RiskResult:
    level: str  # Low | Medium | High
    insufficient: bool
    reason: str
    factors: list[str]
    date: date


def local_date(ts: datetime, tz: str) -> date:
    try:
        zone = ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        zone = timezone.utc
    return ts.astimezone(zone).date()


def is_strained(day: DayStat) -> bool:
    return day.stress >= STRAINED_STRESS or bool(day.signals)


def _fmt(x: float) -> str:
    return f"{x:g}"


def _run_back(days: list[DayStat]) -> list[DayStat]:
    """Check-in days ending at the latest, walking back while gaps stay within MAX_GAP_DAYS."""
    run = [days[-1]]
    for prev in reversed(days[:-1]):
        if (run[-1].date - prev.date).days > MAX_GAP_DAYS:
            break
        run.append(prev)
    return list(reversed(run))


def _factors(days: list[DayStat]) -> list[str]:
    out: list[str] = []
    for d in days:
        for s in d.signals:
            if s not in out:
                out.append(s)
    if any(d.stress >= STRAINED_STRESS for d in days):
        out.append("elevated_stress")
    return out


def _human(factors: list[str]) -> str:
    names = [SIGNAL_NAMES.get(f, "elevated stress") for f in factors]
    return ", ".join(names)


def assess_risk(days: list[DayStat], today: date) -> RiskResult:
    start = today - timedelta(days=WINDOW_DAYS - 1)
    recent = sorted((d for d in days if start <= d.date <= today), key=lambda d: d.date)

    def result(level: str, reason: str, factors: list[str], insufficient: bool = False) -> RiskResult:
        return RiskResult(level=level, insufficient=insufficient, reason=reason, factors=factors, date=today)

    if not recent:
        return result("Low", "Not enough check-ins yet to see a pattern.", [], insufficient=True)

    chain = _run_back(recent)

    # High 1: >= 3 consecutive strained check-in days ending on the latest one.
    strained_run: list[DayStat] = []
    for d in reversed(chain):
        if not is_strained(d):
            break
        strained_run.insert(0, d)
    if len(strained_run) >= 3:
        f = _factors(strained_run)
        return result(
            "High",
            f"Your check-ins have shown strain for {len(strained_run)} check-in days in a row ({_human(f)}).",
            f,
        )

    # High 2: daily stress rose on 3 consecutive check-in days and the latest is >= 6.
    if len(chain) >= 3:
        last3 = chain[-3:]
        if last3[0].stress < last3[1].stress < last3[2].stress and last3[2].stress >= STRAINED_STRESS:
            trend = " → ".join(_fmt(d.stress) for d in last3)
            return result("High", f"Stress has risen for 3 check-ins in a row ({trend}).", _factors(last3))

    # Medium.
    if len(strained_run) == 2:
        f = _factors(strained_run)
        return result("Medium", f"Your last 2 check-in days both showed strain ({_human(f)}).", f)
    strained_week = [d for d in recent if is_strained(d)]
    if len(strained_week) >= 3:
        f = _factors(strained_week)
        return result(
            "Medium", f"{len(strained_week)} of your check-in days this week showed strain ({_human(f)}).", f
        )
    spikes = [d for d in recent if d.date >= today - timedelta(days=2) and d.stress >= SPIKE_STRESS]
    if spikes:
        return result("Medium", "One of your recent check-ins showed very high stress.", _factors(spikes))

    if len(recent) >= 2:
        return result("Low", "Your recent check-ins look steady.", [])
    return result("Low", "Not enough check-ins yet to see a pattern.", [], insufficient=True)
