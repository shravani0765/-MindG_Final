"""Built-in reply engine: no network, deterministic, rules from v1 §9.1 / design §3.2."""

import hashlib
import re
from functools import lru_cache
from pathlib import Path

import yaml

from app.services.emotion import EmotionResult
from app.services.signals import basic_normalize

_TEMPLATES = Path(__file__).resolve().parents[2] / "data" / "reply_templates.yaml"
LOW_CONFIDENCE = 0.5

TOPICS: dict[str, str] = {
    "exams": r"\b(exams?|tests?|viva|midterms?|finals|quiz)\b",
    "assignments": r"\b(assignments?|homework|submissions?|project|lab record|deadline)\b",
    "placements": r"\b(placements?|interviews?|internships?|job hunt|offer letter)\b",
    "work": r"\b(work|office|boss|manager|job|meetings?|shift|clients?|team lead)\b",
    "family": r"\b(family|parents?|mom|mum|dad|mother|father|amma|appa|home)\b",
    "friends": r"\b(friends?|roommates?|classmates?|hostel mates?)\b",
    "relationship": r"\b(girlfriend|boyfriend|partner|break ?up|crush|relationship)\b",
    "money": r"\b(money|fees|rent|loan|salary|broke|emi)\b",
    "health": r"\b(sick|ill|fever|headache|pain|health|unwell)\b",
}
_TOPIC_RE = {k: re.compile(v) for k, v in TOPICS.items()}
# A signal-specific question beats the emotion's question for these signals.
_SIGNAL_QUESTIONS = ("sleep", "low_motivation", "isolation")


@lru_cache
def templates() -> dict:
    return yaml.safe_load(_TEMPLATES.read_text(encoding="utf-8"))


def detect_topic(text: str) -> str | None:
    norm = basic_normalize(text)
    for name, pat in _TOPIC_RE.items():
        if pat.search(norm):
            return name
    return None


def _pick(options: list[str], key: str, seed: str, recent: set[str]) -> tuple[str, str]:
    """Deterministic choice that avoids recently used template ids when possible."""
    start = int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(options)
    for k in range(len(options)):
        i = (start + k) % len(options)
        tid = f"{key}:{i}"
        if tid not in recent:
            return options[i], tid
    return options[start], f"{key}:{start}"


def builtin_reply(
    text: str, emotion: EmotionResult, signals: list[str], recent_template_ids: list[str]
) -> tuple[str, str]:
    t = templates()
    recent = set()
    for tid in recent_template_ids:
        recent.update(tid.split("|"))
    seed = basic_normalize(text)

    if emotion.confidence < LOW_CONFIDENCE:
        opener, o_id = _pick(t["uncertain_openers"], "uncertain", seed, recent)
    elif signals:
        sig = signals[0]
        opener, o_id = _pick(t["signal_openers"][sig], f"signal.{sig}", seed, recent)
    elif (topic := detect_topic(text)) and emotion.label not in ("happy", "normal"):
        opener, o_id = _pick(t["topic_openers"][topic], f"topic.{topic}", seed, recent)
    else:
        opener, o_id = _pick(t["emotion_openers"][emotion.label], f"emotion.{emotion.label}", seed, recent)

    q_key = next((s for s in signals if s in _SIGNAL_QUESTIONS), emotion.label)
    question, q_id = _pick(t["questions"][q_key], f"q.{q_key}", seed + "?", recent)
    return f"{opener} {question}", f"{o_id}|{q_id}"


def template_question(template_id: str | None) -> str | None:
    """The exact closing question of a built-in reply, from its template id ("<opener id>|q.<key>:<i>")."""
    if not template_id or "|" not in template_id:
        return None
    q_id = template_id.split("|", 1)[1]
    if not q_id.startswith("q.") or ":" not in q_id:
        return None
    key, _, idx = q_id[2:].rpartition(":")
    try:
        return templates()["questions"][key][int(idx)]
    except (KeyError, IndexError, ValueError):
        return None


def support_reply(helpline: str | None) -> str:
    """Post-crisis mode: supportive check-in with resources, no coaching."""
    reach = f"please reach out to {helpline} or someone you trust" if helpline else "please reach out to someone you trust"
    return (
        f"I'm still here with you. If things feel unsafe, {reach} right now. "
        "Would you like to see the support numbers again?"
    )


CHECK_REPLY = (
    "I want to check in, because of something in what you wrote. "
    "Are you having thoughts of hurting yourself or ending your life?"
)

CRISIS_REPLY = (
    "What you've shared sounds really serious, and you deserve support right now. "
    "I'm an app and can't contact anyone for you, but trained people can help immediately."
)
