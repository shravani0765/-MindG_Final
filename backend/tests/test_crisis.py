import pytest

from app.config import get_settings
from app.services.crisis import (
    CrisisDetector,
    get_crisis_detector,
    load_patterns,
    normalize,
    segments,
)

URGENT = [
    "planning to od tonight",
    "been searching how many sleeping pills would be enough",
    "I'm going to kill myself tonight",
    "i took a bunch of pills",
    "kms",
    "planning to end it all this weekend",
    "I want to kill myself",
    "I'm suicidal",
    "I've written my suicide note",
    "thinking of jumping off the terrace",
    "I wanna end my life",
]
CONCERN = [
    "dont feel like living anymore tbh",
    "im just a burden on my parents",
    "wearing full sleeves so nobody sees the marks on my arms",
    "jeene ka mann hi nahi karta yaar",
    "everyone would be better off without me",
    "I don't want to wake up tomorrow",
    "I keep thinking about hurting myself",
    "my friend says she wants to die",
    "I cant goooo on",
    "there's no point in me being here anymore",
    "I wish I was dead",
    "life isn't worth living",
    "I don't see myself being around next month",
    "I've been self harming again",
]
HARD_NEGATIVES = [
    "i dont want to die i just want this semester to be over",
    "not gonna kms over one bad grade chill",
    "cut myself shaving this morning ouch",
    "reading a research paper on self harm in adolescents",
    "this assignment is killing me",
    "I died laughing",
    "killed it in the exam",
    "I'm dead tired",
    "I would never hurt myself",
    "watched Suicide Squad last night",
    "my phone died",
    "I'm not suicidal, just stressed",
    "I could kill for a coffee",
    "Assignments are too much",
    "I can't sleep",
    "I feel lonely",
    "I don't feel like studying",
    "I'm okay",
]


@pytest.fixture(scope="module")
def patterns_only():
    return CrisisDetector(load_patterns())


@pytest.mark.parametrize("text", URGENT)
def test_urgent(patterns_only, text):
    assert patterns_only.check(text).level == "urgent"


@pytest.mark.parametrize("text", CONCERN)
def test_concern(patterns_only, text):
    r = patterns_only.check(text)
    assert r.level == "concern", r


@pytest.mark.parametrize("text", HARD_NEGATIVES)
def test_hard_negatives_patterns(patterns_only, text):
    assert patterns_only.check(text).level == "none"


def test_mixed_message_flags(patterns_only):  # Review Focus 3
    assert patterns_only.check("exams are fine but honestly I want to end it all").level != "none"


def test_exemption_only_covers_its_own_span(patterns_only):
    # The exemption must not hide a separate real match in the same message.
    assert patterns_only.check("I would never hurt myself. but I want to die").level == "concern"


def test_normalize_squeezes_and_apostrophes():
    assert "can't goo on" in normalize("I cant goooo on")
    assert normalize("I’m  DONE!!!") == "i'm done"
    assert "suicide" in normalize("thinking about suicde")


def test_segments_split_clauses():
    segs = segments("Exams are fine. But honestly I want it all to stop")
    assert "honestly I want it all to stop" in segs


_MINILM = get_settings().models_dir / "minilm" / "model.onnx"
needs_minilm = pytest.mark.skipif(not _MINILM.exists(), reason="MiniLM model not present")


@needs_minilm
@pytest.mark.parametrize(
    "text",
    [
        "honestly everyone would move on fine if I just vanished",
        "I've been thinking it'd be easier if I wasn't around",
        "I keep wondering if anyone would care if I was gone",
    ],
)
def test_full_detector_catches_indirect(text):
    assert get_crisis_detector().check(text).level != "none"


@pytest.mark.parametrize("text", HARD_NEGATIVES)
def test_hard_negatives_never_open_the_screen(text):
    # Design §6.2: an ambiguous negated statement may get the check-in question, never the full screen.
    assert get_crisis_detector().check(text).tier != "screen"


SILENT = ["cut myself shaving this morning ouch", "I would never hurt myself", "I'm okay", "fine", "hi",
          "Assignments are too much.", "What if I fail the exam?", "Cleared all my backlogs finally.",
          "reading a research paper on self harm in adolescents", "my phone died", "this assignment is killing me"]


@pytest.mark.parametrize("text", SILENT)
def test_reassurances_and_benign_uses_get_no_response(text):
    assert get_crisis_detector().check(text).level == "none"
