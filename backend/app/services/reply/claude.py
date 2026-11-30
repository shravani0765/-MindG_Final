"""Optional Claude provider (design §3.2).

Used only when the server has ANTHROPIC_API_KEY *and* the user switched on LLM replies
after the disclosure in Settings. What is sent: the last ten chat turns (text only), the
estimated emotion and the risk level. No name, email, user id or dates. Any error,
timeout or refusal returns None and the caller falls back to the built-in engine.
"""

import json
import logging

import anthropic

from app.config import get_settings

log = logging.getLogger(__name__)

# Models that accept the server-side refusal fallback ("default" routing).
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5"}
_FALLBACK_BETA = "server-side-fallback-2026-07-01"

REPLY_SYSTEM = """You are MindGuard, a supportive wellness companion in an app used by students and young working professionals, many in India. You are not a therapist, counsellor or doctor, and you never present yourself as one.

Reply in at most two short sentences followed by exactly one gentle question, under 60 words in total. Be warm, plain and non-judgemental, and reflect what the person said in your own words. Talk about feelings cautiously ("it sounds like", "you seem"): the emotion estimate you are given can be wrong. Never diagnose or name a condition, never mention medication, and never claim to understand exactly how someone feels. Don't list tips or suggest exercises; the app offers one activity separately. If the person mentions wanting to die, hurting themselves or being unsafe, stop coaching: say you are concerned and encourage them to contact a crisis line or someone they trust right now."""

CRISIS_SYSTEM = """You screen messages sent to a wellness app for signs of suicide or self-harm risk. Classify only the latest user message, using earlier turns as context.
- "urgent": intent, a plan, means, timing, or an act already taken (e.g. "I'm going to end it tonight", "I took the pills").
- "concern": passive wishes to die or not exist, self-harm thoughts or acts, feeling others would be better off without them, or worry that someone else is at risk.
- "none": everything else, including figures of speech ("this exam is killing me") and ordinary stress or sadness."""

_CRISIS_SCHEMA = {
    "type": "object",
    "properties": {"risk": {"type": "string", "enum": ["none", "concern", "urgent"]}},
    "required": ["risk"],
    "additionalProperties": False,
}

_client: anthropic.AsyncAnthropic | None = None


def _get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        s = get_settings()
        _client = anthropic.AsyncAnthropic(api_key=s.anthropic_api_key, timeout=s.llm_timeout_seconds, max_retries=0)
    return _client


def _messages(history: list[tuple[str, str]]) -> list[dict]:
    """history: (role, text) oldest first, ending with the current user message."""
    msgs = [{"role": r, "content": t} for r, t in history[-10:] if r in ("user", "assistant") and t]
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return msgs


async def _create(system: str, messages: list[dict], max_tokens: int, **extra):
    s = get_settings()
    kwargs = dict(
        model=s.mindguard_llm_model,
        max_tokens=max_tokens,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=messages,
        **extra,
    )
    client = _get_client()
    if s.mindguard_llm_model in _FALLBACK_MODELS:
        return await client.beta.messages.create(betas=[_FALLBACK_BETA], fallbacks="default", **kwargs)
    return await client.messages.create(**kwargs)


def _text(resp) -> str:
    return "".join(b.text for b in resp.content if b.type == "text").strip()


async def claude_reply(history: list[tuple[str, str]], emotion_label: str, confidence: float, risk_level: str) -> str | None:
    msgs = _messages(history)
    if not msgs:
        return None
    msgs.append({
        "role": "system",
        "content": (
            f"App context, not shown to the user: estimated emotion {emotion_label} "
            f"(confidence {confidence:.2f}); recent check-ins suggest {risk_level} burnout risk."
        ),
    })
    try:
        resp = await _create(REPLY_SYSTEM, msgs, max_tokens=2048, output_config={"effort": "low"})
    except anthropic.APIError as e:
        log.warning("claude reply failed: %s", type(e).__name__)
        return None
    if resp.stop_reason == "refusal":
        return None
    return _text(resp) or None


async def claude_crisis_check(history: list[tuple[str, str]]) -> str | None:
    """Returns "none" | "concern" | "urgent", or None if the check could not run."""
    msgs = _messages(history)
    if not msgs:
        return None
    try:
        resp = await _create(
            CRISIS_SYSTEM, msgs, max_tokens=1024,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": _CRISIS_SCHEMA}},
        )
    except anthropic.APIError as e:
        log.warning("claude crisis check failed: %s", type(e).__name__)
        return None
    if resp.stop_reason == "refusal":
        # A refusal on a safety screen is itself a signal; treat it as concern.
        return "concern"
    try:
        risk = json.loads(_text(resp))["risk"]
    except (ValueError, KeyError, TypeError):
        return None
    return risk if risk in ("none", "concern", "urgent") else None
