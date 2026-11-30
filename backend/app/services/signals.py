"""Burnout-signal lexicon (design §5.1)."""

import re
from functools import lru_cache
from pathlib import Path

import yaml

SIGNALS = ("sleep", "exhaustion", "overload", "low_motivation", "isolation", "hopelessness")

SIGNAL_NAMES = {
    "sleep": "sleep trouble",
    "exhaustion": "exhaustion",
    "overload": "workload",
    "low_motivation": "low motivation",
    "isolation": "feeling alone",
    "hopelessness": "hopelessness",
}

_LEXICON = Path(__file__).resolve().parent.parent / "data" / "signals.yaml"


def basic_normalize(text: str) -> str:
    return text.lower().replace("’", "'").replace("‘", "'").replace("`", "'")


@lru_cache
def _patterns() -> dict[str, list[re.Pattern[str]]]:
    raw = yaml.safe_load(_LEXICON.read_text(encoding="utf-8"))
    missing = set(SIGNALS) - set(raw)
    if missing:
        raise ValueError(f"signals.yaml missing: {sorted(missing)}")
    return {name: [re.compile(p) for p in raw[name]] for name in SIGNALS}


def detect_signals(text: str) -> list[str]:
    norm = basic_normalize(text)
    pats = _patterns()
    return [name for name in SIGNALS if any(p.search(norm) for p in pats[name])]
