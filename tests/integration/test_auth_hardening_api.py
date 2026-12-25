"""Integration tests for optional auth security hardening: logout gracefulness, refresh audit, review rate limit."""

import io
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from backend.authentication.revocation import token_revocation_store
from backend.authentication.security import create_token
from backend.core.config import get_settings


def _register(client: TestClient, email: str, org_name: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Auth Hardening Tester",
            "password": "StrongPassword123!",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def test_logout_handles_expired_invalid_and_mismatched_refresh_tokens_gracefully(
    client: TestClient,
) -> None:
    token_revocation_store.clear_local()
    alice = _register(client, "logout-alice@sentinel.dev", "Logout Alice Org")
    bob = _register(client, "logout-bob@sentinel.dev", "Logout Bob Org")
    org_id = alice["organizations"][0]["id"]
    access = alice["access_token"]
    expired_refresh = create_token(
        subject=uuid.UUID(alice["user"]["id"]),
        token_type="refresh",
        expires_delta=timedelta(seconds=-10),
    )

    # 1. Expired refresh token must NOT fail logout; access token must still be revoked
    resp_expired = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {access}", "X-Organization-ID": org_id},
        json={"refresh_token": expired_refresh},
    )
    assert resp_expired.status_code == 200, resp_expired.text
    assert resp_expired.json()["data"] == {"logged_out": True, "refresh_token_revoked": False}

    # Access token is now revoked
    me_after = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me_after.status_code == 401

    # 2. Invalid/malformed refresh token must NOT fail logout
    alice_login = client.post(
        "/api/v1/auth/login",
        json={"email": "logout-alice@sentinel.dev", "password": "StrongPassword123!"},
    ).json()["data"]
    resp_invalid = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {alice_login['access_token']}", "X-Organization-ID": org_id},
        json={"refresh_token": "not-a-valid-jwt-token"},
    )
    assert resp_invalid.status_code == 200, resp_invalid.text
    assert resp_invalid.json()["data"] == {"logged_out": True, "refresh_token_revoked": False}

    # 3. Cross-user refresh token must NOT be revoked by Alice's logout
    alice_login2 = client.post(
        "/api/v1/auth/login",
        json={"email": "logout-alice@sentinel.dev", "password": "StrongPassword123!"},
    ).json()["data"]
    resp_cross = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {alice_login2['access_token']}", "X-Organization-ID": org_id},
        json={"refresh_token": bob["refresh_token"]},
    )
    assert resp_cross.status_code == 200, resp_cross.text
    assert resp_cross.json()["data"] == {"logged_out": True, "refresh_token_revoked": False}

    # Bob's refresh token must still work
    bob_ref = client.post("/api/v1/auth/refresh", json={"refresh_token": bob["refresh_token"]})
    assert bob_ref.status_code == 200

    # 4. Audit logs record logout events with status metadata and no raw tokens
    alice_login3 = client.post(
        "/api/v1/auth/login",
        json={"email": "logout-alice@sentinel.dev", "password": "StrongPassword123!"},
    ).json()["data"]
    audit = client.get(
        "/api/v1/organizations/current/audit-logs",
        headers={"Authorization": f"Bearer {alice_login3['access_token']}", "X-Organization-ID": org_id},
    )
    assert audit.status_code == 200
    logout_entries = [e for e in audit.json()["data"] if e["action"] == "user.logout"]
    assert len(logout_entries) >= 3
    statuses = {e["details"].get("refresh_token_status") for e in logout_entries if e.get("details")}
    assert {"invalid_or_expired", "subject_mismatch"}.issubset(statuses)


def test_refresh_endpoint_writes_audit_log(client: TestClient) -> None:
    token_revocation_store.clear_local()
    reg = _register(client, "refresh-audit@sentinel.dev", "Refresh Audit Org")
    org_id = reg["organizations"][0]["id"]

    ref = client.post("/api/v1/auth/refresh", json={"refresh_token": reg["refresh_token"]})
    assert ref.status_code == 200, ref.text
    new_access = ref.json()["data"]["access_token"]

    audit = client.get(
        "/api/v1/organizations/current/audit-logs",
        headers={"Authorization": f"Bearer {new_access}", "X-Organization-ID": org_id},
    )
    assert audit.status_code == 200
    actions = {entry["action"] for entry in audit.json()["data"]}
    assert "user.token_refreshed" in actions

    # Ensure raw refresh token is never written to audit details
    raw_audit_text = audit.text
    assert reg["refresh_token"] not in raw_audit_text


def test_reviews_submit_rate_limit_enforced(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RATE_LIMIT_REVIEWS_REQUESTS", "2")
    monkeypatch.setenv("RATE_LIMIT_REVIEWS_WINDOW_SECONDS", "60")
    get_settings.cache_clear()
    try:
        reg = _register(client, "rev-rl@sentinel.dev", "Review RL Org")
        headers = {
            "Authorization": f"Bearer {reg['access_token']}",
            "X-Organization-ID": reg["organizations"][0]["id"],
        }

        for i in range(2):
            resp = client.post(
                "/api/v1/reviews",
                headers=headers,
                data={"project_name": f"rl-test-{i}"},
                files=[("files", (f"app_{i}.py", io.BytesIO(b"x = 1\n"), "text/x-python"))],
            )
            assert resp.status_code == 202, resp.text

        limited = client.post(
            "/api/v1/reviews",
            headers=headers,
            data={"project_name": "rl-test-blocked"},
            files=[("files", ("app_blocked.py", io.BytesIO(b"x = 2\n"), "text/x-python"))],
        )
        assert limited.status_code == 429, limited.text
        assert limited.json()["error"]["code"] == "rate_limit_exceeded"
        assert "Retry-After" in limited.headers
    finally:
        get_settings.cache_clear()
