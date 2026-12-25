"""Unit tests for the Agensi.io skill CLI client security and error handling."""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

import pytest

_CLIENT_PATH = (
    Path(__file__).resolve().parents[2]
    / "agensi-sentinel-ai-skill"
    / "scripts"
    / "sentinel_client.py"
)
_SPEC = importlib.util.spec_from_file_location("sentinel_client", _CLIENT_PATH)
assert _SPEC and _SPEC.loader
sentinel_client = importlib.util.module_from_spec(_SPEC)
sys.modules["sentinel_client"] = sentinel_client
_SPEC.loader.exec_module(sentinel_client)


def test_normalize_base_url_security_checks() -> None:
    assert (
        sentinel_client._normalize_base_url("https://sentinel-ai-api-fkwf.onrender.com/")
        == "https://sentinel-ai-api-fkwf.onrender.com"
    )
    assert sentinel_client._normalize_base_url("http://localhost:8000/") == "http://localhost:8000"
    assert sentinel_client._normalize_base_url("http://127.0.0.1:8000") == "http://127.0.0.1:8000"

    with pytest.raises(sentinel_client.SentinelClientError, match="HTTPS"):
        sentinel_client._normalize_base_url("http://api.example.com")

    with pytest.raises(sentinel_client.SentinelClientError, match="embedded username/password"):
        sentinel_client._normalize_base_url("https://user:secret@api.example.com")


def test_token_validation_rejects_header_injection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SENTINEL_ACCESS_TOKEN", "valid.token\r\nX-Injected: true")
    with pytest.raises(sentinel_client.SentinelClientError, match="control characters"):
        sentinel_client.SentinelClient(base_url="https://api.example.com")

    monkeypatch.setenv("SENTINEL_ACCESS_TOKEN", "token with space")
    with pytest.raises(sentinel_client.SentinelClientError, match="whitespace"):
        sentinel_client.SentinelClient(base_url="https://api.example.com")


def test_redirect_handler_blocks_cross_origin_and_downgrade() -> None:
    handler = sentinel_client._NoCrossOriginRedirectHandler()
    req = urllib.request.Request(
        "https://sentinel-ai-api-fkwf.onrender.com/api/v1/auth/me",
        headers={"Authorization": "Bearer fake-token"},
    )
    with pytest.raises(sentinel_client.SentinelClientError, match="Refusing redirect"):
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example.com/steal")

    with pytest.raises(sentinel_client.SentinelClientError, match="Refusing redirect"):
        handler.redirect_request(
            req, None, 302, "Found", {}, "http://sentinel-ai-api-fkwf.onrender.com/api/v1/auth/me"
        )


def test_prepare_upload_zip_blocks_traversal_and_secrets(tmp_path: Path) -> None:
    secret_zip = tmp_path / "has_env.zip"
    with zipfile.ZipFile(secret_zip, "w") as zf:
        zf.writestr("app.py", "x = 1\n")
        zf.writestr("config/.env", "SECRET=nope\n")
    with pytest.raises(sentinel_client.SentinelClientError, match="sensitive file"):
        sentinel_client._prepare_upload_payload(secret_zip, max_upload_mb=10)

    traversal_zip = tmp_path / "traversal.zip"
    with zipfile.ZipFile(traversal_zip, "w") as zf:
        zf.writestr("app.py", "x = 1\n")
        zf.writestr("../escape.py", "x = 2\n")
    with pytest.raises(sentinel_client.SentinelClientError, match="unsafe path entry"):
        sentinel_client._prepare_upload_payload(traversal_zip, max_upload_mb=10)

    safe_zip = tmp_path / "safe.zip"
    with zipfile.ZipFile(safe_zip, "w") as zf:
        zf.writestr("pkg/app.py", "print('ok')\n")
    name, data, ct = sentinel_client._prepare_upload_payload(safe_zip, max_upload_mb=10)
    assert name == "safe.zip"
    assert ct == "application/zip"
    assert len(data) > 0


def test_401_hint_and_429_request_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SENTINEL_ACCESS_TOKEN", "expired-dummy-token")
    monkeypatch.delenv("SENTINEL_REFRESH_TOKEN", raising=False)
    client = sentinel_client.SentinelClient(base_url="https://api.example.com")

    def _raise_401(req, timeout=60.0):
        body = json.dumps(
            {
                "data": None,
                "meta": {"request_id": "req-401"},
                "error": {"code": "authentication_failed", "message": "Token has expired."},
            }
        ).encode("utf-8")
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(body))

    monkeypatch.setattr(client._opener, "open", _raise_401)
    with pytest.raises(sentinel_client.SentinelClientError) as exc_info:
        client.whoami()
    assert exc_info.value.status_code == 401
    assert "SENTINEL_ACCESS_TOKEN" in str(exc_info.value)
    assert "expired-dummy-token" not in str(exc_info.value)

    def _raise_429(req, timeout=60.0):
        body = json.dumps(
            {
                "data": None,
                "meta": {"request_id": "req-429"},
                "error": {"code": "rate_limit_exceeded", "message": "Too many requests."},
            }
        ).encode("utf-8")
        raise urllib.error.HTTPError(
            req.full_url, 429, "Too Many Requests", {"Retry-After": "12"}, io.BytesIO(body)
        )

    monkeypatch.setattr(client._opener, "open", _raise_429)
    with pytest.raises(sentinel_client.SentinelClientError) as rl_exc:
        client.whoami()
    assert rl_exc.value.status_code == 429
    assert rl_exc.value.request_id == "req-429"
    assert "12s" in str(rl_exc.value)


def test_refresh_rotation_retries_once_without_exposing_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SENTINEL_ACCESS_TOKEN", "old-access")
    monkeypatch.setenv("SENTINEL_REFRESH_TOKEN", "old-refresh")
    client = sentinel_client.SentinelClient(base_url="https://api.example.com")
    calls: list[tuple[str, str | None]] = []

    class _FakeResp:
        def __init__(self, status: int, payload: dict):
            self.status = status
            self._raw = json.dumps(payload).encode("utf-8")
            self.headers = {}

        def read(self, n: int = -1) -> bytes:
            return self._raw

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_open(req, timeout=60.0):
        calls.append((req.full_url, req.get_header("Authorization")))
        if req.full_url.endswith("/auth/me") and req.get_header("Authorization") == "Bearer old-access":
            body = json.dumps(
                {
                    "data": None,
                    "meta": {"request_id": "req-exp"},
                    "error": {"code": "authentication_failed", "message": "Token has expired."},
                }
            ).encode("utf-8")
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(body))
        if req.full_url.endswith("/auth/refresh"):
            return _FakeResp(
                200,
                {
                    "data": {"access_token": "new-access", "refresh_token": "new-refresh"},
                    "meta": {"request_id": str(uuid.uuid4())},
                    "error": None,
                },
            )
        if req.full_url.endswith("/auth/me") and req.get_header("Authorization") == "Bearer new-access":
            return _FakeResp(
                200,
                {
                    "data": {"user": {"email": "dev@example.com"}, "organizations": []},
                    "meta": {"request_id": str(uuid.uuid4())},
                    "error": None,
                },
            )
        raise AssertionError(f"Unexpected request: {req.full_url}")

    monkeypatch.setattr(client._opener, "open", _fake_open)
    me = client.whoami()
    assert me["user"]["email"] == "dev@example.com"
    assert client._access_token == "new-access"
    assert client._refresh_token == "new-refresh"
    assert len(calls) == 3
