import os
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_yazh.db"

from app.core.config import get_settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services.llm_provider import reset_provider_state  # noqa: E402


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


def _setup_parent_and_child(email: str, child_name: str):
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "display_name": "Parent"},
    )
    assert reg.status_code == 201, reg.text
    p_headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    c_res = client.post(
        "/api/v1/children",
        headers=p_headers,
        json={"display_name": child_name, "birth_year": 2016, "grade": "4", "interests": ["math"]},
    )
    assert c_res.status_code == 201, c_res.text
    child_id = c_res.json()["id"]
    pair_code = client.post(f"/api/v1/children/{child_id}/pairing-code", headers=p_headers).json()["code"]
    pair = client.post("/api/v1/auth/pair-device", json={"code": pair_code, "device_name": "TestPhone"})
    assert pair.status_code == 200, pair.text
    c_headers = {"Authorization": f"Bearer {pair.json()['access_token']}"}
    return p_headers, c_headers, child_id


def _valid_jpeg_bytes() -> bytes:
    return b"\xff\xd8\xff\xe0" + (b"JFIF_VALID_IMAGE_PAYLOAD" * 10)


# ---------------------------------------------------------------------------
# FIX A: Task Evidence Ownership & Object-Key Authorization
# ---------------------------------------------------------------------------
def test_evidence_idor_cross_task_and_cross_child_blocked():
    p1_headers, c1_headers, child1_id = _setup_parent_and_child("p1@example.com", "ChildOne")
    p2_headers, c2_headers, child2_id = _setup_parent_and_child("p2@example.com", "ChildTwo")

    t1_a = client.post(
        f"/api/v1/children/{child1_id}/tasks",
        headers=p1_headers,
        json={"title": "Task 1A", "category": "chore", "verification_type": "photo", "points": 15},
    ).json()["id"]
    t1_b = client.post(
        f"/api/v1/children/{child1_id}/tasks",
        headers=p1_headers,
        json={"title": "Task 1B", "category": "chore", "verification_type": "photo", "points": 15},
    ).json()["id"]
    t2 = client.post(
        f"/api/v1/children/{child2_id}/tasks",
        headers=p2_headers,
        json={"title": "Task 2", "category": "chore", "verification_type": "photo", "points": 15},
    ).json()["id"]

    up = client.post(
        f"/api/v1/tasks/{t1_a}/evidence",
        headers=c1_headers,
        files={"file": ("proof.jpg", _valid_jpeg_bytes(), "image/jpeg")},
    )
    assert up.status_code == 200
    ev_key = up.json()["evidence_ref"]

    # 1. Legitimate parent can download their child's evidence
    ok_dl = client.get(f"/api/v1/tasks/{t1_a}/evidence/{ev_key}", headers=p1_headers)
    assert ok_dl.status_code == 200
    assert ok_dl.content == _valid_jpeg_bytes()

    # 2. Other parent attempting to download via victim task_id -> 403
    other_parent_dl = client.get(f"/api/v1/tasks/{t1_a}/evidence/{ev_key}", headers=p2_headers)
    assert other_parent_dl.status_code == 403

    # 3. Cross-task access (same family, different task) MUST be rejected
    cross_task_dl = client.get(f"/api/v1/tasks/{t1_b}/evidence/{ev_key}", headers=p1_headers)
    assert cross_task_dl.status_code == 403

    # 4. Cross-parent/child access using attacker's own task_id MUST be rejected
    cross_child_dl = client.get(f"/api/v1/tasks/{t2}/evidence/{ev_key}", headers=p2_headers)
    assert cross_child_dl.status_code == 403

    # Submitting another task's evidence_ref MUST be rejected
    cross_sub = client.post(
        f"/api/v1/tasks/{t2}/submit",
        headers=c2_headers,
        json={"client_uuid": "cross-sub-1", "evidence_type": "photo", "evidence_ref": ev_key},
    )
    assert cross_sub.status_code == 403

    # 5. Manipulated object key & path traversal MUST be rejected
    for bad_key in ("..%2F..%2F.env", "bad_key.jpg.enc", f"{child1_id}_{t1_a}_../../etc/passwd", f"{child1_id}_{t1_a}_deadbeef.jpg.enc"):
        bad_dl = client.get(f"/api/v1/tasks/{t1_a}/evidence/{bad_key}", headers=p1_headers)
        assert bad_dl.status_code in (400, 403, 404)

    # 6. Missing / nonexistent evidence reference with valid key format -> 404
    missing_key = f"{child1_id}_{t1_a}_0123456789abcdef.jpg.enc"
    missing_dl = client.get(f"/api/v1/tasks/{t1_a}/evidence/{missing_key}", headers=p1_headers)
    assert missing_dl.status_code == 404


# ---------------------------------------------------------------------------
# FIX B: Webhook Authentication Fail-Closed
# ---------------------------------------------------------------------------
def test_webhook_fails_closed_when_secret_missing_or_invalid(monkeypatch):
    _, c_headers, child_id = _setup_parent_and_child("wh@example.com", "VoiceKid")
    conv_id = client.post(f"/api/v1/children/{child_id}/voice/session", headers=c_headers).json()["conversation_id"]
    payload = {
        "tool_call_id": "t1",
        "tool_name": "check_reward_balance",
        "parameters": {},
        "conversation_id": conv_id,
    }

    # 1. Missing server-side secret -> fail closed (503)
    monkeypatch.delenv("ELEVENLABS_WEBHOOK_SECRET", raising=False)
    get_settings.cache_clear()
    r_unset = client.post("/api/v1/webhooks/elevenlabs/tool", json=payload)
    assert r_unset.status_code == 503

    # 2. Empty server-side secret -> fail closed (503)
    monkeypatch.setenv("ELEVENLABS_WEBHOOK_SECRET", "   ")
    get_settings.cache_clear()
    r_empty = client.post("/api/v1/webhooks/elevenlabs/tool", json=payload)
    assert r_empty.status_code == 503

    # 3. Server secret configured, missing header -> 401
    monkeypatch.setenv("ELEVENLABS_WEBHOOK_SECRET", "super-secret-test-key")
    get_settings.cache_clear()
    r_missing = client.post("/api/v1/webhooks/elevenlabs/tool", json=payload)
    assert r_missing.status_code == 401

    # 4. Empty authentication header -> 401
    r_empty_hdr = client.post(
        "/api/v1/webhooks/elevenlabs/tool",
        headers={"X-Webhook-Secret": ""},
        json=payload,
    )
    assert r_empty_hdr.status_code == 401

    # 5. Incorrect authentication header (including non-ASCII) -> 401 (and secret not leaked in body)
    r_wrong = client.post(
        "/api/v1/webhooks/elevenlabs/tool",
        headers={"X-Webhook-Secret": "wrong-secret"},
        json=payload,
    )
    assert r_wrong.status_code == 401
    assert "super-secret-test-key" not in r_wrong.text

    from fastapi import HTTPException
    from app.api.v1.webhooks import _verify_webhook_secret

    with pytest.raises(HTTPException) as exc_info:
        _verify_webhook_secret("s\u00e9cret")
    assert exc_info.value.status_code == 401

    # 6. Correct secret succeeds for both tool and post-call webhooks
    r_ok = client.post(
        "/api/v1/webhooks/elevenlabs/tool",
        headers={"X-Webhook-Secret": "super-secret-test-key"},
        json=payload,
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["points_balance"] == 0

    r_post_ok = client.post(
        "/api/v1/webhooks/elevenlabs/post-call",
        headers={"X-Webhook-Secret": "super-secret-test-key"},
        json={"conversation_id": conv_id, "transcript": "hello", "summary": "ok", "time_in_call_secs": 5},
    )
    assert r_post_ok.status_code == 200


# ---------------------------------------------------------------------------
# FIX C: AI Photo Verification Must Not Fail Open
# ---------------------------------------------------------------------------
def test_photo_verification_never_fails_open(monkeypatch):
    p_headers, c_headers, child_id = _setup_parent_and_child("photo@example.com", "PhotoKid")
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
    task_id = client.post(
        f"/api/v1/children/{child_id}/tasks",
        headers=p_headers,
        json={"title": "Clean Desk Photo", "category": "chore", "verification_type": "photo", "points": 20},
    ).json()["id"]

    up = client.post(
        f"/api/v1/tasks/{task_id}/evidence",
        headers=c_headers,
        files={"file": ("desk.jpg", _valid_jpeg_bytes(), "image/jpeg")},
    )
    assert up.status_code == 200
    ev_key = up.json()["evidence_ref"]

    # 1. Missing API key -> inconclusive -> pending parent review, 0 points, cannot unlock
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()
    sub1 = client.post(
        f"/api/v1/tasks/{task_id}/submit",
        headers=c_headers,
        json={"client_uuid": "photo-no-key-1", "evidence_type": "photo", "evidence_ref": ev_key},
    )
    assert sub1.status_code == 200
    assert sub1.json()["parent_decision"] == "pending"
    assert sub1.json()["task_status"] == "submitted"
    assert sub1.json()["points_awarded"] == 0
    assert sub1.json()["new_balance"] == 0

    unlock_blocked = client.post(
        f"/api/v1/children/{child_id}/unlock-requests",
        headers=c_headers,
        json={"minutes": 10, "app_group": "video"},
    )
    assert unlock_blocked.status_code == 400

    # 2. Provider timeout -> inconclusive -> pending
    monkeypatch.setenv("LLM_API_KEY", "sk-or-test-key")
    get_settings.cache_clear()
    with patch("app.services.ai_verifier.httpx.post", side_effect=httpx.TimeoutException("timeout")):
        sub2 = client.post(
            f"/api/v1/tasks/{task_id}/submit",
            headers=c_headers,
            json={"client_uuid": "photo-timeout-2", "evidence_type": "photo", "evidence_ref": ev_key},
        )
    assert sub2.status_code == 200
    assert sub2.json()["parent_decision"] == "pending"
    assert sub2.json()["points_awarded"] == 0

    # 3. Provider HTTP 500 error -> inconclusive -> pending
    class _ErrorResp:
        status_code = 500

        def json(self):
            return {"error": "upstream failure"}

    with patch("app.services.ai_verifier.httpx.post", return_value=_ErrorResp()):
        sub_err = client.post(
            f"/api/v1/tasks/{task_id}/submit",
            headers=c_headers,
            json={"client_uuid": "photo-http-500", "evidence_type": "photo", "evidence_ref": ev_key},
        )
    assert sub_err.status_code == 200
    assert sub_err.json()["parent_decision"] == "pending"
    assert sub_err.json()["points_awarded"] == 0

    # 4. Malformed AI response -> inconclusive -> pending
    class _MalformedResp:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "NOT_JSON"}}]}

    with patch("app.services.ai_verifier.httpx.post", return_value=_MalformedResp()):
        sub3 = client.post(
            f"/api/v1/tasks/{task_id}/submit",
            headers=c_headers,
            json={"client_uuid": "photo-malformed-3", "evidence_type": "photo", "evidence_ref": ev_key},
        )
    assert sub3.status_code == 200
    assert sub3.json()["parent_decision"] == "pending"
    assert sub3.json()["points_awarded"] == 0

    # 5. Unexpected exception inside verifier -> inconclusive -> pending
    with patch("app.services.ai_verifier._call_openrouter_json", side_effect=RuntimeError("boom")):
        sub_exc = client.post(
            f"/api/v1/tasks/{task_id}/submit",
            headers=c_headers,
            json={"client_uuid": "photo-exc-4", "evidence_type": "photo", "evidence_ref": ev_key},
        )
    assert sub_exc.status_code == 200
    assert sub_exc.json()["parent_decision"] == "pending"
    assert sub_exc.json()["points_awarded"] == 0

    # 6. Genuine negative AI verdict -> rejected (distinct from inconclusive)
    class _RejectResp:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": '{"passed": false, "score": 0.1, "feedback": "Image is blank"}'}}]}

    with patch("app.services.ai_verifier.httpx.post", return_value=_RejectResp()):
        sub4 = client.post(
            f"/api/v1/tasks/{task_id}/submit",
            headers=c_headers,
            json={"client_uuid": "photo-reject-5", "evidence_type": "photo", "evidence_ref": ev_key},
        )
    assert sub4.status_code == 200
    assert sub4.json()["parent_decision"] == "rejected"
    assert sub4.json()["points_awarded"] == 0

    # 7. Corrupt/non-image bytes -> rejected (NOT approved)
    bad_up = client.post(
        f"/api/v1/tasks/{task_id}/evidence",
        headers=c_headers,
        files={"file": ("not_image.txt", b"plain text not an image", "text/plain")},
    )
    assert bad_up.status_code == 200
    bad_key = bad_up.json()["evidence_ref"]
    sub5 = client.post(
        f"/api/v1/tasks/{task_id}/submit",
        headers=c_headers,
        json={"client_uuid": "photo-corrupt-6", "evidence_type": "photo", "evidence_ref": bad_key},
    )
    assert sub5.status_code == 200
    assert sub5.json()["parent_decision"] == "rejected"
    assert sub5.json()["points_awarded"] == 0

    # 7b. Photo-required task submitted with evidence_type="text" cannot bypass photo verification
    bypass_sub = client.post(
        f"/api/v1/tasks/{task_id}/submit",
        headers=c_headers,
        json={"client_uuid": "photo-text-bypass-7", "evidence_type": "text", "answer_text": "I cleaned my desk thoroughly!"},
    )
    assert bypass_sub.status_code == 200
    assert bypass_sub.json()["parent_decision"] == "rejected"
    assert bypass_sub.json()["points_awarded"] == 0

    # 8. Genuine positive AI verdict -> approved & points awarded
    class _ApproveResp:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": '{"passed": true, "score": 0.95, "feedback": "Nice clean desk!"}'}}]}

    with patch("app.services.ai_verifier.httpx.post", return_value=_ApproveResp()):
        sub6 = client.post(
            f"/api/v1/tasks/{task_id}/submit",
            headers=c_headers,
            json={"client_uuid": "photo-approve-7", "evidence_type": "photo", "evidence_ref": ev_key},
        )
    assert sub6.status_code == 200
    assert sub6.json()["parent_decision"] == "approved"
    assert sub6.json()["task_status"] == "verified"
    assert sub6.json()["points_awarded"] == 20
