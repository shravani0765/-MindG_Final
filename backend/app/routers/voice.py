"""Voice check-ins (design §4.6): one recorded clip in, its transcript and tone reading out.

The clip is the raw request body (Content-Type audio/webm, audio/ogg or audio/mp4), not a form:
nothing is parsed or spooled before the checks below, and the body is read into memory with a cap,
so a recording never touches the disk. A non-form content type also makes cross-site posts need a
CORS preflight, which this API never grants.
"""

import logging
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from app.auth import current_user
from app.orm import User
from app.services import voice as voicesvc
from app.services.fusion import map_voice

router = APIRouter(prefix="/api/voice", tags=["voice"])
log = logging.getLogger("mindguard.voice")


async def _read_capped(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdigit() or int(declared) > limit):
        raise HTTPException(413, "That recording is too large. Keep it under a minute.")
    chunks, total = [], 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise HTTPException(413, "That recording is too large. Keep it under a minute.")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post("/transcribe")
async def transcribe(request: Request, user: User = Depends(current_user)):
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).netloc != request.headers.get("host"):
        raise HTTPException(403, "Cross-site request refused.")
    if not user.mic_permission:
        raise HTTPException(403, "Turn on voice check-ins in Settings first.")
    svc = voicesvc.get_voice_service()
    if svc is None:
        raise HTTPException(503, "Voice check-ins are not available on this server.")
    ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if not (ctype.startswith("audio/") or ctype in ("video/webm", "application/octet-stream")):
        raise HTTPException(415, "That doesn't look like an audio recording.")
    limiter = request.app.state.voice_limiter
    limiter.check(user.id)
    limiter.fail(user.id)  # counts every request, not only failures

    data = await _read_capped(request, voicesvc.MAX_UPLOAD_BYTES)
    try:
        out = await run_in_threadpool(svc.transcribe, data)
    except voicesvc.VoiceError as exc:
        raise HTTPException(400, str(exc)) from None
    except voicesvc.VoiceBusy as exc:
        raise HTTPException(503, str(exc)) from None
    finally:
        del data  # nothing about the audio outlives the request
    log.info("voice clip transcribed: %.1fs, %d chars, tone=%s", out.duration_sec, len(out.text), out.tone is not None)

    tone = None
    if out.tone is not None and (mapped := map_voice(out.tone)) is not None:
        label = max(mapped, key=lambda k: mapped[k])
        tone = {"label": label, "confidence": round(mapped[label], 4)}
    return {"text": out.text, "duration_sec": out.duration_sec, "tone": tone, "tone_raw": out.tone}
