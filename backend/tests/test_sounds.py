"""Calming sounds (roadmap V1): catalogue integrity, mood mapping, and never on crisis turns."""

import re

import pytest

from app.services.catalog import load_soundscapes
from app.services.emotion import LABELS
from app.services.recommend import sound_for

CLAIMS = re.compile(r"\b(heal\w*|cure\w*|therap\w*|treat\w*|dna|repair\w*|miracle|anxiety relief|reduces? (stress|anxiety)|"
                    r"solfeggio|chakra|vibration of love)\b", re.I)


def test_every_mood_maps_to_a_real_preset():
    data = load_soundscapes()
    ids = {p["id"] for p in data["presets"]}
    assert set(data["moods"]) == set(LABELS)
    assert set(data["moods"].values()) <= ids
    assert set(data["signals"].values()) <= ids


def test_every_preset_uses_known_layers_with_sane_gains():
    data = load_soundscapes()
    for p in data["presets"]:
        assert p["layers"], p["id"]
        for layer in p["layers"]:
            assert layer["id"] in data["layers"], (p["id"], layer["id"])
            assert 0 < layer["gain"] <= 1, (p["id"], layer)


def test_no_preset_or_layer_makes_a_health_claim():
    data = load_soundscapes()
    texts = [p["label"] + " " + p["description"] for p in data["presets"]] + [l["label"] for l in data["layers"].values()]
    for t in texts:
        assert not CLAIMS.search(t), t


def test_no_health_claims_in_the_sound_ui_copy():
    from pathlib import Path

    src = Path(__file__).resolve().parents[2] / "frontend" / "src"
    for rel in ("components/MoodSoundCard.tsx", "components/MiniPlayer.tsx", "components/SoundsTab.tsx", "pages/Settings.tsx"):
        path = src / rel
        if path.exists():  # the backend can be tested without the frontend checked out
            # "not treatment" is the disclaimer itself; strip it before looking for claims
            text = path.read_text(encoding="utf-8").replace("not treatment", "")
            assert not CLAIMS.search(text), rel


@pytest.mark.parametrize("emotion", LABELS)
def test_sound_for_each_emotion(emotion):
    data = load_soundscapes()
    preset = next(p for p in data["presets"] if p["id"] == data["moods"][emotion])
    assert sound_for(emotion, []) == {"id": preset["id"], "label": preset["label"]}


def test_sleep_signal_picks_a_sleep_preset():
    assert sound_for("stressed", ["overload", "sleep"])["id"] == "sleep-rain"


def test_sounds_endpoint(client):
    data = client.get("/api/sounds").json()
    assert {"layers", "presets", "moods"} <= set(data)
    assert "_about" not in data


def test_normal_turn_suggests_a_sound(anon):
    r = anon.post("/api/chat", json={"text": "Assignments are too much."}).json()
    assert r["reply"]["kind"] == "reply"
    assert r["sound"]["id"] == sound_for(r["message"]["emotion"]["label"], r["message"]["signals"])["id"]


def test_no_sound_on_a_crisis_turn(anon):
    r = anon.post("/api/chat", json={"text": "I want to end my life"}).json()
    assert r["reply"]["kind"] == "crisis" and r["sound"] is None


def test_no_sound_in_support_mode(anon):
    anon.post("/api/chat", json={"text": "everyone would be better off without me"})
    r = anon.post("/api/chat", json={"text": "I'm so stressed about deadlines"}).json()
    assert r["reply"]["kind"] == "support" and r["sound"] is None


def test_no_sound_on_a_check_turn(anon, monkeypatch):
    from app.services import pipeline
    from app.services.crisis import CrisisResult

    class StubDetector:
        def check(self, text):
            return CrisisResult(level="concern", layer="classifier", tier="check")

    monkeypatch.setattr(pipeline, "get_crisis_detector", lambda: StubDetector())
    r = anon.post("/api/chat", json={"text": "sometimes I just want to vanish"}).json()
    assert r["reply"]["kind"] == "check" and r["sound"] is None


def test_sound_autoplay_is_off_by_default_and_can_be_switched(anon):
    assert anon.get("/api/me").json()["settings"]["sound_autoplay"] is False
    me = anon.patch("/api/me/settings", json={"sound_autoplay": True}).json()
    assert me["settings"]["sound_autoplay"] is True


def test_a_saved_mix_is_validated_and_follows_the_account(anon):
    mix = {"nature": "rain-warm", "nature_gain": 0.7, "tone": "tone-121", "tone_gain": 0.2}
    me = anon.patch("/api/me/settings", json={"sound_mix": mix}).json()
    assert me["settings"]["sound_mix"] == mix
    assert anon.get("/api/me").json()["settings"]["sound_mix"] == mix
    assert anon.patch("/api/me/settings", json={"sound_mix": None}).json()["settings"]["sound_mix"] is None


@pytest.mark.parametrize("bad", [
    {"nature": "tone-121"},                 # a tone in the nature slot
    {"tone": "rain-warm"},                  # nature in the tone slot
    {"nature": "dubstep"},                  # unknown layer
    {"nature": "rain-warm", "nature_gain": 1.5},
    {"nature": "rain-warm", "volume": 1},   # unknown field
])
def test_a_bad_mix_is_refused(anon, bad):
    assert anon.patch("/api/me/settings", json={"sound_mix": bad}).status_code == 422


def test_exercise_sound_cues_off_by_default_and_remembered(anon):
    assert anon.get("/api/me").json()["settings"]["exercise_sound_cues"] is False
    assert anon.patch("/api/me/settings", json={"exercise_sound_cues": True}).json()["settings"]["exercise_sound_cues"] is True


def test_strength_picks_a_deeper_or_lighter_sound_for_heavy_moods():
    assert sound_for("stressed", [], intensity=5)["id"] == "brown-432"
    assert sound_for("sad", [], intensity=1)["id"] == "forest-focus"
    assert sound_for("sad", [], intensity=3)["id"] == "warm-rain-121"
    assert sound_for("happy", [], intensity=5)["id"] == "breeze-528"  # only heavy moods change
    assert sound_for("stressed", ["sleep"], intensity=5)["id"] == "sleep-rain"  # sleep still comes first


def test_the_users_sound_for_a_mood_wins(anon):
    me = anon.patch("/api/me/settings", json={"sound_moods": {"stressed": "ocean-174"}}).json()
    assert me["settings"]["sound_moods"] == {"stressed": "ocean-174"}
    assert sound_for("stressed", [], intensity=5, overrides={"stressed": "ocean-174"})["id"] == "ocean-174"
    assert anon.patch("/api/me/settings", json={"sound_moods": {"furious": "ocean-174"}}).status_code == 422
    assert anon.patch("/api/me/settings", json={"sound_moods": {"sad": "kazoo"}}).status_code == 422


def test_intensity_is_stored_and_validated(anon):
    r = anon.post("/api/chat", json={"text": "Assignments are too much.", "intensity": 4}).json()
    assert r["message"]["intensity"] == 4
    assert anon.post("/api/chat", json={"text": "ok", "intensity": 9}).status_code == 422


def test_volume_and_timer_defaults(anon):
    s = anon.get("/api/me").json()["settings"]
    assert s["sound_volume"] == 0.6 and s["sound_timer"] == 0
    s = anon.patch("/api/me/settings", json={"sound_volume": 0.3, "sound_timer": 10}).json()["settings"]
    assert s["sound_volume"] == 0.3 and s["sound_timer"] == 10
    assert anon.patch("/api/me/settings", json={"sound_timer": 7}).status_code == 422
