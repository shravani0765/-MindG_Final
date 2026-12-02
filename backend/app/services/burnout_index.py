"""The paper's burnout index (§7): a 0-100 trend over the latest check-ins, shown beside the rule-based
risk level (services/risk.py), never instead of it.

B = 100 · Σ vᵢwᵢ / Σ wᵢ over the newest 10 entries, with wᵢ = rᵢ · max(cᵢ, 0.45) · mᵢ:
  rᵢ = 1 / (1 + 0.38 i)   recency, hyperbolic (i = 0 is the newest)
  cᵢ                      the emotion's confidence (1.0 when the user corrected the label)
  mᵢ                      modality reliability: text 1.0; a message fused with a face or tone reading
                          ("combo") 1.15, as in the paper
Bands: High ≥ 70, Moderate ≥ 45, else Low. Trend: the same weighted mean over entries 10-19 (recency
restarting at the window's start); Δ > 0.08 rising, Δ < −0.08 improving, else steady. A trend is
only given once the earlier window holds at least 5 entries (our rule, not the paper's), so a single old
message can't decide it.

Burden values vᵢ come from the paper for its labels. MindGuard has "angry" where the paper has
"calm" and "fatigued"; its value, 0.70, between sad and anxious, is our choice, not the paper's.
"""

from dataclasses import dataclass

PAPER_BURDEN = {"calm": 0.12, "happy": 0.18, "neutral": 0.42, "sad": 0.58, "fatigued": 0.66, "anxious": 0.78, "stressed": 0.90}
APP_BURDEN = {"happy": 0.18, "normal": 0.42, "sad": 0.58, "angry": 0.70, "anxious": 0.78, "stressed": 0.90}
MODE = {"text": 1.0, "voice": 1.05, "video": 0.95, "combo": 1.15}
WINDOW = 10
DEAD_BAND = 0.08
MIN_PRIOR = 5


@dataclass(frozen=True)
class Entry:
    label: str
    confidence: float
    mode: str = "text"


def _weighted(entries: list[Entry], burden: dict[str, float]) -> float | None:
    num = den = 0.0
    for i, e in enumerate(entries):
        w = (1 / (1 + 0.38 * i)) * max(e.confidence, 0.45) * MODE.get(e.mode, 1.0)
        num += burden.get(e.label, 0.42) * w
        den += w
    return num / den if den else None


def burnout_index(newest_first: list[Entry], burden: dict[str, float] = APP_BURDEN) -> dict:
    recent, prior = newest_first[:WINDOW], newest_first[WINDOW: 2 * WINDOW]
    now = _weighted(recent, burden)
    if now is None:
        return {"index": None, "band": None, "trend": None, "n": 0}
    before = _weighted(prior, burden) if len(prior) >= MIN_PRIOR else None
    trend = None
    if before is not None:
        delta = now - before
        trend = "rising" if delta > DEAD_BAND else "improving" if delta < -DEAD_BAND else "steady"
    index = round(100 * now)
    band = "High" if index >= 70 else "Moderate" if index >= 45 else "Low"
    return {"index": index, "band": band, "trend": trend, "n": len(recent)}
