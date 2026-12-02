import pytest

from app.services.emotion import LABELS, EmotionResult
from app.services.fusion import FACE_LABELS, VOICE_LABELS, WEIGHTS, fuse_modalities, map_face, map_voice


def _text(**kw) -> EmotionResult:
    p = {k: 0.0 for k in LABELS}
    p.update(kw)
    return EmotionResult.from_probs(p)


def _face(**kw) -> dict[str, float]:
    p = {k: 0.0 for k in FACE_LABELS}
    p.update(kw)
    return p


def _voice(**kw) -> dict[str, float]:
    p = {k: 0.0 for k in VOICE_LABELS}
    p.update(kw)
    return p


def test_text_only_is_unchanged():
    text = _text(stressed=0.7, normal=0.3)
    fused, parts = fuse_modalities(text, face=None, voice=None)
    assert fused == text
    assert parts is None


def test_face_maps_onto_app_labels_and_drops_surprise():
    mapped = map_face(_face(neutral=0.2, happy=0.1, disgusted=0.1, angry=0.1, fearful=0.2, surprised=0.3))
    assert set(mapped) == {"normal", "happy", "sad", "angry", "anxious"}
    assert mapped["angry"] == pytest.approx(0.2 / 0.7)  # angry + disgusted, renormalised without surprise
    assert mapped["anxious"] == pytest.approx(0.2 / 0.7)
    assert sum(mapped.values()) == pytest.approx(1.0)


def test_voice_maps_four_classes():
    assert map_voice(_voice(neu=0.5, hap=0.1, ang=0.1, sad=0.3)) == pytest.approx(
        {"normal": 0.5, "happy": 0.1, "angry": 0.1, "sad": 0.3}
    )


def test_a_mostly_surprised_face_counts_for_little():
    text = _text(sad=0.6, normal=0.4)
    fused, parts = fuse_modalities(text, face=_face(surprised=0.94, sad=0.06), voice=None)
    assert fused.label == "sad"
    assert parts["weights"]["face"] < 0.02  # 0.15 x 6% coverage, renormalised


def test_all_surprise_face_carries_no_evidence():
    assert map_face(_face(surprised=1.0)) is None
    text = _text(sad=0.6, normal=0.4)
    fused, parts = fuse_modalities(text, face=_face(surprised=1.0), voice=None)
    assert fused == text and parts is None


def test_words_win_when_they_are_clear():
    text = _text(sad=0.9, normal=0.1)
    fused, _ = fuse_modalities(text, face=None, voice=_voice(hap=1.0))
    assert fused.label == "sad"


@pytest.mark.parametrize("calm_face", [{"happy": 1.0}, {"neutral": 1.0}, {"neutral": 0.5, "happy": 0.5}])
def test_a_face_that_looks_fine_is_ignored(calm_face):
    # Raise-only: a smile (people smile at cameras) or a neutral face never pulls distress towards fine.
    text = _text(sad=0.45, normal=0.55)
    fused, parts = fuse_modalities(text, face=_face(**calm_face), voice=None)
    assert fused == text and parts is None


def test_a_distressed_face_adds_weight():
    text = _text(sad=0.45, normal=0.55)
    fused, parts = fuse_modalities(text, face=_face(sad=0.9, neutral=0.1), voice=None)
    assert fused.label == "sad" and parts["face"]["label"] == "sad"


def test_a_distressed_face_never_makes_the_label_lighter():
    # Seen on MELD: the face's top label is sad, but its neutral share tipped a close anxious/normal
    # call to normal. Raise-only means it is dropped and the words decide.
    text = _text(anxious=0.394, normal=0.364, sad=0.08, stressed=0.08, angry=0.042, happy=0.04)
    fused, parts = fuse_modalities(text, face=_face(sad=0.45, neutral=0.40, happy=0.15), voice=None)
    assert fused == text and parts is None
    # With a voice reading as well, only the face is dropped.
    fused, parts = fuse_modalities(text, face=_face(sad=0.45, neutral=0.40, happy=0.15), voice=_voice(ang=0.6, neu=0.4))
    assert parts is not None and "face" not in parts and "voice" in parts


def test_a_distressed_face_may_still_raise():
    text = _text(normal=0.5, sad=0.4, happy=0.1)
    fused, parts = fuse_modalities(text, face=_face(sad=1.0), voice=None)
    assert fused.label == "sad" and parts["face"]["label"] == "sad"


def test_face_and_voice_decide_when_words_are_unsure():
    text = _text(normal=0.34, sad=0.33, stressed=0.33)
    fused, parts = fuse_modalities(text, face=_face(sad=0.9, neutral=0.1), voice=_voice(sad=0.8, neu=0.2))
    assert fused.label == "sad"
    assert parts["text"]["label"] == "normal"
    assert parts["face"]["label"] == "sad" and parts["voice"]["label"] == "sad"


def test_unobservable_labels_defer_to_text():
    # Neither face nor voice can see "stressed": its fused probability equals the text model's.
    text = _text(stressed=0.5, normal=0.5)
    fused, _ = fuse_modalities(text, face=_face(sad=1.0), voice=_voice(neu=1.0))
    assert fused.probs["stressed"] == pytest.approx(0.5, abs=1e-3)
    assert fused.label in ("stressed", "normal")


def test_fused_probs_are_a_distribution():
    text = _text(happy=0.1, sad=0.2, angry=0.1, anxious=0.2, stressed=0.3, normal=0.1)
    fused, parts = fuse_modalities(text, face=_face(fearful=0.6, neutral=0.4), voice=_voice(ang=0.7, neu=0.3))
    assert set(fused.probs) == set(LABELS)
    assert sum(fused.probs.values()) == pytest.approx(1.0, abs=1e-6)
    assert all(0.0 <= v <= 1.0 for v in fused.probs.values())
    assert set(parts) == {"text", "face", "voice", "weights"}
    assert parts["weights"] == pytest.approx({"text": WEIGHTS["text"] / 1.0, "face": WEIGHTS["face"], "voice": WEIGHTS["voice"]})


def test_weights_renormalise_when_one_modality_is_missing():
    text = _text(normal=1.0)
    _, parts = fuse_modalities(text, face=_face(angry=1.0), voice=None)
    total = WEIGHTS["text"] + WEIGHTS["face"]
    assert parts["weights"] == pytest.approx({"text": WEIGHTS["text"] / total, "face": WEIGHTS["face"] / total}, abs=1e-4)


def test_text_keeps_the_largest_weight():
    assert WEIGHTS["text"] > WEIGHTS["face"] + WEIGHTS["voice"] - 1e-9
