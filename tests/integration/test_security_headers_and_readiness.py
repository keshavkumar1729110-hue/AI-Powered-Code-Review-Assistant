"""Integration tests for baseline HTTP security headers and /health/ready readiness probe."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.api import health as health_module
from backend.core.config import get_settings
from backend.db.session import get_db
from backend.main import create_app

REQUIRED_BASE_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "strict-origin-when-cross-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
}
API_CSP_VALUE = "default-src 'none'; frame-ancestors 'none'"


def _assert_base_security_headers(headers) -> None:
    for name, expected in REQUIRED_BASE_HEADERS.items():
        assert headers.get(name) == expected, f"Header {name!r}: expected {expected!r}, got {headers.get(name)!r}"


def test_security_headers_on_200_401_404_and_options_preflight(client: TestClient) -> None:
    # 200 OK
    health_resp = client.get("/api/v1/health")
    assert health_resp.status_code == 200
    _assert_base_security_headers(health_resp.headers)
    assert health_resp.headers.get("content-security-policy") == API_CSP_VALUE
    assert "strict-transport-security" not in health_resp.headers

    # Legacy /health payload keys preserved
    body = health_resp.json()
    assert body["error"] is None
    assert set(body["data"].keys()) == {
        "status",
        "service",
        "environment",
        "database",
        "redis",
        "sandbox",
    }

    # 401 unauthenticated error
    unauth_resp = client.get("/api/v1/repositories")
    assert unauth_resp.status_code == 401
    _assert_base_security_headers(unauth_resp.headers)
    assert unauth_resp.headers.get("content-security-policy") == API_CSP_VALUE

    # 404 missing resource error
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "headers-404@sentinel.dev",
            "full_name": "Header Tester",
            "password": "StrongPassword123!",
            "organization_name": "Headers Org",
        },
    )
    assert reg.status_code == 201
    data = reg.json()["data"]
    auth_headers = {
        "Authorization": f"Bearer {data['access_token']}",
        "X-Organization-ID": data["organizations"][0]["id"],
    }
    not_found_resp = client.get(
        "/api/v1/reviews/00000000-0000-0000-0000-000000000000",
        headers=auth_headers,
    )
    assert not_found_resp.status_code == 404
    _assert_base_security_headers(not_found_resp.headers)
    assert not_found_resp.headers.get("content-security-policy") == API_CSP_VALUE

    # OPTIONS CORS preflight preserves Access-Control-* AND adds security headers
    preflight = client.options(
        "/api/v1/repositories",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization, X-Organization-ID",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "http://localhost:3000"
    _assert_base_security_headers(preflight.headers)
    assert preflight.headers.get("content-security-policy") == API_CSP_VALUE


def test_hsts_environment_gating(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    try:
        for env in ("development", "test"):
            monkeypatch.setenv("ENVIRONMENT", env)
            monkeypatch.setenv("JWT_SECRET_KEY", "test-secret-key-at-least-32-characters-long-12345")
            get_settings.cache_clear()
            resp = client.get("/api/v1/health")
            assert resp.status_code == 200
            assert "strict-transport-security" not in resp.headers

        for env in ("staging", "production"):
            monkeypatch.setenv("ENVIRONMENT", env)
            monkeypatch.setenv("DEBUG", "false")
            monkeypatch.setenv(
                "JWT_SECRET_KEY",
                "synthetic-valid-prod-secret-key-at-least-64-chars-long-9876543210",
            )
            get_settings.cache_clear()
            resp = client.get("/api/v1/health")
            assert resp.status_code == 200
            assert (
                resp.headers.get("strict-transport-security")
                == "max-age=31536000; includeSubDomains"
            )
    finally:
        get_settings.cache_clear()


def test_docs_and_openapi_excluded_from_strict_csp_and_remain_accessible(
    client: TestClient,
) -> None:
    for path in ("/docs", "/redoc", "/openapi.json"):
        resp = client.get(path)
        assert resp.status_code == 200, f"{path} failed with {resp.status_code}"
        _assert_base_security_headers(resp.headers)
        assert "content-security-policy" not in resp.headers


@pytest.mark.parametrize("endpoint", ["/health/ready", "/api/v1/health/ready"])
def test_readiness_returns_200_when_dependencies_ready_even_without_sandbox(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
) -> None:
    monkeypatch.setattr(health_module, "_check_redis", lambda _url: "connected")
    monkeypatch.setattr(
        health_module,
        "check_sandbox_health",
        lambda: {"available": False, "container_isolated": False, "isolation_mode": "fail-closed"},
    )
    resp = client.get(endpoint)
    assert resp.status_code == 200, resp.text
    _assert_base_security_headers(resp.headers)
    assert resp.headers.get("content-security-policy") == API_CSP_VALUE

    body = resp.json()
    assert body["error"] is None
    assert body["data"]["status"] == "ready"
    assert body["data"]["database"] == "connected"
    assert body["data"]["migrations"] == "at_head"
    assert body["data"]["redis"] == "connected"
    assert body["data"]["sandbox"]["available"] is False


@pytest.mark.parametrize("endpoint", ["/health/ready", "/api/v1/health/ready"])
def test_readiness_returns_503_when_redis_unavailable(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
) -> None:
    monkeypatch.setattr(health_module, "_check_redis", lambda _url: "unavailable")
    resp = client.get(endpoint)
    assert resp.status_code == 503
    _assert_base_security_headers(resp.headers)
    body = resp.json()
    assert body["error"]["code"] == "service_unavailable"
    assert body["error"]["details"]["status"] == "not_ready"
    assert body["error"]["details"]["database"] == "connected"
    assert body["error"]["details"]["migrations"] == "at_head"
    assert body["error"]["details"]["redis"] == "unavailable"


def test_readiness_returns_503_when_migrations_out_of_date(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(health_module, "_check_redis", lambda _url: "connected")
    db_session.execute(
        text("UPDATE alembic_version SET version_num = :rev"),
        {"rev": "0001_initial_schema"},
    )
    db_session.commit()

    resp = client.get("/api/v1/health/ready")
    assert resp.status_code == 503
    body = resp.json()
    assert body["error"]["code"] == "service_unavailable"
    assert body["error"]["details"]["database"] == "connected"
    assert body["error"]["details"]["migrations"] == "out_of_date"
    assert body["error"]["details"]["redis"] == "connected"
    # Coarse status only: revision IDs not leaked in unauthenticated response.
    assert "0001_initial_schema" not in resp.text
    assert "0002_harden_rls_policies" not in resp.text


def test_readiness_returns_503_when_database_fails_without_leaking_secrets(
    migrated_db_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_db_uri = "postgresql+psycopg://sentinel_app:UltraSecretPw99@pg.internal:5432/sentinel"
    monkeypatch.setattr(health_module, "_check_redis", lambda _url: "connected")

    class _BrokenDb:
        def execute(self, *_args, **_kwargs):
            raise OperationalError("SELECT 1", {}, Exception(fake_db_uri))

    app = create_app()
    app.dependency_overrides[get_db] = lambda: _BrokenDb()
    try:
        with TestClient(app) as tc:
            resp = tc.get("/api/v1/health/ready")
            assert resp.status_code == 503
            _assert_base_security_headers(resp.headers)
            body = resp.json()
            assert body["error"]["code"] == "service_unavailable"
            assert body["error"]["details"]["database"] == "unavailable"
            assert body["error"]["details"]["migrations"] == "unavailable"
            assert "UltraSecretPw99" not in resp.text
            assert fake_db_uri not in resp.text
    finally:
        app.dependency_overrides.clear()
        get_settings.cache_clear()
