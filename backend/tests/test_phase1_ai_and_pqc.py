import os
from unittest.mock import patch
from uuid import UUID

import bcrypt
import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_yazh.db"

from app.core.config import get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.services.llm_provider import reset_provider_state  # noqa: E402
from app.services.safety import filter_ai_output  # noqa: E402


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    get_settings.cache_clear()
    reset_provider_state()
    yield
    get_settings.cache_clear()
    reset_provider_state()


client = TestClient(app)


def _setup_family():
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": "ai_pqc@example.com", "password": "StrongPassword123!", "display_name": "Anita"},
    )
    assert reg.status_code == 201
    p_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    child = client.post(
        "/api/v1/children",
        headers=p_headers,
        json={"display_name": "Riya", "birth_year": 2015, "grade": "5", "interests": ["astronomy"]},
    ).json()
    child_id = child["id"]
    code = client.post(f"/api/v1/children/{child_id}/pairing-code", headers=p_headers).json()["code"]
    pair = client.post("/api/v1/auth/pair-device", json={"code": code, "device_name": "RiyaWeb"}).json()
    c_headers = {"Authorization": f"Bearer {pair['access_token']}"}
    return p_headers, c_headers, child_id


def test_emergent_primary_provider_retry_and_status(monkeypatch):
    p_headers, _, _ = _setup_family()
    monkeypatch.setenv("EMERGENT_API_KEY", "sk-emergent-test-only")
    monkeypatch.setenv("LLM_API_KEY", "sk-or-fallback-only")
    get_settings.cache_clear()

    st = client.get("/api/v1/ai-provider/status", headers=p_headers)
    assert st.status_code == 200
    body = st.json()
    assert body["primary_provider"] == "emergent"
    assert body["emergent_configured"] is True
    assert body["active_mode"] == "emergent_configured_unverified"
    assert "sk-emergent-test-only" not in st.text

    calls = []

    class _Resp500:
        status_code = 500

    class _RespOk:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "Try splitting 45 into 30 and 15!"}}]}

    def _fake_post(url, **kwargs):
        calls.append((url, kwargs.get("headers", {})))
        return _Resp500() if len(calls) == 1 else _RespOk()

    from app.services.llm_provider import call_llm_chat

    with patch("app.services.llm_provider.httpx.post", side_effect=_fake_post):
        out = call_llm_chat([{"role": "user", "content": "Help me divide 45 by 1.5"}], use_cache=False)

    assert out == "Try splitting 45 into 30 and 15!"
    assert len(calls) == 2
    assert calls[0][0].startswith("https://integrations.emergentagent.com/llm")
    assert calls[0][1]["Authorization"] == "Bearer sk-emergent-test-only"
    assert client.get("/api/v1/ai-provider/status", headers=p_headers).json()["active_mode"] == "emergent_live"

    # When Emergent returns 403, controlled fallback triggers and status reflects fallback honestly
    class _Resp403:
        status_code = 403

    class _FallbackOk:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "Fallback hint works!"}}]}

    fb_calls = []

    def _fake_fallback(url, **kwargs):
        fb_calls.append(url)
        return _Resp403() if "emergentagent.com" in url else _FallbackOk()

    with patch("app.services.llm_provider.httpx.post", side_effect=_fake_fallback):
        fb_out = call_llm_chat([{"role": "user", "content": "Give hint"}], use_cache=False)

    assert fb_out == "Fallback hint works!"
    assert any("emergentagent.com" in u for u in fb_calls)
    assert any("openrouter.ai" in u for u in fb_calls)
    st_after = client.get("/api/v1/ai-provider/status", headers=p_headers).json()
    assert st_after["emergent_verified"] is False
    assert "openrouter_fallback" in st_after["active_mode"]


def test_personalized_plan_anti_spoiler_and_progress_analytics(monkeypatch):
    p_headers, c_headers, child_id = _setup_family()
    monkeypatch.setenv("EMERGENT_API_KEY", "")
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()

    # 1. Parent generates personalized plan with goal & focus subject
    plan = client.post(
        f"/api/v1/children/{child_id}/ai-plan/generate",
        headers=p_headers,
        json={"learning_goal": "Master multiplication", "focus_subjects": ["fractions"]},
    )
    assert plan.status_code == 200
    tasks = plan.json()
    assert len(tasks) == 3
    assert all(t["status"] == "proposed" for t in tasks)
    assert any("Objective:" in t["description"] for t in tasks)

    # Approve all proposed tasks
    client.post(f"/api/v1/children/{child_id}/ai-plan/approve-all", headers=p_headers)

    # 2. Anti-spoiler: asking Buddy to compute active quiz numbers returns a clue, not the answer
    quiz_task = next(t for t in tasks if t["verification_type"] == "auto" and t["questions"])
    prompt_text = quiz_task["questions"][0]["prompt"]
    ask = client.post(
        f"/api/v1/children/{child_id}/ask",
        headers=c_headers,
        json={"question": f"What is {prompt_text}"},
    )
    assert ask.status_code == 200
    assert "clue" in ask.json()["answer"].lower() or "hint" in ask.json()["answer"].lower()

    # 3. Wrong voice answer explains mistake without spoiling answer, then right answer earns points
    wrong_turn = client.post(
        f"/api/v1/children/{child_id}/voice/turn",
        headers=c_headers,
        json={"user_text": "my answer is 999", "history": []},
    )
    assert wrong_turn.status_code == 200
    assert wrong_turn.json()["points_awarded"] == 0
    assert "999" in wrong_turn.json()["reply_text"]

    # Solve quiz via submit endpoint & inspect weekly progress analytics
    sub = client.post(
        f"/api/v1/tasks/{quiz_task['id']}/submit",
        headers=c_headers,
        json={"client_uuid": "p1-quiz-solve", "answer_text": "8"},
    )
    assert sub.status_code == 200

    report = client.get(f"/api/v1/children/{child_id}/reports/weekly", headers=p_headers)
    assert report.status_code == 200
    rep = report.json()
    assert rep["quiz_attempts_7d"] >= 1
    assert len(rep["strengths"]) >= 1
    assert len(rep["learning_gaps"]) >= 1
    assert rep["recommended_goal"]
    assert rep["category_breakdown"]


def test_output_safety_filter_blocks_spoilers_and_urls():
    ok_safe, cleaned, _ = filter_ai_output("Visit https://evil.example.com and answer 14", forbidden_answer="14")
    assert ok_safe is False
    assert "14" not in cleaned

    ok_url, url_cleaned, _ = filter_ai_output("Check https://spam.example.com for help")
    assert ok_url is True
    assert "https://spam.example.com" not in url_cleaned


def test_argon2id_hashing_legacy_bcrypt_upgrade_and_pqc_status():
    p_headers, _, _ = _setup_family()

    # Verify newly registered user has Argon2id hash
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == "ai_pqc@example.com").first()
        assert user is not None
        assert user.password_hash.startswith("$argon2id$")

        # Simulate legacy bcrypt account from earlier release
        legacy_pw = "LegacyPassword99!"
        legacy_hash = bcrypt.hashpw(legacy_pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
        legacy_user = User(
            role="parent",
            email="legacy_bcrypt@example.com",
            password_hash=legacy_hash,
            display_name="LegacyParent",
        )
        db.add(legacy_user)
        db.commit()
    finally:
        db.close()

    # Legacy bcrypt user can still log in seamlessly and is upgraded to Argon2id in place
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "legacy_bcrypt@example.com", "password": "LegacyPassword99!"},
    )
    assert login.status_code == 200
    assert "access_token" in login.json()

    db = SessionLocal()
    try:
        upgraded = db.query(User).filter(User.email == "legacy_bcrypt@example.com").first()
        assert upgraded is not None
        assert upgraded.password_hash.startswith("$argon2id$")
    finally:
        db.close()

    # PQC status never falsely claims PQ verification from HTTP or spoofable proxy headers
    local_pqc = client.get("/api/v1/auth/pqc-status")
    assert local_pqc.status_code == 200
    assert local_pqc.json()["current_request_pq_verified"] is False
    assert local_pqc.json()["pq_status_level"] == "conventional_or_local_http"
    assert "Argon2id" in local_pqc.json()["password_hashing"]

    spoofed_pqc = client.get(
        "/api/v1/auth/pqc-status",
        headers={"X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.10"},
    )
    assert spoofed_pqc.status_code == 200
    assert spoofed_pqc.json()["current_request_pq_verified"] is False
    assert "X25519MLKEM768" in spoofed_pqc.json()["configured_pq_key_exchange"]


def test_competition_demo_7_step_workflow(monkeypatch):
    p_headers, c_headers, child_id = _setup_family()
    monkeypatch.setenv("EMERGENT_API_KEY", "")
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()

    # Disable bedtime/school lock for deterministic demo unlock test
    client.put(
        f"/api/v1/children/{child_id}/rules",
        headers=p_headers,
        json={
            "points_per_minute": 2.0,
            "daily_max_minutes": 60,
            "bedtime_start": "23:59:00",
            "bedtime_end": "00:00:00",
            "school_hours": {"enabled": False},
        },
    )

    # 1-2. Parent creates goal -> AI generates personalized plan (still proposed, child cannot unlock yet)
    plan = client.post(
        f"/api/v1/children/{child_id}/ai-plan/generate",
        headers=p_headers,
        json={"learning_goal": "Speed & distance word problems", "focus_subjects": ["math"]},
    ).json()
    assert len(plan) == 3
    assert client.post(
        f"/api/v1/children/{child_id}/unlock-requests",
        headers=c_headers,
        json={"minutes": 5},
    ).status_code == 400

    # Parent approves plan
    approved = client.post(f"/api/v1/children/{child_id}/ai-plan/approve-all", headers=p_headers).json()
    quiz_task = next(t for t in approved if t["verification_type"] == "auto" and t["questions"])

    # 3-5. Child attempts wrong answer -> coach gives mistake feedback; then solves quiz -> earns points
    wrong = client.post(
        f"/api/v1/tasks/{quiz_task['id']}/submit",
        headers=c_headers,
        json={"client_uuid": "demo-wrong-1", "answer_text": "999"},
    ).json()
    assert wrong["parent_decision"] == "rejected"
    assert wrong["points_awarded"] == 0
    assert wrong["ai_feedback"]

    right = client.post(
        f"/api/v1/tasks/{quiz_task['id']}/submit",
        headers=c_headers,
        json={"client_uuid": "demo-right-2", "answer_text": "8"},
    ).json()
    assert right["parent_decision"] == "approved"
    assert right["points_awarded"] >= 15

    # 6. Parent sees learning progress analytics
    report = client.get(f"/api/v1/children/{child_id}/reports/weekly", headers=p_headers).json()
    assert report["tasks_completed_7d"] >= 1
    assert report["quiz_attempts_7d"] >= 2
    assert report["strengths"] and report["recommended_goal"]

    # 7. Child redeems earned points for HMAC-signed screen unlock
    grant = client.post(
        f"/api/v1/children/{child_id}/unlock-requests",
        headers=c_headers,
        json={"minutes": 5, "app_group": "video"},
    )
    assert grant.status_code == 200
    assert grant.json()["minutes"] == 5
    assert grant.json()["signature"]
