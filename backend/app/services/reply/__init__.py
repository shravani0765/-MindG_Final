"""Reply generation: Claude when enabled and opted in, otherwise (or on any failure) built-in."""

import asyncio
from dataclasses import dataclass, field

from app.config import get_settings
from app.services.emotion import EmotionResult
from app.services.reply import claude
from app.services.reply.builtin import builtin_reply
from app.services.reply.guard import passes_guard


@dataclass
class ReplyContext:
    text: str
    emotion: EmotionResult
    signals: list[str]
    risk_level: str
    history: list[tuple[str, str]] = field(default_factory=list)  # oldest first, incl. current message
    llm_opt_in: bool = False
    recent_template_ids: list[str] = field(default_factory=list)


@dataclass
class ReplyOut:
    text: str
    provider: str  # builtin | claude
    template_id: str | None


def llm_enabled(opt_in: bool) -> bool:
    return opt_in and get_settings().llm_available


async def generate_reply(ctx: ReplyContext) -> ReplyOut:
    if llm_enabled(ctx.llm_opt_in):
        try:
            text = await asyncio.wait_for(
                claude.claude_reply(ctx.history, ctx.emotion.label, ctx.emotion.confidence, ctx.risk_level),
                timeout=get_settings().llm_timeout_seconds,
            )
        except Exception:  # timeout or any provider failure -> built-in
            text = None
        if text and passes_guard(text):
            return ReplyOut(text=text, provider="claude", template_id=None)
    text, tid = builtin_reply(ctx.text, ctx.emotion, ctx.signals, ctx.recent_template_ids)
    return ReplyOut(text=text, provider="builtin", template_id=tid)
