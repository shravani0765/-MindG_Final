"""Voice check-ins (design §4.6): speech to text, plus a tone reading from the same clip.

The audio is decoded from memory, used for this one request and dropped. It is never written to
disk, stored in the database or logged. The transcript goes back to the browser, where the user
reads and edits it before sending; the tone reading travels with that message only if they send it.

Models (fetched by scripts/fetch_models.py into MINDGUARD models_dir):
  whisper/      faster-whisper "base" (CTranslate2, MIT), run as int8 on CPU. Language is fixed to
                English: on Hinglish speech this gives an English rendering, which the emotion model
                reads well, instead of Devanagari, which it does not.
  voice_tone/   optional and NOT shipped: no candidate cleared the bar in
                ml/reports/voice_tone_report.md (the best heard about half of sad clips as neutral).
                ml/export_voice_tone.py writes it only for a model that clears the bar. Installing one
                also means updating the consent copy and the privacy notice, which today say voice is
                turned into text only.
"""

from __future__ import annotations

import io
import json
import logging
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.config import get_settings

log = logging.getLogger("mindguard.voice")

SR = 16000
MIN_SECONDS = 0.5
MAX_SECONDS = 62.0  # the browser stops at 60 s; a little slack for container overhead
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
TONE_MAX_SECONDS = 30.0
TONE_MIN_SPEECH_SECONDS = 1.0
RATE_LIMIT = 20  # transcriptions per user per minute
NO_SPEECH_DROP = 0.6  # drop a segment whisper itself thinks is not speech
LOCK_TIMEOUT_SECONDS = 15.0


class VoiceError(Exception):
    """A problem with the recording that the user can act on (shown to them as is)."""


class VoiceBusy(Exception):
    """Another clip is being processed and the wait ran out."""


@dataclass(frozen=True)
class Transcript:
    text: str
    duration_sec: float
    tone: dict[str, float] | None  # raw tone probabilities over TONE_LABELS, or None


class OnnxTone:
    def __init__(self, model_dir: Path):
        import onnxruntime as ort

        cfg = json.loads((model_dir / "config.json").read_text())
        self.labels: list[str] = cfg["labels"]
        self.version: str = cfg.get("version", "unknown")
        self.normalize: bool = bool(cfg.get("normalize", False))
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(model_dir / "model.onnx"), opts, providers=["CPUExecutionProvider"])

    def predict(self, audio: np.ndarray) -> dict[str, float]:
        clip = audio[: int(TONE_MAX_SECONDS * SR)].astype(np.float32)
        if self.normalize:  # zero mean, unit variance, as the model's feature extractor does
            clip = ((clip - clip.mean()) / np.sqrt(clip.var() + 1e-7)).astype(np.float32)
        logits = self.session.run(None, {"input_values": clip[None, :]})[0][0]
        z = np.exp(logits - logits.max())
        p = z / z.sum()
        return {label: round(float(v), 4) for label, v in zip(self.labels, p)}


class VoiceService:
    def __init__(self, whisper_dir: Path, tone_dir: Path | None):
        from faster_whisper import WhisperModel

        self.whisper = WhisperModel(str(whisper_dir), device="cpu", compute_type="int8", cpu_threads=4)
        self.tone = OnnxTone(tone_dir) if tone_dir else None
        self.version = f"whisper-base-int8+{self.tone.version if self.tone else 'no-tone'}"
        self._lock = threading.Lock()  # one clip at a time: the models already use several threads

    @staticmethod
    def decode(data: bytes) -> np.ndarray:
        """16 kHz mono float32, decoded frame by frame and stopped at MAX_SECONDS.

        A few hundred KB of compressed silence can expand to hours of audio, so the duration limit is
        enforced while decoding, never after.
        """
        import av

        limit = int(MAX_SECONDS * SR)
        unreadable = VoiceError("I couldn't read that recording. Please try again.")
        parts: list[np.ndarray] = []
        total = 0
        try:
            with av.open(io.BytesIO(data), mode="r", metadata_errors="ignore") as container:
                if not container.streams.audio:
                    raise unreadable
                resampler = av.AudioResampler(format="flt", layout="mono", rate=SR)
                for frame in container.decode(audio=0):
                    for out in resampler.resample(frame):
                        chunk = out.to_ndarray().reshape(-1)
                        total += chunk.size
                        if total > limit:
                            raise VoiceError("Recordings can be up to 60 seconds.")
                        parts.append(chunk)
                for out in resampler.resample(None):  # flush
                    parts.append(out.to_ndarray().reshape(-1))
        except VoiceError:
            raise
        except Exception as exc:  # PyAV raises a family of errors for unreadable input
            raise unreadable from exc
        if not parts:
            raise unreadable
        return np.concatenate(parts).astype(np.float32)

    def transcribe(self, data: bytes) -> Transcript:
        # One clip at a time (decoding included, so parallel uploads can't stack up memory). Waiting
        # is bounded so a queue of clips never ties up the server's worker threads for long.
        if not self._lock.acquire(timeout=LOCK_TIMEOUT_SECONDS):
            raise VoiceBusy("Voice is busy right now. Please try again in a moment.")
        try:
            return self._transcribe(data)
        finally:
            self._lock.release()

    def _transcribe(self, data: bytes) -> Transcript:
        audio = self.decode(data)
        duration = len(audio) / SR
        if duration < MIN_SECONDS:
            raise VoiceError("That was too short to hear. Hold the button a little longer.")
        segments, _ = self.whisper.transcribe(
            audio, language="en", beam_size=1, vad_filter=True, condition_on_previous_text=False,
        )
        kept = [s for s in segments if s.no_speech_prob < NO_SPEECH_DROP and s.text.strip()]
        text = " ".join(s.text.strip() for s in kept).strip()
        speech = sum(s.end - s.start for s in kept)
        tone = None
        if self.tone and text and speech >= TONE_MIN_SPEECH_SECONDS:
            try:
                tone = self.tone.predict(audio)
            except Exception:  # pragma: no cover - the transcript is still useful on its own
                log.exception("voice tone failed")
        return Transcript(text=text, duration_sec=round(duration, 2), tone=tone)


def load_voice_service(models_dir: Path) -> VoiceService | None:
    whisper_dir = models_dir / "whisper"
    if not (whisper_dir / "model.bin").exists():
        log.warning("no whisper model at %s; voice check-ins are unavailable (run scripts/fetch_models.py)", whisper_dir)
        return None
    tone_dir = models_dir / "voice_tone"
    if not (tone_dir / "model.onnx").exists():
        log.warning("no voice tone model at %s; transcripts will have no tone reading", tone_dir)
        tone_dir = None
    try:
        svc = VoiceService(whisper_dir, tone_dir)
    except Exception:  # pragma: no cover - logged; voice stays off
        log.exception("failed to load the voice models")
        return None
    log.info("voice models loaded: %s", svc.version)
    return svc


@lru_cache
def get_voice_service() -> VoiceService | None:
    return load_voice_service(get_settings().models_dir)
