import os

from cryptography.fernet import Fernet

# Configure before any app module reads settings.
os.environ["MINDGUARD_ENC_KEY"] = Fernet.generate_key().decode()
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["MINDGUARD_DEMO_MODE"] = "1"
os.environ.pop("ANTHROPIC_API_KEY", None)

import pytest  # noqa: E402

from app.config import get_settings  # noqa: E402


@pytest.fixture
def fresh_db():
    """One fresh in-memory database per test, shared by `db` and `client`."""
    from app import db as dbmod

    get_settings.cache_clear()
    dbmod.init_db("sqlite://")
    yield dbmod


@pytest.fixture
def db(fresh_db):
    session = fresh_db.session_factory()()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client(fresh_db):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def anon(client):
    """A signed-in anonymous user."""
    r = client.post(
        "/api/auth/anonymous",
        json={"age_confirmed": True, "consent_version": "2026-12-01", "timezone": "Asia/Kolkata"},
    )
    assert r.status_code == 201, r.text
    return client
