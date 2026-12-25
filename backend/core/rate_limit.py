"""Redis-backed fixed-window rate limiter with bounded in-memory fallback."""

import threading
import time
import uuid
from collections import OrderedDict, deque
from collections.abc import Callable

from fastapi import Request

from backend.core.config import get_settings
from backend.core.errors import RateLimitError
from backend.core.logging import get_logger
from backend.core.redis_client import create_redis_client

logger = get_logger(__name__)


class RateLimiter:
    """Rate limiter supporting Redis atomic counters and an in-memory sliding-window fallback."""

    def __init__(self, max_local_keys: int = 4096, namespace: str | None = None) -> None:
        self._max_local_keys = max_local_keys
        self._namespace = namespace or str(uuid.uuid4())[:8]
        self._lock = threading.Lock()
        self._local_buckets: OrderedDict[str, deque[float]] = OrderedDict()

    def _redis_client(self):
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

    def check(self, *, bucket_key: str, max_requests: int, window_seconds: int) -> None:
        """Enforce `max_requests` per `window_seconds` for `bucket_key`, raising RateLimitError."""
        settings = get_settings()
        if not settings.rate_limit_enabled or max_requests <= 0 or window_seconds <= 0:
            return

        prefix = (
            f"sentinel:rl:{self._namespace}"
            if settings.environment == "test"
            else "sentinel:rl"
        )
        now = time.time()
        window_id = int(now // window_seconds)
        redis_key = f"{prefix}:{bucket_key}:{window_id}"

        client = self._redis_client()
        if client is not None:
            try:
                count = int(client.incr(redis_key))
                if count == 1:
                    client.expire(redis_key, window_seconds + 1)
                if count > max_requests:
                    ttl = int(client.ttl(redis_key) or window_seconds)
                    raise RateLimitError(
                        "Too many requests. Please wait before retrying.",
                        retry_after=max(1, ttl),
                        details={"limit": max_requests, "window_seconds": window_seconds},
                    )
                return
            except RateLimitError:
                raise
            except (OSError, ValueError) as exc:
                logger.debug(
                    "Redis rate limit check failed; falling back to local store",
                    extra={"extra_data": {"error": str(exc)}},
                )
            finally:
                client.close()

        # In-memory sliding-window fallback
        cutoff = now - window_seconds
        with self._lock:
            dq = self._local_buckets.get(bucket_key)
            if dq is None:
                dq = deque()
                self._local_buckets[bucket_key] = dq
            else:
                self._local_buckets.move_to_end(bucket_key)

            while dq and dq[0] <= cutoff:
                dq.popleft()

            if len(dq) >= max_requests:
                retry_after = max(1, int(dq[0] + window_seconds - now) + 1)
                raise RateLimitError(
                    "Too many requests. Please wait before retrying.",
                    retry_after=retry_after,
                    details={"limit": max_requests, "window_seconds": window_seconds},
                )

            dq.append(now)
            if len(self._local_buckets) > self._max_local_keys:
                self._local_buckets.popitem(last=False)


_DEFAULT_LIMITER = RateLimiter()


def get_rate_limiter(request: Request) -> RateLimiter:
    limiter = getattr(request.app.state, "rate_limiter", None)
    if isinstance(limiter, RateLimiter):
        return limiter
    return _DEFAULT_LIMITER


def _client_identifier(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def rate_limit_auth(scope: str) -> Callable[[Request], None]:
    """FastAPI dependency enforcing auth endpoint rate limits per client IP and scope."""

    def _dependency(request: Request) -> None:
        settings = get_settings()
        limiter = get_rate_limiter(request)
        client_id = _client_identifier(request)
        limiter.check(
            bucket_key=f"auth:{scope}:{client_id}",
            max_requests=settings.rate_limit_auth_requests,
            window_seconds=settings.rate_limit_auth_window_seconds,
        )

    return _dependency


def enforce_chat_rate_limit(request: Request, *, user_id: str) -> None:
    """Enforce chat rate limit keyed by authenticated user ID and client IP."""
    settings = get_settings()
    limiter = get_rate_limiter(request)
    client_id = _client_identifier(request)
    limiter.check(
        bucket_key=f"chat:{user_id}:{client_id}",
        max_requests=settings.rate_limit_chat_requests,
        window_seconds=settings.rate_limit_chat_window_seconds,
    )


def enforce_review_rate_limit(
    request: Request,
    *,
    user_id: str,
    organization_id: str,
) -> None:
    """Enforce review submission rate limit keyed by org, user ID, and client IP."""
    settings = get_settings()
    limiter = get_rate_limiter(request)
    client_id = _client_identifier(request)
    limiter.check(
        bucket_key=f"reviews:{organization_id}:{user_id}:{client_id}",
        max_requests=settings.rate_limit_reviews_requests,
        window_seconds=settings.rate_limit_reviews_window_seconds,
    )
