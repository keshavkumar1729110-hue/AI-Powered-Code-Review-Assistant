#!/usr/bin/env python3
"""Stdlib-only CLI helper for calling the Sentinel AI FastAPI backend safely.

Authentication follows the Bring Your Own Sentinel AI Account / JWT model.
Environment variables (never pass secrets on the CLI):
  SENTINEL_BASE_URL         Optional. Default: https://sentinel-ai-api-fkwf.onrender.com
  SENTINEL_ACCESS_TOKEN     Preferred short-lived Bearer JWT access token (30m TTL).
  SENTINEL_REFRESH_TOKEN    Optional single-use refresh token (7d TTL) for in-memory 401 renewal.
  SENTINEL_EMAIL            Optional email for POST /api/v1/auth/login.
  SENTINEL_PASSWORD         Optional password for POST /api/v1/auth/login.
  SENTINEL_ORGANIZATION_ID  Optional organization UUID (X-Organization-ID header).

Security notes:
  - Remote SENTINEL_BASE_URL values must use HTTPS and must not embed credentials.
  - Cross-origin redirects and HTTPS-to-HTTP downgrades are blocked to protect Bearer JWTs.
  - Rotated refresh tokens are kept in memory for the current CLI run only (never written to disk).
"""

from __future__ import annotations

import argparse
import io
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

DEFAULT_BASE_URL = "https://sentinel-ai-api-fkwf.onrender.com"
API_PREFIX = "/api/v1"
MAX_UPLOAD_MB_DEFAULT = 10
MAX_ZIP_FILES = 2000
MAX_RESPONSE_BYTES = 50 * 1024 * 1024
ALLOWED_EXTENSIONS = {".py", ".txt", ".toml", ".cfg", ".ini", ".yaml", ".yml", ".json", ".md"}
EXCLUDED_DIRS = {"__pycache__", ".git", ".venv", "venv", "node_modules", ".pytest_cache", ".ruff_cache", ".mypy_cache"}
EXCLUDED_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".sqlite", ".db"}
TERMINAL_REVIEW_STATUSES = {"completed", "failed"}
VALID_SEVERITIES = {"critical", "high", "medium", "low", "info"}
VALID_VERIFICATION_STATUSES = {"detected", "evidence_supported", "reproduced", "fix_verified"}


class SentinelClientError(RuntimeError):
    """Structured error raised on validation, transport, or backend API failures."""

    def __init__(self, message: str, *, status_code: int | None = None, code: str | None = None, request_id: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.request_id = request_id


class _NoCrossOriginRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Prevent leaking Authorization headers via cross-origin or downgraded redirects."""

    def redirect_request(self, req: urllib.request.Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> urllib.request.Request | None:
        orig = urllib.parse.urlparse(req.full_url)
        target = urllib.parse.urlparse(urllib.parse.urljoin(req.full_url, newurl))
        if (orig.scheme.lower(), orig.netloc.lower()) != (target.scheme.lower(), target.netloc.lower()):
            raise SentinelClientError(
                f"Refusing redirect from {orig.scheme}://{orig.netloc} to {target.scheme}://{target.netloc} to protect credentials."
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _normalize_base_url(raw: str | None) -> str:
    url = (raw or DEFAULT_BASE_URL).strip().rstrip("/")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise SentinelClientError("SENTINEL_BASE_URL must be a valid http(s) URL.")
    if parsed.username or parsed.password:
        raise SentinelClientError("SENTINEL_BASE_URL must not contain embedded username/password credentials.")
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" and host not in {"localhost", "127.0.0.1", "::1"}:
        raise SentinelClientError("Refusing insecure HTTP for non-localhost SENTINEL_BASE_URL; use HTTPS.")
    return url


def _validate_token_value(raw: str | None, source: str) -> str | None:
    if raw is None:
        return None
    token = raw.strip()
    if not token:
        return None
    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in token):
        raise SentinelClientError(f"{source} contains invalid whitespace or control characters.")
    return token


def _read_bounded(stream: Any, max_bytes: int = MAX_RESPONSE_BYTES) -> bytes:
    data = stream.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise SentinelClientError(f"Backend response exceeded maximum allowed size ({max_bytes} bytes).")
    return data


def _validate_uuid(value: str, field_name: str) -> str:
    try:
        return str(uuid.UUID(value.strip()))
    except (ValueError, AttributeError) as exc:
        raise SentinelClientError(f"Invalid UUID for {field_name}: {value!r}") from exc


def _is_sensitive_filename(name: str) -> bool:
    lower = name.lower()
    if lower == ".env" or lower.startswith(".env."):
        return True
    return Path(lower).suffix in EXCLUDED_SUFFIXES


def _build_multipart_body(fields: list[tuple[str, str]], files: list[tuple[str, str, bytes, str]]) -> tuple[bytes, str]:
    boundary = f"----SentinelBoundary{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for key, val in fields:
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode())
        chunks.append(f"{val}\r\n".encode())
    for field_name, filename, content, content_type in files:
        safe_name = filename.replace('"', "_").replace("\r", "").replace("\n", "")
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{safe_name}"\r\n'.encode()
        )
        chunks.append(f"Content-Type: {content_type}\r\n\r\n".encode())
        chunks.append(content)
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _prepare_upload_payload(target: Path, max_upload_mb: int) -> tuple[str, bytes, str]:
    if not target.exists():
        raise SentinelClientError(f"Target path does not exist: {target}")

    max_bytes = max_upload_mb * 1024 * 1024
    if target.is_file():
        suffix = target.suffix.lower()
        if _is_sensitive_filename(target.name):
            raise SentinelClientError(f"Refusing to upload potentially sensitive file: {target.name}")
        if suffix == ".zip":
            data = target.read_bytes()
            if len(data) > max_bytes:
                raise SentinelClientError(f"ZIP exceeds {max_upload_mb} MB limit ({len(data)} bytes).")
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    py_members: list[str] = []
                    for info in zf.infolist():
                        if info.is_dir():
                            continue
                        norm = info.filename.replace("\\", "/")
                        parts = PurePosixPath(norm).parts
                        if norm.startswith("/") or ":" in norm or ".." in parts:
                            raise SentinelClientError(
                                f"ZIP archive contains unsafe path entry: {info.filename!r}"
                            )
                        if _is_sensitive_filename(PurePosixPath(norm).name):
                            raise SentinelClientError(
                                f"Refusing to upload ZIP containing potentially sensitive file: {PurePosixPath(norm).name}"
                            )
                        if norm.lower().endswith(".py"):
                            py_members.append(norm)
                    if not py_members:
                        raise SentinelClientError("ZIP archive contains no Python (.py) source files.")
            except zipfile.BadZipFile as exc:
                raise SentinelClientError(f"Invalid ZIP archive: {target}") from exc
            return target.name, data, "application/zip"
        if suffix != ".py":
            raise SentinelClientError("Single-file uploads must be a .py file or a .zip archive containing .py files.")
        data = target.read_bytes()
        if len(data) > max_bytes:
            raise SentinelClientError(f"File exceeds {max_upload_mb} MB limit ({len(data)} bytes).")
        return target.name, data, "text/x-python"

    # Directory -> zip safely in memory
    buf = io.BytesIO()
    file_count = 0
    py_count = 0
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for root_dir, dirs, filenames in os.walk(target):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS)
            for fname in sorted(filenames):
                if _is_sensitive_filename(fname):
                    continue
                fpath = Path(root_dir) / fname
                if fpath.is_symlink():
                    continue
                ext = fpath.suffix.lower()
                if ext not in ALLOWED_EXTENSIONS:
                    continue
                rel = fpath.relative_to(target).as_posix()
                file_count += 1
                if file_count > MAX_ZIP_FILES:
                    raise SentinelClientError(f"Directory exceeds maximum {MAX_ZIP_FILES} files allowed by backend.")
                if ext == ".py":
                    py_count += 1
                zf.write(fpath, arcname=rel)

    if py_count == 0:
        raise SentinelClientError(f"No Python (.py) files found in directory: {target}")

    data = buf.getvalue()
    if len(data) > max_bytes:
        raise SentinelClientError(
            f"Zipped directory exceeds {max_upload_mb} MB upload limit ({len(data)} bytes)."
        )
    archive_name = f"{target.name or 'project'}.zip"
    return archive_name, data, "application/zip"


class SentinelClient:
    """Minimal, validated HTTP client for the Sentinel AI API."""

    def __init__(self, *, base_url: str | None = None, timeout: float = 60.0) -> None:
        self.base_url = _normalize_base_url(base_url or os.environ.get("SENTINEL_BASE_URL"))
        self.timeout = timeout
        self._opener = urllib.request.build_opener(_NoCrossOriginRedirectHandler())
        self._access_token: str | None = _validate_token_value(
            os.environ.get("SENTINEL_ACCESS_TOKEN"), "SENTINEL_ACCESS_TOKEN"
        )
        self._refresh_token: str | None = _validate_token_value(
            os.environ.get("SENTINEL_REFRESH_TOKEN"), "SENTINEL_REFRESH_TOKEN"
        )
        org_env = (os.environ.get("SENTINEL_ORGANIZATION_ID") or "").strip()
        self.organization_id: str | None = _validate_uuid(org_env, "SENTINEL_ORGANIZATION_ID") if org_env else None
        self._refreshed_once = False

    def _headers(self, *, auth: bool = True, content_type: str | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if content_type:
            headers["Content-Type"] = content_type
        if self.organization_id:
            headers["X-Organization-ID"] = self.organization_id
        if auth:
            if not self._access_token:
                self._login_from_env()
            if not self._access_token:
                raise SentinelClientError(
                    "Authentication required. Set SENTINEL_ACCESS_TOKEN (or SENTINEL_EMAIL + SENTINEL_PASSWORD)."
                )
            headers["Authorization"] = f"Bearer {self._access_token}"
        return headers

    def _login_from_env(self) -> None:
        email = (os.environ.get("SENTINEL_EMAIL") or "").strip()
        password = os.environ.get("SENTINEL_PASSWORD") or ""
        if not email or not password:
            return
        data = self.request_json(
            "POST",
            f"{API_PREFIX}/auth/login",
            json_body={"email": email, "password": password},
            auth=False,
        )
        token = _validate_token_value(
            data.get("access_token") if isinstance(data, dict) else None,
            "login access_token",
        )
        if not token:
            raise SentinelClientError("Login response did not contain a valid access_token.")
        self._access_token = token
        refresh = _validate_token_value(
            data.get("refresh_token") if isinstance(data, dict) and isinstance(data.get("refresh_token"), str) else None,
            "login refresh_token",
        )
        if refresh:
            self._refresh_token = refresh

    def _try_refresh(self) -> bool:
        if self._refreshed_once or not self._refresh_token:
            return False
        self._refreshed_once = True
        try:
            data = self.request_json(
                "POST",
                f"{API_PREFIX}/auth/refresh",
                json_body={"refresh_token": self._refresh_token},
                auth=False,
            )
        except SentinelClientError:
            return False
        if not isinstance(data, dict):
            return False
        new_access = _validate_token_value(
            data.get("access_token") if isinstance(data.get("access_token"), str) else None,
            "refresh access_token",
        )
        new_refresh = _validate_token_value(
            data.get("refresh_token") if isinstance(data.get("refresh_token"), str) else None,
            "refresh refresh_token",
        )
        if new_access:
            self._access_token = new_access
            if new_refresh:
                self._refresh_token = new_refresh
            return True
        return False

    def _parse_envelope(self, raw_body: bytes, status_code: int) -> Any:
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SentinelClientError(
                f"Backend returned non-JSON response (HTTP {status_code}).",
                status_code=status_code,
            ) from exc

        if not isinstance(payload, dict) or "meta" not in payload or "error" not in payload:
            raise SentinelClientError(
                f"Unexpected response structure (missing envelope keys) on HTTP {status_code}.",
                status_code=status_code,
            )

        meta = payload.get("meta") if isinstance(payload.get("meta"), dict) else {}
        request_id = str(meta.get("request_id")) if meta.get("request_id") else None
        err = payload.get("error")
        if err is not None:
            if isinstance(err, dict):
                code = str(err.get("code") or "api_error")
                msg = str(err.get("message") or "API request failed.")
            else:
                code, msg = "api_error", str(err)
            raise SentinelClientError(
                f"{msg} [code={code}, status={status_code}, request_id={request_id}]",
                status_code=status_code,
                code=code,
                request_id=request_id,
            )
        if status_code >= 400:
            raise SentinelClientError(
                f"HTTP error {status_code} [request_id={request_id}]",
                status_code=status_code,
                request_id=request_id,
            )
        return payload.get("data")

    def request_raw(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        content_type: str | None = None,
        auth: bool = True,
        allow_refresh: bool = True,
        accept: str = "application/json",
    ) -> tuple[int, bytes, dict[str, str]]:
        url = f"{self.base_url}{path}"
        headers = self._headers(auth=auth, content_type=content_type)
        headers["Accept"] = accept
        req = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
        try:
            with self._opener.open(req, timeout=self.timeout) as resp:
                return resp.status, _read_bounded(resp), dict(resp.headers.items())
        except urllib.error.HTTPError as exc:
            err_body = _read_bounded(exc)
            if exc.code == 401 and auth and allow_refresh and self._try_refresh():
                return self.request_raw(
                    method,
                    path,
                    body=body,
                    content_type=content_type,
                    auth=True,
                    allow_refresh=False,
                    accept=accept,
                )
            if exc.code == 429:
                retry_after = exc.headers.get("Retry-After", "60") if exc.headers else "60"
                request_id: str | None = None
                try:
                    payload = json.loads(err_body.decode("utf-8"))
                    if isinstance(payload, dict) and isinstance(payload.get("meta"), dict):
                        rid = payload["meta"].get("request_id")
                        request_id = str(rid) if rid else None
                except (UnicodeDecodeError, json.JSONDecodeError):
                    pass
                rid_suffix = f" [request_id={request_id}]" if request_id else ""
                raise SentinelClientError(
                    f"Rate limit exceeded (HTTP 429). Retry after {retry_after}s.{rid_suffix}",
                    status_code=429,
                    code="rate_limit_exceeded",
                    request_id=request_id,
                ) from exc
            try:
                self._parse_envelope(err_body, exc.code)
            except SentinelClientError as parsed_err:
                if exc.code == 401 and auth:
                    hint = (
                        " Provide a fresh SENTINEL_ACCESS_TOKEN, or set SENTINEL_REFRESH_TOKEN"
                        " / SENTINEL_EMAIL + SENTINEL_PASSWORD."
                    )
                    raise SentinelClientError(
                        f"{parsed_err}{hint}",
                        status_code=parsed_err.status_code,
                        code=parsed_err.code,
                        request_id=parsed_err.request_id,
                    ) from exc
                raise
            raise SentinelClientError(f"HTTP {exc.code}", status_code=exc.code) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise SentinelClientError(f"Network error contacting Sentinel AI backend: {exc}") from exc

    def request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        auth: bool = True,
    ) -> Any:
        body: bytes | None = None
        content_type: str | None = None
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            content_type = "application/json"
        status_code, raw, _ = self.request_raw(
            method,
            path,
            body=body,
            content_type=content_type,
            auth=auth,
        )
        return self._parse_envelope(raw, status_code)

    def health(self) -> dict[str, Any]:
        return self.request_json("GET", f"{API_PREFIX}/health", auth=False)

    def sandbox_health(self) -> dict[str, Any]:
        return self.request_json("GET", f"{API_PREFIX}/health/sandbox", auth=False)

    def whoami(self) -> dict[str, Any]:
        """Verify current JWT authentication and return user/organization metadata (no tokens)."""
        return self.request_json("GET", f"{API_PREFIX}/auth/me", auth=True)

    def submit_review(
        self,
        target: Path,
        *,
        project_name: str | None = None,
        repository_id: str | None = None,
        max_upload_mb: int = MAX_UPLOAD_MB_DEFAULT,
    ) -> dict[str, Any]:
        filename, content, content_type = _prepare_upload_payload(target, max_upload_mb)
        fields: list[tuple[str, str]] = []
        if project_name:
            fields.append(("project_name", project_name.strip()))
        if repository_id:
            fields.append(("repository_id", _validate_uuid(repository_id, "repository_id")))
        body, multipart_ct = _build_multipart_body(
            fields,
            [("files", filename, content, content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream")],
        )
        status_code, raw, _ = self.request_raw(
            "POST",
            f"{API_PREFIX}/reviews",
            body=body,
            content_type=multipart_ct,
            auth=True,
        )
        data = self._parse_envelope(raw, status_code)
        if status_code not in {200, 202} or not isinstance(data, dict) or not data.get("review_id"):
            raise SentinelClientError("Review submission did not return a confirmed review_id.", status_code=status_code)
        return data

    def get_review(
        self,
        review_id: str,
        *,
        include_findings: bool = True,
        severity: str | None = None,
        category: str | None = None,
        verification_status: str | None = None,
    ) -> dict[str, Any]:
        rid = _validate_uuid(review_id, "review_id")
        params: dict[str, str] = {"include_findings": "true" if include_findings else "false"}
        if severity:
            if severity not in VALID_SEVERITIES:
                raise SentinelClientError(f"Invalid severity '{severity}'. Must be one of {sorted(VALID_SEVERITIES)}.")
            params["severity"] = severity
        if category:
            params["category"] = category
        if verification_status:
            if verification_status not in VALID_VERIFICATION_STATUSES:
                raise SentinelClientError(
                    f"Invalid verification_status '{verification_status}'. Must be one of {sorted(VALID_VERIFICATION_STATUSES)}."
                )
            params["verification_status"] = verification_status
        query = urllib.parse.urlencode(params)
        data = self.request_json("GET", f"{API_PREFIX}/reviews/{rid}?{query}", auth=True)
        if not isinstance(data, dict) or data.get("id") != rid:
            raise SentinelClientError("Backend returned unexpected review payload.")
        return data

    def poll_review(self, review_id: str, *, poll_timeout: float = 120.0) -> dict[str, Any]:
        deadline = time.monotonic() + poll_timeout
        delay = 2.0
        while True:
            review = self.get_review(review_id, include_findings=True)
            status = str(review.get("status") or "")
            if status in TERMINAL_REVIEW_STATUSES:
                if status != "completed":
                    raise SentinelClientError(f"Review {review_id} terminated with status='{status}'.")
                return review
            if time.monotonic() >= deadline:
                raise SentinelClientError(
                    f"Timed out waiting for review {review_id} (last status='{status}'). "
                    "Do NOT treat this review as completed."
                )
            time.sleep(min(delay, max(0.2, deadline - time.monotonic())))
            delay = min(5.0, delay + 1.0)

    def get_finding(self, finding_id: str) -> dict[str, Any]:
        fid = _validate_uuid(finding_id, "finding_id")
        return self.request_json("GET", f"{API_PREFIX}/findings/{fid}", auth=True)

    def export_review(self, review_id: str, *, export_format: str = "markdown") -> str:
        rid = _validate_uuid(review_id, "review_id")
        if export_format not in {"markdown", "json"}:
            raise SentinelClientError("export_format must be 'markdown' or 'json'.")
        if export_format == "json":
            data = self.request_json("GET", f"{API_PREFIX}/reviews/{rid}/export?format=json", auth=True)
            return json.dumps(data, indent=2)
        status_code, raw, _ = self.request_raw(
            "GET",
            f"{API_PREFIX}/reviews/{rid}/export?format=markdown",
            auth=True,
            accept="text/markdown",
        )
        if status_code != 200:
            raise SentinelClientError(f"Markdown export failed (HTTP {status_code}).", status_code=status_code)
        return raw.decode("utf-8", errors="replace")

    def ask_assistant(
        self,
        message: str,
        *,
        review_id: str | None = None,
        finding_id: str | None = None,
        repository_id: str | None = None,
    ) -> dict[str, Any]:
        msg = message.strip()
        if not msg or len(msg) > 4000:
            raise SentinelClientError("Assistant message must be between 1 and 4000 characters.")
        payload: dict[str, Any] = {"message": msg, "history": []}
        if review_id:
            payload["review_id"] = _validate_uuid(review_id, "review_id")
        if finding_id:
            payload["finding_id"] = _validate_uuid(finding_id, "finding_id")
        if repository_id:
            payload["repository_id"] = _validate_uuid(repository_id, "repository_id")
        return self.request_json("POST", f"{API_PREFIX}/assistant/chat", json_body=payload, auth=True)


def _format_review_summary(review: dict[str, Any]) -> str:
    token_usage = review.get("token_usage") or {}
    findings = review.get("findings") or []
    lines = [
        f"# Sentinel AI Review — {review.get('repository_name')}",
        f"- Review ID: {review.get('id')}",
        f"- Status: {review.get('status')}",
        f"- Quality Score: {review.get('quality_score')} / 100",
        f"- Latency: {review.get('latency_ms')} ms",
        f"- Files Analyzed: {len(review.get('changed_files') or [])}",
        f"- Findings: {len(findings)}",
        f"- Analysis Mode: {token_usage.get('mode', 'unknown')}",
        f"- Agents Executed: {', '.join(review.get('agents_executed') or []) or 'N/A'}",
    ]
    summary = (review.get("ai_report") or {}).get("executive_summary")
    if summary:
        lines.extend(["", "## Executive Summary", summary])
    if findings:
        lines.extend(["", "## Findings"])
        for f in findings:
            lines.append(
                f"- [{str(f.get('severity', '')).upper()}] {f.get('code')}: {f.get('title')} "
                f"({f.get('file')}:{f.get('start_line')}-{f.get('end_line')}, "
                f"confidence={int(float(f.get('confidence', 0)) * 100)}%, "
                f"verification={f.get('verification_status')})"
            )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sentinel AI API helper for AI agents.")
    parser.add_argument("--base-url", default=None, help="Override SENTINEL_BASE_URL.")
    parser.add_argument("--timeout", type=float, default=60.0, help="HTTP request timeout in seconds.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("health", help="Check backend liveness (GET /api/v1/health).")
    sub.add_parser("sandbox", help="Check sandbox availability (GET /api/v1/health/sandbox).")
    sub.add_parser("whoami", help="Verify JWT auth and show user/org roles (GET /api/v1/auth/me).")

    p_rev = sub.add_parser("review", help="Upload Python file/dir/ZIP and poll until completed.")
    p_rev.add_argument("target", type=Path, help="Path to .py file, .zip archive, or directory.")
    p_rev.add_argument("--project-name", default=None, help="Optional project name.")
    p_rev.add_argument("--repository-id", default=None, help="Optional existing repository UUID.")
    p_rev.add_argument("--max-upload-mb", type=int, default=MAX_UPLOAD_MB_DEFAULT, help="Max upload size (default 10 MB for Render).")
    p_rev.add_argument("--poll-timeout", type=float, default=120.0, help="Polling timeout in seconds.")
    p_rev.add_argument("--no-wait", action="store_true", help="Return 202 queued payload without polling.")
    p_rev.add_argument("--format", choices=["summary", "json"], default="summary", help="Output format.")

    p_get = sub.add_parser("get-review", help="Fetch a review by UUID.")
    p_get.add_argument("review_id")
    p_get.add_argument("--severity", choices=sorted(VALID_SEVERITIES), default=None)
    p_get.add_argument("--category", default=None)
    p_get.add_argument("--verification-status", choices=sorted(VALID_VERIFICATION_STATUSES), default=None)

    p_find = sub.add_parser("finding", help="Fetch forensic detail for one finding UUID.")
    p_find.add_argument("finding_id")

    p_exp = sub.add_parser("export", help="Export review report (markdown or json).")
    p_exp.add_argument("review_id")
    p_exp.add_argument("--format", choices=["markdown", "json"], default="markdown")

    p_ask = sub.add_parser("ask", help="Ask the grounded Sentinel AI assistant about a review.")
    p_ask.add_argument("review_id")
    p_ask.add_argument("message")
    p_ask.add_argument("--finding-id", default=None)

    args = parser.parse_args(argv)
    client = SentinelClient(base_url=args.base_url, timeout=args.timeout)

    try:
        if args.command == "health":
            print(json.dumps(client.health(), indent=2))
        elif args.command == "sandbox":
            print(json.dumps(client.sandbox_health(), indent=2))
        elif args.command == "whoami":
            print(json.dumps(client.whoami(), indent=2))
        elif args.command == "review":
            queued = client.submit_review(
                args.target,
                project_name=args.project_name,
                repository_id=args.repository_id,
                max_upload_mb=args.max_upload_mb,
            )
            if args.no_wait:
                print(json.dumps(queued, indent=2))
                return 0
            completed = client.poll_review(queued["review_id"], poll_timeout=args.poll_timeout)
            if args.format == "json":
                print(json.dumps(completed, indent=2))
            else:
                print(_format_review_summary(completed))
        elif args.command == "get-review":
            print(
                json.dumps(
                    client.get_review(
                        args.review_id,
                        severity=args.severity,
                        category=args.category,
                        verification_status=args.verification_status,
                    ),
                    indent=2,
                )
            )
        elif args.command == "finding":
            print(json.dumps(client.get_finding(args.finding_id), indent=2))
        elif args.command == "export":
            print(client.export_review(args.review_id, export_format=args.format))
        elif args.command == "ask":
            print(json.dumps(client.ask_assistant(args.message, review_id=args.review_id, finding_id=args.finding_id), indent=2))
        return 0
    except SentinelClientError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
