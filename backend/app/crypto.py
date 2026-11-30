"""Encryption at rest for message text (Fernet: AES-128-CBC + HMAC-SHA256)."""

from functools import lru_cache

from cryptography.fernet import Fernet

from app.config import BACKEND_DIR, get_settings


def _load_key() -> bytes:
    settings = get_settings()
    if settings.mindguard_enc_key:
        return settings.mindguard_enc_key.encode()
    if settings.is_production:
        raise RuntimeError("MINDGUARD_ENC_KEY must be set in production")
    # Development convenience: a per-checkout key kept out of git (backend/var is ignored).
    key_file = BACKEND_DIR / "var" / "dev.key"
    if not key_file.exists():
        key_file.parent.mkdir(parents=True, exist_ok=True)
        key_file.write_bytes(Fernet.generate_key())
        key_file.chmod(0o600)
    return key_file.read_bytes().strip()


@lru_cache
def _fernet() -> Fernet:
    return Fernet(_load_key())


def encrypt(plain: str) -> str:
    return _fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> str:
    return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
