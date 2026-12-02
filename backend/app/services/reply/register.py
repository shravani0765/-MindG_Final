"""Reply registers (design §3.3): the reply's warmth in the user's own language.

Seven Latin-script registers (Indian English, Hinglish, Kanglish, Tenglish, Tanglish, Manglish,
Minglish) × three tiers on a 0-100 warmth slider, from the team's prototype (data/registers.yaml).

How a reply changes:
  - one opener (an acknowledge or reassure phrase, rotated by turn) goes in front;
  - at the "home" tier, for a built-in reply, its known closing question (passed in exactly) becomes a
    rotated invite in that register, so the reply still asks exactly one question. Free-form replies
    (Claude) keep their own wording: only the opener is added. At formal and friendly the app's own
    question, which is specific to what the user said, always stays;
  - the result goes through the reply guard again, and the original reply is used if it fails.

Only ever called on normal replies (pipeline.py, kind "reply"). Crisis, check-in and support
replies are fixed text that no register touches: the safety interlock the paper describes.
"""

from functools import lru_cache
from pathlib import Path

import yaml

from app.services.reply.guard import passes_guard

_DATA = Path(__file__).resolve().parents[2] / "data" / "registers.yaml"
TIERS = (("formal", 33), ("friendly", 66), ("home", 100))
DEFAULT_WARMTH = 45
PLAIN = "en"  # the default: replies exactly as written, no register


@lru_cache
def registers() -> dict:
    return yaml.safe_load(_DATA.read_text(encoding="utf-8"))["languages"]


def language_ids() -> tuple[str, ...]:
    return (PLAIN, *registers().keys())


def tier_for(warmth: int | None) -> str:
    w = DEFAULT_WARMTH if warmth is None else max(0, min(100, int(warmth)))
    return next(name for name, top in TIERS if w <= top)


def apply_register(text: str, language: str | None, warmth: int | None, turn: int, question: str | None = None) -> str:
    """`question`: the reply's exact closing question when it is a built-in reply (swappable at the
    home tier); None for free-form text, which is never cut up."""
    if not language or language == PLAIN:
        return text
    bank = registers().get(language)
    if bank is None:
        return text
    phrases = bank["phrases"][tier_for(warmth)]
    openers = phrases["acknowledge"] + phrases["reassure"]
    body = text.strip()
    if tier_for(warmth) == "home" and question and body.endswith(question):
        invite = phrases["invite"][turn % len(phrases["invite"])]
        body = f"{body[: -len(question)].rstrip()} {invite}".strip()
    out = f"{openers[turn % len(openers)]} {body}"
    return out if passes_guard(out) and out.count("?") == text.count("?") else text


def catalogue() -> dict:
    """For the Settings picker: languages, tiers and one example opener per tier."""
    return {
        "languages": [{"id": PLAIN, "label": "English (as written)"}]
        + [{"id": k, "label": v["label"]} for k, v in registers().items()],
        "tiers": [{"id": name, "max": top} for name, top in TIERS],
        "examples": {k: {t: v["phrases"][t]["acknowledge"][0] for t, _ in TIERS} for k, v in registers().items()},
        "default_warmth": DEFAULT_WARMTH,
    }
