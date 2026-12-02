"""FastAPI application: API routers, security headers, SPA hosting, model warm-up, retention purge."""

import asyncio
import contextlib
import logging
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import delete, select

from app import db as dbmod
from app.auth import RateLimiter
from app.config import get_settings
from app.orm import BurnoutPrediction, ChatMessage, CrisisEvent, MoodLog, Recommendation, User

log = logging.getLogger("mindguard")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    # Camera and microphone: this origin only, and the app asks only after the user switches the
    # feature on and taps the button (AC9, design §4.6). Location and the rest stay blocked.
    "Permissions-Policy": "camera=(self), microphone=(self), geolocation=(), payment=(), usb=()",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data:; media-src 'self' https://upload.wikimedia.org; "
        # 'wasm-unsafe-eval': the in-browser speech model (onnxruntime-web) compiles WebAssembly. Every
        # file it needs is served from this origin (/ort, /models/tts); nothing is fetched elsewhere.
        "style-src 'self' 'unsafe-inline'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; font-src 'self' data:; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
}


class OptionalStaticFiles(StaticFiles):
    """Static files from a directory that may not exist yet: until it does, every file is a 404."""

    async def check_config(self) -> None:  # Starlette would raise (a 500) for a missing directory
        return None


def purge_expired(now: datetime | None = None) -> int:
    """Delete data older than each user's chosen retention period. Returns rows deleted."""
    now = now or datetime.now(timezone.utc)
    session = dbmod.session_factory()()
    deleted = 0
    try:
        for user in session.scalars(select(User).where(User.retention_days.is_not(None))):
            cutoff = now - timedelta(days=user.retention_days)
            cutoff_date = cutoff.date()
            for stmt in (
                delete(ChatMessage).where(ChatMessage.user_id == user.id, ChatMessage.created_at < cutoff),
                delete(CrisisEvent).where(CrisisEvent.user_id == user.id, CrisisEvent.created_at < cutoff),
                delete(Recommendation).where(Recommendation.user_id == user.id, Recommendation.created_at < cutoff),
                delete(MoodLog).where(MoodLog.user_id == user.id, MoodLog.date < cutoff_date),
                delete(BurnoutPrediction).where(BurnoutPrediction.user_id == user.id, BurnoutPrediction.date < cutoff_date),
            ):
                deleted += session.execute(stmt).rowcount or 0
        session.commit()
    finally:
        session.close()
    return deleted


async def _purge_loop() -> None:
    while True:
        try:
            n = purge_expired()
            if n:
                log.info("retention purge removed %d rows", n)
        except Exception:
            log.exception("retention purge failed")
        await asyncio.sleep(24 * 3600)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    if dbmod._engine is None:
        dbmod.init_db()
    # Warm the models so the first check-in is fast.
    from app.services.crisis import get_crisis_detector
    from app.services.emotion import get_emotion_classifier

    get_emotion_classifier()
    get_crisis_detector()
    from app.services.voice import get_voice_service

    await asyncio.to_thread(get_voice_service)
    task = asyncio.create_task(_purge_loop())
    try:
        yield
    finally:
        task.cancel()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="MindGuard API", version="0.1.0", lifespan=lifespan,
                  docs_url=None if settings.is_production else "/api/docs", openapi_url=None if settings.is_production else "/api/openapi.json")
    app.state.login_limiter = RateLimiter(limit=5, window=60)
    from app.services.voice import RATE_LIMIT as VOICE_RATE_LIMIT

    app.state.voice_limiter = RateLimiter(limit=VOICE_RATE_LIMIT, window=60)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    from app.routers import account, auth, chat, library, tracking, voice

    for r in (auth, account, chat, tracking, library, voice):
        app.include_router(r.router)
    if settings.mindguard_demo_mode and not settings.is_production:
        from app.routers import dev

        app.include_router(dev.router)
        log.warning("MINDGUARD_DEMO_MODE is on: /api/dev routes are enabled")

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    async def api_not_found(path: str):
        return JSONResponse({"detail": "Not found"}, status_code=404)

    # Spoken replies: the Kokoro model and voices, served from here so the browser never needs a
    # third-party fetch (frontend/src/lib/tts.worker.ts). Always mounted, so models fetched after
    # start-up are served without a restart, and a missing file is a 404, never the app's index.html
    # (which the browser would otherwise cache as the model's config).
    app.mount("/models/tts", OptionalStaticFiles(directory=settings.models_dir / "tts", check_dir=False), name="tts")

    dist = settings.frontend_dist
    if (dist / "index.html").exists():
        if (dist / "assets").exists():
            app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
        async def spa(path: str):
            candidate = (dist / path).resolve()
            if path and candidate.is_file() and dist.resolve() in candidate.parents:
                return FileResponse(candidate)
            if path.startswith(("models/", "ort/", "assets/")):
                # A missing runtime or model file must fail as itself, not load the app's HTML.
                return JSONResponse({"detail": "Not found"}, status_code=404)
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
