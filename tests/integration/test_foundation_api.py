"""Integration tests for Stage 1 foundation: health, auth, RBAC, org isolation, repos, analytics."""

from fastapi.testclient import TestClient


def _register(client: TestClient, email: str, full_name: str, org_name: str) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": full_name,
            "password": "StrongPassword123!",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


def test_health_endpoint_returns_uniform_envelope(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["error"] is None
    assert body["meta"]["request_id"]
    assert body["data"]["status"] == "ok"
    assert body["data"]["database"] == "connected"


def test_auth_lifecycle_register_login_refresh_me_logout(client: TestClient) -> None:
    reg = _register(client, "alice@sentinel.dev", "Alice Vance", "Acme Security")
    assert reg["user"]["email"] == "alice@sentinel.dev"
    assert len(reg["organizations"]) == 1
    org_id = reg["organizations"][0]["id"]
    assert reg["organizations"][0]["role"] == "owner"

    # Duplicate email rejected with 409
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@sentinel.dev",
            "full_name": "Alice Dup",
            "password": "StrongPassword123!",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "conflict"

    # Bad password rejected
    bad_login = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@sentinel.dev", "password": "WrongPassword999"},
    )
    assert bad_login.status_code == 401

    # Valid login
    login = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@sentinel.dev", "password": "StrongPassword123!"},
    )
    assert login.status_code == 200
    tokens = login.json()["data"]

    # Refresh token rotation
    refreshed = client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 200
    new_access = refreshed.json()["data"]["access_token"]

    # /me endpoint
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"})
    assert me.status_code == 200
    assert me.json()["data"]["user"]["email"] == "alice@sentinel.dev"

    # Logout writes audit log
    logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {new_access}", "X-Organization-ID": org_id},
    )
    assert logout.status_code == 200
    assert logout.json()["data"]["logged_out"] is True


def test_organization_isolation_rbac_repositories_and_analytics(client: TestClient) -> None:
    alice = _register(client, "owner@org-a.dev", "Alice Owner", "Org Alpha")
    bob = _register(client, "bob@org-b.dev", "Bob External", "Org Beta")

    org_a_id = alice["organizations"][0]["id"]
    alice_headers = {
        "Authorization": f"Bearer {alice['access_token']}",
        "X-Organization-ID": org_a_id,
    }
    bob_cross_org_headers = {
        "Authorization": f"Bearer {bob['access_token']}",
        "X-Organization-ID": org_a_id,
    }

    # Bob cannot access Org Alpha
    cross_resp = client.get("/api/v1/repositories", headers=bob_cross_org_headers)
    assert cross_resp.status_code == 403
    assert cross_resp.json()["error"]["code"] == "forbidden"

    # Alice invites Bob to Org Alpha as viewer
    invite_resp = client.post(
        "/api/v1/organizations/current/members",
        headers=alice_headers,
        json={"email": "bob@org-b.dev", "role": "viewer"},
    )
    assert invite_resp.status_code == 201
    assert invite_resp.json()["data"]["role"] == "viewer"

    # Bob as viewer cannot connect a repository (requires Admin+)
    viewer_connect = client.post(
        "/api/v1/repositories/connect",
        headers=bob_cross_org_headers,
        json={"provider": "upload", "full_name": "secret-repo"},
    )
    assert viewer_connect.status_code == 403

    # Alice (owner) connects a repository
    connect_resp = client.post(
        "/api/v1/repositories/connect",
        headers=alice_headers,
        json={"provider": "upload", "full_name": "billing-service", "primary_language": "python"},
    )
    assert connect_resp.status_code == 201
    repo_data = connect_resp.json()["data"]
    assert repo_data["full_name"] == "billing-service"

    # Duplicate repo in same org rejected
    dup_repo = client.post(
        "/api/v1/repositories/connect",
        headers=alice_headers,
        json={"provider": "upload", "full_name": "billing-service"},
    )
    assert dup_repo.status_code == 409

    # List repositories
    list_resp = client.get("/api/v1/repositories", headers=alice_headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["meta"]["pagination"]["total"] == 1
    assert list_resp.json()["data"][0]["full_name"] == "billing-service"

    # Reviews & Analytics reflect live DB state
    reviews_resp = client.get("/api/v1/reviews", headers=alice_headers)
    assert reviews_resp.status_code == 200
    assert reviews_resp.json()["data"] == []

    overview_resp = client.get("/api/v1/analytics/overview", headers=alice_headers)
    assert overview_resp.status_code == 200
    overview = overview_resp.json()["data"]
    assert overview["total_repositories"] == 1
    assert overview["total_reviews"] == 0
    assert overview["total_findings"] == 0

    # Audit logs capture register, member invite, and repo connect
    audit_resp = client.get("/api/v1/organizations/current/audit-logs", headers=alice_headers)
    assert audit_resp.status_code == 200
    actions = {entry["action"] for entry in audit_resp.json()["data"]}
    assert {"user.registered", "organization.member_added", "repository.connected"}.issubset(actions)


def test_missing_review_returns_uniform_404(client: TestClient) -> None:
    alice = _register(client, "notfound@sentinel.dev", "Alice", "NotFound Org")
    headers = {
        "Authorization": f"Bearer {alice['access_token']}",
        "X-Organization-ID": alice["organizations"][0]["id"],
    }
    resp = client.get(
        "/api/v1/reviews/00000000-0000-0000-0000-000000000000",
        headers=headers,
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"
