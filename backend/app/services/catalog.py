"""Static catalogues: crisis resources per country and the content library."""

import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
DEFAULT_COUNTRY = "IN"


@lru_cache
def _resources() -> dict:
    return json.loads((DATA / "crisis_resources.json").read_text(encoding="utf-8"))


def supported_countries() -> dict[str, str]:
    return {code: c["name"] for code, c in _resources()["countries"].items()}


def load_resources(country: str | None) -> tuple[str, list[dict]]:
    """(country code actually used, resources). Unknown countries get the international directory."""
    data = _resources()
    code = (country or DEFAULT_COUNTRY).upper()
    if code in data["countries"]:
        return code, list(data["countries"][code]["resources"]) + [data["international"]]
    return code, [data["international"]]


def primary_helpline(country: str | None) -> str | None:
    _, res = load_resources(country)
    for r in res:
        if r["kind"] == "helpline" and r.get("phone"):
            return f"{r['name'].split(' (')[0]} ({r['phone']})"
    return None


@lru_cache
def load_content() -> list[dict]:
    return json.loads((DATA / "content.json").read_text(encoding="utf-8"))["items"]


@lru_cache
def load_soundscapes() -> dict:
    """Layer catalogue, presets and the mood/signal → preset mapping (data/soundscapes.json)."""
    data = json.loads((DATA / "soundscapes.json").read_text(encoding="utf-8"))
    data.pop("_about", None)
    return data


def content_by_id(content_id: str) -> dict | None:
    return next((c for c in load_content() if c["id"] == content_id), None)
