"""Constant-time GitHub webhook HMAC-SHA256 verification and replay-protection cache."""

import hashlib
import hmac
from collections import OrderedDict

from backend.core.config import get_settings
from backend.core.errors import AuthenticationError, ConflictError, ServiceUnavailableError
from backend.core.redis_client import create_redis_client


class WebhookReplayGuard:
    """Tracks processed X-GitHub-Delivery IDs for 24h in Redis with local fallback."""

    def __init__(self, max_local: int = 2048) -> None:
        self._seen: OrderedDict[str, bool] = OrderedDict()
        self._max_local = max_local

    def _redis(self):
        try:
            from redis.exceptions import RedisError

            client = create_redis_client(
                get_settings().redis_url,
                socket_connect_timeout=0.2,
                socket_timeout=0.2,
                decode_responses=True,
            )
            try:
                client.ping()
                return client
            except (RedisError, OSError, ValueError):
                client.close()
                return None
        except (ImportError, OSError, ValueError):
            return None

    def check_and_mark(self, delivery_id: str, ttl_seconds: int = 86400) -> None:
        """Reject duplicate delivery IDs; otherwise mark as seen."""
        if not delivery_id or not delivery_id.strip():
            raise AuthenticationError("Missing X-GitHub-Delivery header.")

        key = f"sentinel:gh_delivery:{delivery_id.strip()}"
        client = self._redis()
        if client is not None:
            try:
                created = client.set(key, "1", nx=True, ex=ttl_seconds)
                if not created:
                    raise ConflictError(f"Duplicate webhook delivery '{delivery_id}' rejected.")
                return
            finally:
                client.close()

        if delivery_id in self._seen:
            raise ConflictError(f"Duplicate webhook delivery '{delivery_id}' rejected.")
        self._seen[delivery_id] = True
        self._seen.move_to_end(delivery_id)
        if len(self._seen) > self._max_local:
            self._seen.popitem(last=False)


def verify_github_signature(raw_body: bytes, signature_header: str | None, secret: str) -> None:
    """Verify X-Hub-Signature-256 using constant-time HMAC comparison."""
    if not secret:
        raise ServiceUnavailableError(
            "GITHUB_WEBHOOK_SECRET is not configured on this server."
        )
    if not signature_header or not signature_header.startswith("sha256="):
        raise AuthenticationError("Missing or malformed X-Hub-Signature-256 header.")

    expected_digest = hmac.new(
        secret.encode("utf-8"),
        msg=raw_body,
        digestmod=hashlib.sha256,
    ).hexdigest()
    expected = f"sha256={expected_digest}"

    if not hmac.compare_digest(expected, signature_header.strip()):
        raise AuthenticationError("Invalid GitHub webhook signature.")
