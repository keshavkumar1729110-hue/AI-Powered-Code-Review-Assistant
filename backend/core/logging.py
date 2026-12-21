"""Structured JSON logging with request correlation and secret redaction."""

import json
import logging
import re
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

_SENSITIVE_KEYS = frozenset({
    "password",
    "password_hash",
    "secret",
    "token",
    "access_token",
    "refresh_token",
    "authorization",
    "api_key",
    "jwt_secret_key",
    "llm_api_key",
    "github_webhook_secret",
    "github_client_secret",
    "github_token",
    "client_secret",
    "webhook_secret",
    "private_key",
    "database_url",
    "migration_database_url",
    "redis_url",
    "celery_broker_url",
    "celery_result_backend",
    "postgres_password",
    "postgres_app_password",
    "postgres_migrator_password",
    "redis_password",
    "sentry_dsn",
    "dsn",
    "x_hub_signature_256",
})

_URI_CREDS_RE = re.compile(
    r"((?:postgresql(?:\+\w+)?|postgres|rediss?|https?)://[^:@/\s]*:)([^@/\s]+)(@)",
    re.IGNORECASE,
)


def _redact_string(value: str) -> str:
    return _URI_CREDS_RE.sub(r"\1[REDACTED]\3", value)


def _redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: ("[REDACTED]" if str(k).lower() in _SENSITIVE_KEYS else _redact(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_redact(item) for item in obj]
    if isinstance(obj, str):
        return _redact_string(obj)
    return obj


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON for log aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_ctx.get(),
            "message": _redact_string(record.getMessage()),
        }
        extra_data = getattr(record, "extra_data", None)
        if isinstance(extra_data, dict):
            payload["context"] = _redact(extra_data)
        if record.exc_info:
            payload["exception"] = _redact_string(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger with structured JSON output."""
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())

    root.handlers.clear()
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
