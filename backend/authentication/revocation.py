"""Redis-backed JWT revocation store (JTI denylist) with bounded in-memory fallback."""

import threading
import time
from collections import OrderedDict
from typing import Any

from backend.core.config import get_settings
from backend.core.logging import get_logger
from backend.core.redis_client import create_redis_client

logger = get_logger(__name__)


class TokenRevocationStore:
    """Stores revoked JWT IDs (`jti`) in Redis with TTL and an in-memory fallback."""

    def __init__(self, max_local_entries: int = 10000) -> None:
        self._max_local = max_local_entries
        self._lock = threading.Lock()
        self._local: OrderedDict[str, float] = OrderedDict()

    @staticmethod
    def _redis_client():
        redis_url = (get_settings().redis_url or "").strip()
        if not redis_url:
            return None
        try:
            from redis.exceptions import RedisError

            client = create_redis_client(
                redis_url,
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

    @staticmethod
    def _key(jti: str) -> str:
        return f"sentinel:jwt_revoked:{jti}"

    def _prune_local_locked(self, now: float) -> None:
        expired = [k for k, exp_ts in self._local.items() if exp_ts <= now]
        for k in expired:
            self._local.pop(k, None)

    def revoke(self, jti: str, ttl_seconds: int) -> None:
        """Mark a JWT ID as revoked until its natural expiration."""
        if not jti:
            return
        ttl = max(1, int(ttl_seconds))
        key = self._key(jti)

        client = self._redis_client()
        if client is not None:
            try:
                from redis.exceptions import RedisError

                client.setex(key, ttl, "1")
                return
            except (RedisError, OSError, ValueError) as exc:
                logger.warning(
                    "Redis JWT revocation write failed; falling back to local store",
                    extra={"extra_data": {"error": str(exc)}},
                )
            finally:
                client.close()

        now = time.time()
        with self._lock:
            self._prune_local_locked(now)
            self._local[jti] = now + ttl
            self._local.move_to_end(jti)
            while len(self._local) > self._max_local:
                self._local.popitem(last=False)

    def consume_once(self, jti: str, ttl_seconds: int) -> bool:
        """Atomically mark a single-use token ID (e.g. refresh token) as consumed.

        Returns True if this call consumed the token; False if it was already revoked.
        """
        if not jti:
            return False
        ttl = max(1, int(ttl_seconds))
        key = self._key(jti)

        client = self._redis_client()
        if client is not None:
            try:
                from redis.exceptions import RedisError

                created = client.set(key, "1", ex=ttl, nx=True)
                return bool(created)
            except (RedisError, OSError, ValueError) as exc:
                logger.warning(
                    "Redis JWT single-use consume failed; falling back to local store",
                    extra={"extra_data": {"error": str(exc)}},
                )
            finally:
                client.close()

        now = time.time()
        with self._lock:
            self._prune_local_locked(now)
            existing_exp = self._local.get(jti)
            if existing_exp is not None and existing_exp > now:
                return False
            self._local[jti] = now + ttl
            self._local.move_to_end(jti)
            while len(self._local) > self._max_local:
                self._local.popitem(last=False)
            return True

    def is_revoked(self, jti: str) -> bool:
        """Return True if the JWT ID has been revoked."""
        if not jti:
            return False
        key = self._key(jti)

        client = self._redis_client()
        if client is not None:
            try:
                from redis.exceptions import RedisError

                return bool(client.exists(key))
            except (RedisError, OSError, ValueError) as exc:
                logger.warning(
                    "Redis JWT revocation check failed; checking local store",
                    extra={"extra_data": {"error": str(exc)}},
                )
            finally:
                client.close()

        now = time.time()
        with self._lock:
            exp_ts = self._local.get(jti)
            if exp_ts is None:
                return False
            if exp_ts <= now:
                self._local.pop(jti, None)
                return False
            return True

    def clear_local(self) -> None:
        with self._lock:
            self._local.clear()


token_revocation_store = TokenRevocationStore()


def revoke_token_payload(payload: dict[str, Any]) -> None:
    """Revoke a decoded JWT payload using its `jti` and remaining `exp` lifetime."""
    jti = payload.get("jti")
    if not jti:
        return
    exp = payload.get("exp")
    if isinstance(exp, (int, float)):
        ttl = max(1, int(exp - time.time()))
    else:
        ttl = get_settings().refresh_token_expire_days * 86400
    token_revocation_store.revoke(str(jti), ttl_seconds=ttl)


def consume_token_payload_once(payload: dict[str, Any]) -> bool:
    """Atomically consume a decoded single-use JWT payload (e.g. refresh rotation)."""
    jti = payload.get("jti")
    if not jti:
        return False
    exp = payload.get("exp")
    if isinstance(exp, (int, float)):
        ttl = max(1, int(exp - time.time()))
    else:
        ttl = get_settings().refresh_token_expire_days * 86400
    return token_revocation_store.consume_once(str(jti), ttl_seconds=ttl)


def is_token_revoked(jti: str) -> bool:
    """Check whether a token ID has been revoked."""
    return token_revocation_store.is_revoked(jti)
