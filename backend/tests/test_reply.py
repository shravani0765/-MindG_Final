import asyncio
import itertools
import time

import pytest

from app.config import get_settings
from app.services.emotion import LABELS, EmotionResult
from app.services.reply import ReplyContext, claude, generate_reply
from app.services.reply.builtin import builtin_reply, support_reply, templates
from app.services.reply.guard import passes_guard
from app.services.signals import SIGNALS

BANNED = ["you have", "diagnos", "disorder", "depression", "i understand exactly", "medication"]


def test_all_template_parts_are_safe():
    t = templates()
    openers = (
        [s for v in t["signal_openers"].values() for s in v]
        + [s for v in t["topic_openers"].values() for s in v]
        + [s for v in t["emotion_openers"].values() for s in v]
        + t["uncertain_openers"]
    )
    for o in openers:
        assert "?" not in o, o
        assert not any(b in o.lower() for b in BANNED), o
    for qs in t["questions"].values():
        for q in qs:
            assert q.count("?") == 1 and q.endswith("?"), q
            assert not any(b in q.lower() for b in BANNED), q


@pytest.mark.parametrize("label,signal", itertools.product(LABELS, [None, *SIGNALS]))
def test_builtin_reply_one_question_and_guarded(label, signal):
    text, tid = builtin_reply("Exams and assignments", EmotionResult.certain(label), [signal] if signal else [], [])
    assert text.count("?") == 1
    assert passes_guard(text), text
    assert "|" in tid


def test_v1_example_reply():
    text, _ = builtin_reply("I can't sleep", EmotionResult.certain("anxious"), ["sleep"], [])
    assert text.endswith("?")
    assert "sleep" in text.lower() or "awake" in text.lower()


def test_low_confidence_acknowledges_uncertainty():
    e = EmotionResult.from_probs({"happy": 0.2, "sad": 0.3, "angry": 0.1, "anxious": 0.1, "stressed": 0.2, "normal": 0.1})
    text, _ = builtin_reply("hmm", e, [], [])
    assert "wrong" in text


def test_avoids_recent_templates():
    e = EmotionResult.certain("stressed")
    first = builtin_reply("so much to do", e, [], [])[1]
    second = builtin_reply("so much to do", e, [], [first])[1]
    assert first != second


@pytest.mark.parametrize(
    "bad",
    [
        "You have depression. What do you think?",
        "Are you okay? What happened?",
        " ".join(["word"] * 90) + "?",
        "I understand exactly how you feel. Want to talk?",
        "Maybe ask your doctor about medication?",
        "",
    ],
)
def test_guard_rejects(bad):
    assert not passes_guard(bad)


def test_guard_accepts_good():
    assert passes_guard("That sounds like a lot to carry. What feels most urgent right now?")


def test_support_reply_names_helpline():
    assert "Tele-MANAS (14416)" in support_reply("Tele-MANAS (14416)")
    assert support_reply(None).count("?") == 1


def _ctx():
    return ReplyContext(
        text="Too much work", emotion=EmotionResult.certain("stressed"), signals=["overload"],
        risk_level="Low", history=[("user", "Too much work")], llm_opt_in=True,
    )


def test_generate_reply_builtin_when_no_key():
    out = asyncio.run(generate_reply(_ctx()))
    assert out.provider == "builtin"


@pytest.fixture
def with_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "0.5")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_generate_reply_falls_back_on_llm_error(with_key, monkeypatch):  # Review Focus 5
    async def boom(*a, **k):
        raise RuntimeError("provider down")

    monkeypatch.setattr(claude, "claude_reply", boom)
    assert asyncio.run(generate_reply(_ctx())).provider == "builtin"


def test_generate_reply_falls_back_on_timeout(with_key, monkeypatch):
    async def slow(*a, **k):
        await asyncio.sleep(5)
        return "too late?"

    monkeypatch.setattr(claude, "claude_reply", slow)
    t = time.monotonic()
    out = asyncio.run(generate_reply(_ctx()))
    assert out.provider == "builtin" and time.monotonic() - t < 2


def test_generate_reply_rejects_unsafe_llm_text(with_key, monkeypatch):
    async def unsafe(*a, **k):
        return "You have an anxiety disorder. Do you want help? Really?"

    monkeypatch.setattr(claude, "claude_reply", unsafe)
    assert asyncio.run(generate_reply(_ctx())).provider == "builtin"


def test_generate_reply_uses_llm_when_ok(with_key, monkeypatch):
    async def ok(*a, **k):
        return "That sounds like a heavy week. What feels most urgent?"

    monkeypatch.setattr(claude, "claude_reply", ok)
    out = asyncio.run(generate_reply(_ctx()))
    assert out.provider == "claude"
