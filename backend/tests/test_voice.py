"""Voice check-ins and face readings: consent gates, the transcription endpoint, fusion in a turn."""

from pathlib import Path

import pytest

from app.config import get_settings
from app.services import voice as voicesvc
from app.services.voice import Transcript, VoiceError

FIXTURE = Path(__file__).parent / "fixtures" / "voice_tired.webm"  # macOS "Aman" voice, 2.3 s
_MODELS = get_settings().models_dir
needs_whisper = pytest.mark.skipif(not (_MODELS / "whisper" / "model.bin").exists(), reason="whisper model not present")
needs_tone = pytest.mark.skipif(not (_MODELS / "voice_tone" / "model.onnx").exists(), reason="voice tone model not present")


class FakeVoice:
    version = "fake"

    def __init__(self, text="I am so tired of this week", tone=None, error=None):
        self.text, self.tone, self.error = text, tone, error
        self.calls = 0

    def transcribe(self, data: bytes) -> Transcript:
        self.calls += 1
        if self.error:
            raise self.error
        return Transcript(text=self.text, duration_sec=2.0, tone=self.tone)


@pytest.fixture
def face_on(monkeypatch):
    """Face check-ins are off by default (ml/reports/face_report.md); these tests switch them on."""
    monkeypatch.setenv("MINDGUARD_FACE_CHECKINS", "1")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def fake_voice(monkeypatch):
    fake = FakeVoice(tone={"neu": 0.1, "hap": 0.05, "ang": 0.05, "sad": 0.8})
    monkeypatch.setattr(voicesvc, "get_voice_service", lambda: fake)
    return fake


def _upload(client, data=b"\x1a\x45\xdf\xa3fake-webm", ctype="audio/webm", **headers):
    return client.post("/api/voice/transcribe", content=data, headers={"Content-Type": ctype, **headers})


def _enable(client, **flags):
    r = client.patch("/api/me/settings", json=flags)
    assert r.status_code == 200, r.text
    return r.json()


# --- consent and settings ---------------------------------------------------------------------

def test_voice_and_face_are_off_by_default(anon):
    s = anon.get("/api/me").json()["settings"]
    assert s["voice_enabled"] is False and s["face_enabled"] is False


def test_enabling_records_consent_and_disabling_withdraws_it(face_on, anon, fake_voice):
    me = _enable(anon, voice_enabled=True, face_enabled=True)
    assert me["settings"]["voice_enabled"] and me["settings"]["face_enabled"]
    active = [c for c in me["consents"] if c["withdrawn_at"] is None]
    assert any("voice" in c["purposes"] for c in active)
    assert any("face" in c["purposes"] for c in active)

    me = _enable(anon, voice_enabled=False)
    voice = [c for c in me["consents"] if "voice" in c["purposes"]]
    assert voice and all(c["withdrawn_at"] for c in voice)
    assert any("face" in c["purposes"] and c["withdrawn_at"] is None for c in me["consents"])


def test_face_is_switched_off_on_the_server_by_default(anon):
    s = anon.get("/api/me").json()["settings"]
    assert s["face_available"] is False and s["face_enabled"] is False
    r = anon.patch("/api/me/settings", json={"face_enabled": True})
    assert r.status_code == 400
    assert not any("face" in c["purposes"] for c in anon.get("/api/me").json()["consents"])


def test_face_readings_are_ignored_once_the_server_switch_is_off(face_on, anon, monkeypatch):
    _enable(anon, face_enabled=True)
    monkeypatch.setenv("MINDGUARD_FACE_CHECKINS", "0")
    get_settings.cache_clear()
    r = anon.post("/api/chat", json={"text": "ok I guess", "modalities": {"face": FACE_SAD}})
    assert r.json()["message"]["modalities"] is None
    assert anon.get("/api/me").json()["settings"]["face_enabled"] is False


def test_voice_cannot_be_enabled_when_the_server_has_no_model(anon, monkeypatch):
    monkeypatch.setattr(voicesvc, "get_voice_service", lambda: None)
    r = anon.patch("/api/me/settings", json={"voice_enabled": True})
    assert r.status_code == 400
    assert anon.get("/api/me").json()["settings"]["voice_available"] is False


# --- transcription endpoint -------------------------------------------------------------------

def test_transcribe_requires_voice_to_be_on(anon, fake_voice):
    r = _upload(anon)
    assert r.status_code == 403
    assert fake_voice.calls == 0


def test_transcribe_requires_sign_in(client, fake_voice):
    assert _upload(client).status_code == 401


def test_transcribe_returns_text_and_tone(anon, fake_voice):
    _enable(anon, voice_enabled=True)
    r = _upload(anon)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["text"] == "I am so tired of this week"
    assert body["tone"]["label"] == "sad"
    assert body["tone_raw"] == {"neu": 0.1, "hap": 0.05, "ang": 0.05, "sad": 0.8}


def test_transcribe_refuses_a_foreign_origin(anon, fake_voice):
    _enable(anon, voice_enabled=True)
    assert _upload(anon, Origin="https://evil.example").status_code == 403 and fake_voice.calls == 0
    assert _upload(anon, Origin="http://testserver").status_code == 200


def test_transcribe_rejects_non_audio(anon, fake_voice):
    _enable(anon, voice_enabled=True)
    assert _upload(anon, ctype="text/plain").status_code == 415


def test_transcribe_rejects_large_uploads(anon, fake_voice):
    _enable(anon, voice_enabled=True)
    r = _upload(anon, data=b"\0" * (voicesvc.MAX_UPLOAD_BYTES + 1))
    assert r.status_code == 413
    assert fake_voice.calls == 0


def test_transcribe_refuses_an_oversized_declared_length_before_reading(anon, fake_voice):
    _enable(anon, voice_enabled=True)
    r = _upload(anon, data=b"x", **{"Content-Length": str(voicesvc.MAX_UPLOAD_BYTES + 1)})
    assert r.status_code == 413 and fake_voice.calls == 0


def test_transcribe_checks_sign_in_before_reading_the_body(client, fake_voice):
    r = _upload(client, data=b"\0" * (voicesvc.MAX_UPLOAD_BYTES + 1))
    assert r.status_code == 401


def test_transcribe_says_when_busy(anon, monkeypatch):
    monkeypatch.setattr(voicesvc, "get_voice_service", lambda: FakeVoice(error=voicesvc.VoiceBusy("Voice is busy right now.")))
    _enable(anon, voice_enabled=True)
    assert _upload(anon).status_code == 503


def test_transcribe_reports_unreadable_audio(anon, monkeypatch):
    monkeypatch.setattr(voicesvc, "get_voice_service", lambda: FakeVoice(error=VoiceError("I couldn't read that recording.")))
    _enable(anon, voice_enabled=True)
    r = _upload(anon)
    assert r.status_code == 400
    assert "couldn't read" in r.json()["detail"]


def test_transcribe_is_rate_limited(anon, fake_voice):
    _enable(anon, voice_enabled=True)
    codes = [_upload(anon).status_code for _ in range(voicesvc.RATE_LIMIT + 1)]
    assert codes[:-1] == [200] * voicesvc.RATE_LIMIT and codes[-1] == 429


# --- modalities in a chat turn ----------------------------------------------------------------

FACE_SAD = {"neutral": 0.1, "happy": 0.0, "sad": 0.85, "angry": 0.0, "fearful": 0.05, "disgusted": 0.0, "surprised": 0.0}
VOICE_SAD = {"neu": 0.1, "hap": 0.05, "ang": 0.05, "sad": 0.8}


def test_modalities_are_ignored_unless_enabled(anon):
    r = anon.post("/api/chat", json={"text": "ok I guess", "modalities": {"face": FACE_SAD, "voice": VOICE_SAD}})
    assert r.status_code == 200, r.text
    assert r.json()["message"]["modalities"] is None


def test_enabled_modalities_are_fused_and_stored(face_on, anon, fake_voice):
    _enable(anon, face_enabled=True, voice_enabled=True)
    r = anon.post("/api/chat", json={"text": "ok I guess", "modalities": {"face": FACE_SAD, "voice": VOICE_SAD}})
    msg = r.json()["message"]
    parts = msg["modalities"]
    assert parts["face"]["label"] == "sad" and parts["voice"]["label"] == "sad"
    assert set(parts["weights"]) == {"text", "face", "voice"}
    # The stored emotion is the fused one; the text-only reading is kept alongside it.
    assert msg["emotion"]["probs"]["sad"] > parts["text"]["probs"]["sad"]
    history = anon.get("/api/chat/history").json()["messages"]
    assert history[0]["modalities"] == parts


def test_face_alone_is_fused(face_on, anon):
    _enable(anon, face_enabled=True)
    r = anon.post("/api/chat", json={"text": "ok I guess", "modalities": {"face": FACE_SAD}})
    parts = r.json()["message"]["modalities"]
    assert set(parts) == {"text", "face", "weights"}


def test_crisis_detection_ignores_a_happy_face(face_on, anon, fake_voice):
    _enable(anon, face_enabled=True, voice_enabled=True)
    happy = {"neutral": 0.0, "happy": 1.0, "sad": 0.0, "angry": 0.0, "fearful": 0.0, "disgusted": 0.0, "surprised": 0.0}
    r = anon.post("/api/chat", json={"text": "I want to end my life", "modalities": {"face": happy, "voice": {"neu": 0, "hap": 1, "ang": 0, "sad": 0}}})
    assert r.json()["crisis"]["tier"] == "screen"


@pytest.mark.parametrize(
    "bad",
    [
        {"face": {"joy": 1.0}},
        {"face": {**FACE_SAD, "sad": -0.5}},
        {"face": {k: 0.9 for k in FACE_SAD}},
        {"voice": {"neu": 0.5, "hap": 0.5, "calm": 0.0}},
        {"camera": FACE_SAD},
    ],
)
def test_malformed_modalities_are_rejected(anon, bad):
    assert anon.post("/api/chat", json={"text": "hello there", "modalities": bad}).status_code == 422


def test_export_includes_modalities(face_on, anon):
    _enable(anon, face_enabled=True)
    anon.post("/api/chat", json={"text": "ok I guess", "modalities": {"face": FACE_SAD}})
    data = anon.get("/api/privacy/export").json()
    assert data["messages"][0]["modalities"]["face"]["label"] == "sad"


# --- the real models (skipped when they are not downloaded) -------------------------------------

@needs_whisper
def test_real_transcription_of_the_fixture():
    svc = voicesvc.load_voice_service(_MODELS)
    out = svc.transcribe(FIXTURE.read_bytes())
    assert "assignments are piling up" in out.text.lower()
    assert 1.5 < out.duration_sec < 4.0


@needs_whisper
@needs_tone
def test_real_tone_is_a_distribution():
    out = voicesvc.load_voice_service(_MODELS).transcribe(FIXTURE.read_bytes())
    assert out.tone is not None and set(out.tone) == {"neu", "hap", "ang", "sad"}
    assert sum(out.tone.values()) == pytest.approx(1.0, abs=1e-3)


@needs_whisper
def test_silence_gives_no_text_and_no_tone():
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\0\0" * 16000 * 2)
    out = voicesvc.load_voice_service(_MODELS).transcribe(buf.getvalue())
    assert out.text == "" and out.tone is None


def _flac_silence(seconds: int) -> bytes:
    import io

    import av
    import numpy as np

    buf = io.BytesIO()
    with av.open(buf, "w", format="flac") as out:
        stream = out.add_stream("flac", rate=16000, layout="mono")
        block = np.zeros((1, 16000), dtype=np.int16)
        for _ in range(seconds):
            frame = av.AudioFrame.from_ndarray(block, format="s16", layout="mono")
            frame.sample_rate = 16000
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    return buf.getvalue()


def test_compressed_silence_cannot_expand_past_the_limit():
    import time

    bomb = _flac_silence(3600)  # an hour of silence compresses to well under the upload cap
    assert len(bomb) < voicesvc.MAX_UPLOAD_BYTES
    t = time.monotonic()
    with pytest.raises(VoiceError, match="60 seconds"):
        voicesvc.VoiceService.decode(bomb)
    assert time.monotonic() - t < 5  # stopped at the limit, not after decoding the hour


def test_decode_reads_a_short_clip():
    audio = voicesvc.VoiceService.decode(FIXTURE.read_bytes())
    assert 1.5 < len(audio) / voicesvc.SR < 4.0


@needs_whisper
def test_too_short_and_garbage_audio_are_errors():
    svc = voicesvc.load_voice_service(_MODELS)
    with pytest.raises(VoiceError):
        svc.transcribe(b"definitely not audio")


# --- consent bookkeeping and schema upgrade ------------------------------------------------------

def test_switching_one_purpose_off_keeps_core_consent(client):
    r = client.post("/api/auth/anonymous", json={"age_confirmed": True, "consent_version": "2026-12-01",
                                                 "timezone": "Asia/Kolkata", "llm_consent": True})
    assert r.status_code == 201, r.text
    me = client.patch("/api/me/settings", json={"llm_opt_in": False}).json()
    active = [c["purposes"] for c in me["consents"] if c["withdrawn_at"] is None]
    assert ["core"] in active
    assert not any("llm" in p for p in active)


def test_old_database_gains_new_nullable_columns(tmp_path):
    import sqlite3

    from sqlalchemy import inspect

    from app import db as dbmod

    path = tmp_path / "old.db"
    url = f"sqlite:///{path}"
    dbmod.init_db(url)
    con = sqlite3.connect(path)
    con.execute("ALTER TABLE chat_messages DROP COLUMN modalities")  # as created before this column existed
    con.commit()
    con.close()
    assert "modalities" not in {c["name"] for c in inspect(dbmod.create_engine(url)).get_columns("chat_messages")}

    engine = dbmod.init_db(url)
    assert "modalities" in {c["name"] for c in inspect(engine).get_columns("chat_messages")}
    assert dbmod._add_missing_columns(engine) == []  # idempotent
    dbmod.init_db("sqlite://")
