"""Aligned Redis and Celery TLS/mTLS client configuration helpers."""

import ssl
from typing import Any
from urllib.parse import parse_qs, urlparse

from backend.core.config import Settings, get_settings

_CERT_REQS_MAP: dict[str, ssl.VerifyMode] = {
    "required": ssl.CERT_REQUIRED,
    "cert_required": ssl.CERT_REQUIRED,
    "optional": ssl.CERT_OPTIONAL,
    "cert_optional": ssl.CERT_OPTIONAL,
    "none": ssl.CERT_NONE,
    "cert_none": ssl.CERT_NONE,
}

_REDIS_CERT_REQS_STR: dict[ssl.VerifyMode, str] = {
    ssl.CERT_REQUIRED: "required",
    ssl.CERT_OPTIONAL: "optional",
    ssl.CERT_NONE: "none",
}


def resolve_redis_ssl_options(
    url: str,
    settings: Settings | None = None,
) -> dict[str, Any] | None:
    """Resolve normalized SSL/mTLS options for a rediss:// URL merged with Settings."""
    if not url.strip().lower().startswith("rediss://"):
        return None

    cfg = settings or get_settings()
    query = parse_qs(urlparse(url).query)

    def _first(key: str) -> str:
        vals = query.get(key)
        return vals[0].strip() if vals and vals[0] else ""

    cert_reqs_raw = (_first("ssl_cert_reqs") or cfg.redis_ssl_cert_reqs or "required").strip().lower()
    verify_mode = _CERT_REQS_MAP.get(cert_reqs_raw, ssl.CERT_REQUIRED)

    opts: dict[str, Any] = {"ssl_cert_reqs": verify_mode}
    ca_certs = _first("ssl_ca_certs") or cfg.redis_ssl_ca_certs.strip()
    certfile = _first("ssl_certfile") or cfg.redis_ssl_certfile.strip()
    keyfile = _first("ssl_keyfile") or cfg.redis_ssl_keyfile.strip()

    if ca_certs:
        opts["ssl_ca_certs"] = ca_certs
    if certfile:
        opts["ssl_certfile"] = certfile
    if keyfile:
        opts["ssl_keyfile"] = keyfile
    return opts


def create_redis_client(
    url: str | None = None,
    *,
    settings: Settings | None = None,
    **kwargs: Any,
):
    """Create a redis.Redis client with aligned TLS/mTLS settings from URL and Settings."""
    import redis

    cfg = settings or get_settings()
    target_url = url or cfg.redis_url
    ssl_opts = resolve_redis_ssl_options(target_url, cfg)
    if ssl_opts:
        query_keys = set(parse_qs(urlparse(target_url).query).keys())
        for key, value in ssl_opts.items():
            if key in query_keys:
                continue
            if key == "ssl_cert_reqs" and isinstance(value, ssl.VerifyMode):
                kwargs.setdefault(key, _REDIS_CERT_REQS_STR.get(value, "required"))
            else:
                kwargs.setdefault(key, value)
    return redis.Redis.from_url(target_url, **kwargs)
