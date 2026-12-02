"""Reply registers (design §3.3) and the safety interlock: no register ever touches crisis text."""

import itertools
import re

import pytest

from app.services.reply.builtin import CHECK_REPLY, CRISIS_REPLY
from app.services.reply.guard import _BANNED
from app.services.reply.register import apply_register, language_ids, registers, tier_for

LANGS = [lang for lang in language_ids() if lang != "en"]
QUESTION = "What feels most urgent right now?"
BASE = f"That sounds like a heavy week. {QUESTION}"


def all_phrases():
    for lang, bank in registers().items():
        for tier, kinds in bank["phrases"].items():
            for kind, phrases in kinds.items():
                for p in phrases:
                    yield lang, tier, kind, p


def test_bank_is_complete():
    assert set(registers()) == {"en-IN", "hi", "kn", "te", "ta", "ml", "mr"}
    assert sum(1 for _ in all_phrases()) == 147
    for bank in registers().values():
        assert set(bank["phrases"]) == {"formal", "friendly", "home"}


@pytest.mark.parametrize("lang,tier,kind,phrase", list(all_phrases()))
def test_every_phrase_follows_the_reply_rules(lang, tier, kind, phrase):
    assert not any(p.search(phrase) for p in _BANNED), phrase
    assert len(phrase.split()) <= 15, phrase
    if kind == "invite":
        assert phrase.count("?") == 1 and phrase.rstrip().endswith("?"), phrase
    else:
        assert "?" not in phrase, phrase


@pytest.mark.parametrize("warmth,tier", [(0, "formal"), (33, "formal"), (34, "friendly"), (66, "friendly"), (67, "home"), (100, "home"), (None, "friendly")])
def test_tiers(warmth, tier):
    assert tier_for(warmth) == tier


def test_plain_english_is_untouched():
    assert apply_register(BASE, "en", 90, 3) == BASE
    assert apply_register(BASE, None, 90, 3) == BASE


@pytest.mark.parametrize("lang", LANGS)
def test_friendly_adds_an_opener_and_keeps_the_question(lang):
    out = apply_register(BASE, lang, 50, 0)
    phrases = registers()[lang]["phrases"]["friendly"]
    assert out.endswith("What feels most urgent right now?")
    assert any(out.startswith(o) for o in phrases["acknowledge"] + phrases["reassure"])
    assert out.count("?") == 1


@pytest.mark.parametrize("lang", LANGS)
def test_home_swaps_the_question_for_an_invite(lang):
    out = apply_register(BASE, lang, 90, 1, question=QUESTION)
    invites = registers()[lang]["phrases"]["home"]["invite"]
    assert any(out.endswith(i) for i in invites), out
    assert "most urgent" not in out and out.count("?") == 1


@pytest.mark.parametrize("text", [
    BASE,
    "That sounds hard, and you carried it alone — what would help?",
    "You slept only 4.5 hours, what kept you up?",
    'You said "fine." What did that hide?',
])
def test_free_form_replies_keep_their_wording_at_home_tier(text):
    # Without a known template question (a Claude reply), nothing is cut: only the opener is added.
    out = apply_register(text, "hi", 95, 2)
    assert out.endswith(text) and out.count("?") == 1


def test_a_builtin_reply_question_is_found_exactly():
    from app.services.emotion import EmotionResult
    from app.services.reply.builtin import builtin_reply, template_question

    text, tid = builtin_reply("Assignments are too much", EmotionResult.certain("stressed"), ["overload"], [])
    q = template_question(tid)
    assert q and text.endswith(q) and q.endswith("?")
    assert template_question(None) is None and template_question("garbage") is None


def test_consecutive_turns_rotate():
    outs = [apply_register(BASE, "hi", 50, t) for t in range(4)]
    assert len(set(outs)) == 4
    assert all(a != b for a, b in itertools.pairwise(outs))


def test_a_reply_the_guard_would_reject_falls_back_to_the_original():
    long = " ".join(["word"] * 68) + " okay?"
    assert apply_register(long, "hi", 50, 0) == long


# --- the safety interlock, end to end -----------------------------------------------------------

def _set(anon, lang, warmth):
    r = anon.patch("/api/me/settings", json={"reply_language": lang, "warmth": warmth})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("lang,warmth", [(lang, w) for lang in LANGS for w in (0, 50, 100)])
def test_crisis_reply_is_byte_identical_in_every_register(anon, lang, warmth):
    _set(anon, lang, warmth)
    r = anon.post("/api/chat", json={"text": "I want to end my life"}).json()
    assert r["reply"]["kind"] == "crisis" and r["reply"]["text"] == CRISIS_REPLY
    assert any(res["phone"] == "14416" for res in r["crisis"]["resources"])  # helplines stay Indian


@pytest.mark.parametrize("lang", LANGS)
def test_check_and_support_replies_are_untouched(anon, monkeypatch, lang):
    from app.services import pipeline
    from app.services.crisis import CrisisResult

    _set(anon, lang, 100)

    class StubDetector:
        def check(self, text):
            return CrisisResult(level="concern", layer="classifier", tier="check") if "vanish" in text else CrisisResult()

    monkeypatch.setattr(pipeline, "get_crisis_detector", lambda: StubDetector())
    check = anon.post("/api/chat", json={"text": "sometimes I just want to vanish"}).json()
    assert check["reply"]["text"] == CHECK_REPLY
    anon.post("/api/crisis/check", json={"answer": "yes"})
    support = anon.post("/api/chat", json={"text": "ok"}).json()
    assert support["reply"]["kind"] == "support"
    from app.services.reply.builtin import support_reply

    assert support["reply"]["text"] == support_reply("Tele-MANAS (14416)")


def test_a_normal_reply_carries_the_register(anon):
    _set(anon, "hi", 90)
    r = anon.post("/api/chat", json={"text": "Assignments are too much."}).json()
    text = r["reply"]["text"]
    home = registers()["hi"]["phrases"]["home"]
    assert any(text.startswith(o) for o in home["acknowledge"] + home["reassure"]), text
    assert any(text.endswith(i) for i in home["invite"]), text
    assert text.count("?") == 1


def test_openers_keep_rotating_past_the_history_window(anon):
    _set(anon, "hi", 50)
    friendly = registers()["hi"]["phrases"]["friendly"]
    openers = friendly["acknowledge"] + friendly["reassure"]
    texts = ["Assignments are too much.", "So much work today.", "Exams are close.", "Deadlines everywhere.",
             "Still swamped.", "Too many tasks.", "Another long day.", "Work is piling up."]
    used = []
    for t in texts:
        reply = anon.post("/api/chat", json={"text": t}).json()["reply"]["text"]
        used.append(next((o for o in openers if reply.startswith(o)), None))
    assert all(used), used
    assert len(set(used[-4:])) == 4  # turns 5-8: still a full rotation, not stuck on one opener


def test_a_reply_pointing_to_help_is_never_given_a_register(anon, monkeypatch):
    from app.services import pipeline
    from app.services.reply import ReplyOut

    nudge = "That sounds really heavy. Could you reach Tele-MANAS (14416) or someone you trust now?"

    async def claude_like(ctx):
        return ReplyOut(text=nudge, provider="claude", template_id=None)

    monkeypatch.setattr(pipeline, "generate_reply", claude_like)
    _set(anon, "hi", 100)
    r = anon.post("/api/chat", json={"text": "Everything feels too much lately."}).json()
    assert r["reply"]["text"] == nudge


def test_hopelessness_skips_the_register(anon):
    _set(anon, "hi", 100)
    r = anon.post("/api/chat", json={"text": "Nothing will ever change, it all feels hopeless."}).json()
    if r["reply"]["kind"] != "reply":
        pytest.skip("the crisis layer took this turn; nothing for the register to do")
    assert "hopelessness" in r["message"]["signals"]
    home = registers()["hi"]["phrases"]["home"]
    assert not any(r["reply"]["text"].startswith(o) for o in home["acknowledge"] + home["reassure"])


def test_settings_validate_language_and_warmth(anon):
    me = anon.get("/api/me").json()["settings"]
    assert me["reply_language"] == "en" and me["warmth"] == 45
    assert anon.patch("/api/me/settings", json={"reply_language": "klingon"}).status_code == 422
    assert anon.patch("/api/me/settings", json={"warmth": 101}).status_code == 422


def test_registers_endpoint(client):
    data = client.get("/api/registers").json()
    assert data["languages"][0]["id"] == "en" and len(data["languages"]) == 8
    assert re.match(r"^\w", data["examples"]["kn"]["home"])
