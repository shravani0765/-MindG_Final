"""Runtime configuration, read from the environment (and backend/.env if present)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent

CONSENT_VERSION = "2026-12-01"
DISCLAIMER = (
    "MindGuard is for support, not medical diagnosis. "
    "If you feel unsafe, please seek immediate help."
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    # "production" turns off conveniences such as the auto-generated dev encryption key.
    mindguard_env: str = "development"
    database_url: str = f"sqlite:///{BACKEND_DIR / 'var' / 'mindguard.db'}"

    # Fernet key for message text at rest. Generate: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    mindguard_enc_key: str | None = None

    # Enables /api/dev/* (backdated check-ins for demos and tests). Never set in production.
    mindguard_demo_mode: bool = False
    # Face check-ins are off: the face reader did not pass its accuracy check on unseen people
    # (ml/reports/face_report.md). An operator can switch them on knowingly, e.g. for a demo.
    mindguard_face_checkins: bool = False

    # Optional Claude provider. Users must still opt in individually.
    anthropic_api_key: str | None = None
    mindguard_llm_model: str = "claude-opus-5-5"
    llm_timeout_seconds: float = 6.0

    models_dir: Path = BACKEND_DIR / "app" / "models"
    frontend_dist: Path = BACKEND_DIR.parent / "frontend" / "dist"

    session_days: int = 30
    cookie_secure: bool = False
    grievance_contact: str = "privacy@mindguard.local"

    @property
    def is_production(self) -> bool:
        return self.mindguard_env.lower() == "production"

    @property
    def llm_available(self) -> bool:
        return bool(self.anthropic_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
