"""Content-hash cache for AI/static analysis results (Redis with in-memory fallback)."""

import hashlib
import json
from collections import OrderedDict
from typing import Any

from backend.core.config import get_settings
from backend.core.logging import get_logger
from backend.core.redis_client import create_redis_client

logger = get_logger(__name__)


class AnalysisCache:
    """Caches deterministic and AI agent responses by (content_hash, rule_hash, prompt_version)."""

    def __init__(self, max_local_entries: int = 256) -> None:
        self._local: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._max_local = max_local_entries

    @staticmethod
    def build_key(file_sha256: str, rule_set_hash: str, prompt_version: str, agent_name: str) -> str:
        digest = hashlib.sha256(
            f"{file_sha256}:{rule_set_hash}:{prompt_version}:{agent_name}".encode()
        ).hexdigest()
        return f"sentinel:ai_cache:{digest}"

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

    def get(self, key: str) -> dict[str, Any] | None:
        client = self._redis_client()
        if client is not None:
            try:
                raw = client.get(key)
                if raw:
                    return json.loads(raw)
            except (OSError, ValueError) as exc:
                logger.debug("Redis cache read skipped", extra={"extra_data": {"error": str(exc)}})
            finally:
                client.close()

        if key in self._local:
            self._local.move_to_end(key)
            return self._local[key]
        return None

    def set(self, key: str, value: dict[str, Any], ttl_seconds: int = 3600) -> None:
        client = self._redis_client()
        if client is not None:
            try:
                client.setex(key, ttl_seconds, json.dumps(value))
            except (OSError, ValueError) as exc:
                logger.debug("Redis cache write skipped", extra={"extra_data": {"error": str(exc)}})
            finally:
                client.close()

        self._local[key] = value
        self._local.move_to_end(key)
        if len(self._local) > self._max_local:
            self._local.popitem(last=False)
