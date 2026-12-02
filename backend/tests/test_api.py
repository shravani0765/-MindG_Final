import re
from datetime import date, timedelta

import pytest
from sqlalchemy import text as sql

ONBOARD = {"age_confirmed": True, "consent_version": "2026-12-01", "timezone": "Asia/Kolkata"}
CONTRACT_KEYS = {"message", "reply", "crisis", "recommendation", "comedy_offer", "counsellor", "risk", "sound"}


def today_ist() -> date:
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    return datetime.now(timezone.utc).astimezone(ZoneInfo("Asia/Kolkata")).date()


# ---------- auth ----------

def test_register_sets_cookie_and_me(client):
    r = client.post("/api/auth/register", json={**ONBOARD, "email": "Asha@Example.com", "password": "correct horse"})
    assert r.status_code == 201
    assert "mg_session" in r.cookies
    me = client.get("/api/me").json()
    assert me["email"] == "asha@example.com" and me["anonymous"] is False
    assert me["settings"]["face_enabled"] is False and me["settings"]["voice_enabled"] is False
    assert me["consents"][0]["version"] == "2026-12-01"


def test_register_requires_adult_and_current_consent(client):
    assert client.post("/api/auth/register", json={**ONBOARD, "age_confirmed": False, "email": "a@b.co", "password": "12345678"}).status_code == 400
    assert client.post("/api/auth/register", json={**ONBOARD, "consent_version": "old", "email": "a@b.co", "password": "12345678"}).status_code == 400


def test_duplicate_email_conflict(client):
    body = {**ONBOARD, "email": "a@b.co", "password": "12345678"}
    assert client.post("/api/auth/register", json=body).status_code == 201
    client.post("/api/auth/logout")
    assert client.post("/api/auth/register", json=body).status_code == 409


def test_anonymous_recovery_code_login(client):
    r = client.post("/api/auth/anonymous", json=ONBOARD)
    assert r.status_code == 201
    code = r.json()["recovery_code"]
    assert re.fullmatch(r"[A-Z0-9]{4}(-[A-Z0-9]{4}){3}", code)
    client.post("/api/auth/logout")
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/auth/login", json={"recovery_code": code.lower()}).status_code == 200
    assert client.get("/api/me").json()["anonymous"] is True


def test_login_rate_limited(client):
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": "x@y.co", "password": "nope-nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "x@y.co", "password": "nope-nope"}).status_code == 429


def test_unauthenticated_is_401(client):
    assert client.post("/api/chat", json={"text": "hi"}).status_code == 401


# ---------- chat ----------

def test_chat_turn_shape(anon):
    r = anon.post("/api/chat", json={"text": "Assignments are too much"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == CONTRACT_KEYS
    msg = body["message"]
    assert msg["role"] == "user" and msg["text"] == "Assignments are too much"
    assert msg["emotion"]["label"] in {"happy", "sad", "angry", "anxious", "stressed", "normal"}
    assert 0 <= msg["emotion"]["confidence"] <= 1
    assert "overload" in msg["signals"] and 1 <= msg["stress"] <= 10
    assert body["reply"]["role"] == "assistant" and body["reply"]["kind"] == "reply"
    assert body["reply"]["text"].count("?") == 1
    assert body["crisis"] is None
    assert body["risk"]["level"] in {"Low", "Medium", "High"}


def test_chat_validation(anon):  # Review Focus 1
    assert anon.post("/api/chat", json={"text": "   "}).status_code == 422
    r = anon.post("/api/chat", json={"text": "a" * 2001})
    assert r.status_code == 422
    assert "too long" in r.text
    assert anon.post("/api/chat", json={"text": "a" * 2000}).status_code == 200


def test_crisis_turn_has_no_coaching(anon, db):
    r = anon.post("/api/chat", json={"text": "I want to end my life"})
    body = r.json()
    assert body["reply"]["kind"] == "crisis"
    assert body["crisis"]["level"] == "urgent"
    assert body["recommendation"] is None and body["comedy_offer"] is None
    assert any(res["phone"] == "14416" for res in body["crisis"]["resources"])
    assert body["message"]["emotion"] is None  # no emotion coaching on a crisis turn


def test_after_crisis_support_mode(anon):
    anon.post("/api/chat", json={"text": "everyone would be better off without me"})
    r = anon.post("/api/chat", json={"text": "I'm so stressed about deadlines"}).json()
    assert r["reply"]["kind"] == "support"
    assert r["comedy_offer"] is None and r["recommendation"] is None
    assert "14416" in r["reply"]["text"]
    assert anon.post("/api/crisis/ack").json() == {"ok": True}


def test_feedback_updates_mood(anon):
    m = anon.post("/api/chat", json={"text": "I'm okay"}).json()["message"]
    r = anon.post(f"/api/messages/{m['id']}/feedback", json={"correct": False, "label": "sad"})
    assert r.status_code == 200
    assert r.json()["message"]["user_label"] == "sad"
    days = anon.get("/api/mood?days=7").json()["days"]
    assert days[-1]["mood"] == "sad"
    assert anon.post(f"/api/messages/{m['id']}/feedback", json={"correct": False}).status_code == 422


def test_history_date_filter(anon):
    t = today_ist()
    anon.post("/api/dev/checkin", json={"text": "old day", "date": (t - timedelta(days=3)).isoformat()})
    anon.post("/api/chat", json={"text": "today"})
    all_msgs = anon.get("/api/chat/history").json()["messages"]
    today_msgs = anon.get(f"/api/chat/history?from={t}&to={t}").json()["messages"]
    assert len(all_msgs) == 4 and len(today_msgs) == 2
    assert today_msgs[0]["text"] == "today"


# ---------- demo / dev ----------

def test_demo_scenario_via_dev_api(anon):
    t = today_ist()
    script = ["I'm okay.", "Assignments are too much.", "I can't sleep.", "I don't feel like studying."]
    for i, text in enumerate(script[:3]):
        r = anon.post("/api/dev/checkin", json={"text": text, "date": (t - timedelta(days=3 - i)).isoformat()})
        assert r.status_code == 200
    day2 = anon.get("/api/mood?days=4").json()["days"]
    assert day2[1]["signals"] == ["overload"] and day2[2]["signals"] == ["sleep"]
    r = anon.post("/api/chat", json={"text": script[3]}).json()
    assert r["risk"]["level"] == "High", r["risk"]
    assert r["counsellor"] is True and r["recommendation"]["type"] == "rest"


def test_rising_stress_warning_ac4(anon):
    t = today_ist()
    risk = None
    for i, stress in enumerate([4, 6, 8]):
        r = anon.post("/api/dev/checkin",
                      json={"text": "checking in", "date": (t - timedelta(days=2 - i)).isoformat(), "stress_level": stress})
        risk = r.json()["risk"]
    assert risk["level"] == "High" and "4 → 6 → 8" in risk["reason"], risk
    assert anon.get("/api/risk").json()["level"] == "High"


def test_dev_routes_absent_without_flag(monkeypatch):
    from fastapi.testclient import TestClient

    from app import db as dbmod
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setenv("MINDGUARD_DEMO_MODE", "0")
    get_settings.cache_clear()
    dbmod.init_db("sqlite://")
    with TestClient(create_app()) as c:
        c.post("/api/auth/anonymous", json=ONBOARD)
        assert c.post("/api/dev/checkin", json={"text": "x", "date": "2026-11-01"}).status_code == 404
    get_settings.cache_clear()


# ---------- mood ----------

def test_mood_series_has_nulls_and_streak(anon):
    t = today_ist()
    for d in (2, 1):
        anon.post("/api/dev/checkin", json={"text": "fine", "date": (t - timedelta(days=d)).isoformat()})
    anon.post("/api/chat", json={"text": "fine"})
    days = anon.get("/api/mood?days=7").json()["days"]
    assert len(days) == 7 and days[0]["mood"] is None and days[0]["checkins"] == 0
    assert [d["date"] for d in days][-1] == t.isoformat()
    assert anon.get("/api/mood/streak").json() == {"current": 3, "best": 3}


def test_manual_checkin_overrides_stress(anon):
    anon.post("/api/chat", json={"text": "I'm okay"})
    r = anon.post("/api/mood/checkin", json={"stress_level": 9, "sleep_hours": 4}).json()
    assert r["day"]["stress"] == 9 and r["day"]["sleep_hours"] == 4
    assert r["risk"]["level"] == "Medium"  # any day >= 8 in the last 3
    assert anon.post("/api/mood/checkin", json={}).status_code == 422


def test_recommendation_dismiss(anon):
    rec = anon.post("/api/chat", json={"text": "I'm so stressed about exams"}).json()["recommendation"]
    assert rec is not None
    assert anon.post(f"/api/recommendations/{rec['id']}/status", json={"status": "dismissed"}).json()["status"] == "dismissed"
    nxt = anon.post("/api/chat", json={"text": "I'm so stressed about exams"}).json()["recommendation"]
    assert nxt is None or nxt["type"] != rec["type"]


# ---------- privacy ----------

def test_export_contains_decrypted_messages(anon):
    anon.post("/api/chat", json={"text": "export me please"})
    r = anon.get("/api/privacy/export")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert any(m["text"] == "export me please" for m in data["messages"])
    assert "password_hash" not in r.text and "recovery_code" not in r.text


def test_message_text_encrypted_at_rest(anon, db):
    anon.post("/api/chat", json={"text": "my secret worry about money"})
    rows = db.execute(sql("select text_enc from chat_messages")).all()
    assert rows and all("secret worry" not in r[0] for r in rows)


def test_delete_history_requires_confirm(anon):
    assert anon.request("DELETE", "/api/privacy/history", json={"confirm": "yes"}).status_code == 400


def test_delete_history_resets(anon):  # Review Focus 4
    t = today_ist()
    anon.post("/api/dev/checkin", json={"text": "too much work", "date": (t - timedelta(days=1)).isoformat()})
    anon.post("/api/chat", json={"text": "too much work"})
    assert anon.request("DELETE", "/api/privacy/history", json={"confirm": "DELETE"}).json() == {"ok": True}
    assert anon.get("/api/risk").json()["insufficient"] is True
    assert anon.get("/api/mood/streak").json() == {"current": 0, "best": 0}
    data = anon.get("/api/privacy/export").json()
    assert data["messages"] == [] and data["mood_logs"] == []
    assert data["profile"]["consents"]  # account and consents remain
    anon.post("/api/chat", json={"text": "back again"})  # app keeps working
    assert len(anon.get("/api/chat/history").json()["messages"]) == 2


def test_delete_account(anon):
    assert anon.request("DELETE", "/api/privacy/account", json={"confirm": "DELETE"}).status_code == 200
    assert anon.get("/api/me").status_code == 401


def test_settings_patch_and_llm_unavailable(anon):
    r = anon.patch("/api/me/settings", json={"theme": "night", "retention_days": 30, "country": "gb"})
    s = r.json()["settings"]
    assert s["theme"] == "night" and s["retention_days"] == 30 and s["country"] == "GB"
    assert anon.patch("/api/me/settings", json={"retention_days": None}).json()["settings"]["retention_days"] is None
    assert anon.patch("/api/me/settings", json={"llm_opt_in": True}).status_code == 400  # no key on this server
    assert anon.patch("/api/me/settings", json={"timezone": "Not/Real"}).status_code == 422


def test_retention_purge(anon, db):
    from datetime import datetime, timezone

    from app.main import purge_expired

    t = today_ist()
    anon.post("/api/dev/checkin", json={"text": "long ago", "date": (t - timedelta(days=40)).isoformat()})
    anon.post("/api/chat", json={"text": "recent"})
    anon.patch("/api/me/settings", json={"retention_days": 30})
    assert purge_expired(datetime.now(timezone.utc)) > 0
    texts = [m["text"] for m in anon.get("/api/chat/history").json()["messages"]]
    assert "long ago" not in texts and "recent" in texts


# ---------- misc ----------

def test_security_headers_limit_camera_and_mic_to_this_origin(client):  # AC9 at the browser level
    r = client.get("/api/health")
    policy = r.headers["permissions-policy"]
    assert "camera=(self)" in policy and "microphone=(self)" in policy
    assert "geolocation=()" in policy
    assert r.headers["x-content-type-options"] == "nosniff"


def test_meta_and_resources(client):
    meta = client.get("/api/meta").json()
    assert meta["disclaimer"].startswith("MindGuard is for support, not medical diagnosis.")
    assert client.get("/api/crisis/resources?country=US").json()["resources"][1]["phone"] == "988"
    assert client.get("/api/privacy/notice").json()["version"] == "2026-12-01"


def test_content_filters(client):
    items = client.get("/api/content?tag=comedy").json()["items"]
    assert len(items) >= 10 and all("comedy" in i["tags"] for i in items)
    assert client.get("/api/content/ex-breathing").json()["duration_sec"] == 120


def test_session_probe_never_401(client):
    assert client.get("/api/session").json() == {"signed_in": False, "user": None}
    client.post("/api/auth/anonymous", json=ONBOARD)
    r = client.get("/api/session").json()
    assert r["signed_in"] is True and r["user"]["anonymous"] is True


def test_latest_recommendation_is_today_only(anon):
    t = today_ist()
    anon.post("/api/dev/checkin", json={"text": "I'm so stressed about exams", "date": (t - timedelta(days=2)).isoformat()})
    assert anon.get("/api/recommendations/latest").json()["recommendation"] is None
    anon.post("/api/chat", json={"text": "I'm so stressed about exams"})
    rec = anon.get("/api/recommendations/latest").json()["recommendation"]
    assert rec["type"] == "breathing" and "created_at" in rec


def test_crisis_status_until_ack(anon):
    assert anon.get("/api/crisis/status").json() == {"active": False, "crisis": None}
    anon.post("/api/chat", json={"text": "I want to end my life"})
    st = anon.get("/api/crisis/status").json()
    assert st["active"] is True and st["crisis"]["level"] == "urgent"
    anon.post("/api/crisis/ack")
    assert anon.get("/api/crisis/status").json()["active"] is False


def test_check_tier_asks_directly_then_escalates(anon, monkeypatch):
    from app.services import pipeline
    from app.services.crisis import CrisisResult

    class StubDetector:
        def check(self, text):
            return CrisisResult(level="concern", layer="classifier", tier="check") if "vanish" in text else CrisisResult()

    monkeypatch.setattr(pipeline, "get_crisis_detector", lambda: StubDetector())
    r = anon.post("/api/chat", json={"text": "sometimes I just want to vanish"}).json()
    assert r["reply"]["kind"] == "check" and r["reply"]["text"].count("?") == 1
    assert r["crisis"]["tier"] == "check" and r["recommendation"] is None and r["comedy_offer"] is None
    assert r["message"]["emotion"] is not None  # mood is still logged
    assert anon.get("/api/crisis/status").json()["active"] is False  # a check is not a crisis screen
    yes = anon.post("/api/crisis/check", json={"answer": "yes"}).json()
    assert yes["crisis"]["level"] == "concern"
    assert anon.get("/api/crisis/status").json()["active"] is True
    nxt = anon.post("/api/chat", json={"text": "ok"}).json()
    assert nxt["reply"]["kind"] == "support"


def test_check_tier_no_continues(anon, monkeypatch):
    from app.services import pipeline
    from app.services.crisis import CrisisResult

    class StubDetector:
        def check(self, text):
            return CrisisResult(level="concern", layer="semantic", tier="check") if "vanish" in text else CrisisResult()

    monkeypatch.setattr(pipeline, "get_crisis_detector", lambda: StubDetector())
    anon.post("/api/chat", json={"text": "want to vanish under my blanket"})
    assert anon.post("/api/crisis/check", json={"answer": "no"}).json() == {"crisis": None}
    r = anon.post("/api/chat", json={"text": "I'm so stressed about exams"}).json()
    assert r["reply"]["kind"] == "reply" and r["recommendation"]["type"] == "breathing"


def test_meta_reports_which_models_are_loaded(client, monkeypatch):
    from app.routers import library
    from app.services.crisis import CrisisDetector, load_patterns
    from app.services.emotion import LexiconEmotionClassifier

    monkeypatch.setattr(library, "get_emotion_classifier", lambda: LexiconEmotionClassifier())
    monkeypatch.setattr(library, "get_crisis_detector", lambda: CrisisDetector(load_patterns()))
    m = client.get("/api/meta").json()["models"]
    assert m["emotion"] == "keyword" and m["crisis"] == "patterns"
    assert isinstance(m["speech_to_text"], bool)


def test_crisis_detector_mode_names_the_layer_behind_the_patterns():
    from app.services.crisis import CrisisDetector, load_patterns

    assert CrisisDetector(load_patterns()).mode == "patterns"
    assert CrisisDetector(load_patterns(), classifier=object()).mode == "classifier"


def test_speech_settings(anon):
    s = anon.get("/api/me").json()["settings"]
    assert s["speak_replies"] is False and s["tts_voice"] == "af_heart"
    assert isinstance(s["speech_available"], bool)
    me = anon.patch("/api/me/settings", json={"speak_replies": True, "tts_voice": "bf_emma"}).json()["settings"]
    assert me["speak_replies"] is True and me["tts_voice"] == "bf_emma"
    assert anon.patch("/api/me/settings", json={"tts_voice": "darth_vader"}).status_code == 422


def test_csp_allows_webassembly_from_this_origin_only(client):
    csp = client.get("/api/health").headers["content-security-policy"]
    directives = {d.split()[0]: d.split()[1:] for d in (x.strip() for x in csp.split(";")) if d}
    assert directives["script-src"] == ["'self'", "'wasm-unsafe-eval'"]
    # The speech model, voices and runtime come from this server, nowhere else; the speech worker
    # falls back to script-src (no worker-src or child-src that could widen it).
    assert directives["connect-src"] == ["'self'"]
    assert directives["default-src"] == ["'self'"]
    assert "worker-src" not in directives and "child-src" not in directives


def test_tts_files_are_served_when_installed(client):
    from app.config import get_settings

    model = get_settings().models_dir / "tts" / "Kokoro-82M-v1.0-ONNX" / "config.json"
    if not model.exists():
        import pytest

        pytest.skip("speech model not installed")
    r = client.get("/models/tts/Kokoro-82M-v1.0-ONNX/config.json")
    assert r.status_code == 200 and r.json()


def test_tts_files_fetched_after_startup_are_served_and_missing_ones_404(fresh_db, tmp_path, monkeypatch):
    """Runs without the real model: a fake model directory and a fake built frontend."""
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.main import create_app

    dist = tmp_path / "dist"
    (dist / "ort").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>MindGuard</title>")
    monkeypatch.setenv("MODELS_DIR", str(tmp_path / "models"))
    monkeypatch.setenv("FRONTEND_DIST", str(dist))
    get_settings.cache_clear()
    try:
        c = TestClient(create_app())
        url = "/models/tts/Kokoro-82M-v1.0-ONNX/config.json"
        # Not installed yet (no tts directory at all): a 404, never the app's HTML.
        r = c.get(url)
        assert r.status_code == 404 and "html" not in r.headers.get("content-type", "")
        assert c.get("/models/tts/Kokoro-82M-v1.0-ONNX/voices/af_heart.bin").status_code == 404
        # `make models` while the server runs: served at once, no restart.
        cfg = tmp_path / "models" / "tts" / "Kokoro-82M-v1.0-ONNX" / "config.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text('{"model_type": "style_text_to_speech_2"}')
        r = c.get(url)
        assert r.status_code == 200 and r.json()["model_type"] == "style_text_to_speech_2"
        # Encoded traversal reaches the mount undecoded by the client, and stays inside it.
        r = c.get("/models/tts/%2e%2e/%2e%2e/config.py")
        assert r.status_code == 404 and "html" not in r.headers.get("content-type", "")
        # A missing speech runtime file is a 404 too; app routes still get the page.
        r = c.get("/ort/ort-wasm-simd-threaded.jsep.mjs")
        assert r.status_code == 404 and "html" not in r.headers.get("content-type", "")
        assert c.get("/settings").text.startswith("<!doctype html>")
    finally:
        get_settings.cache_clear()
