"""Celery application configuration for async static, AI, and sandbox workers."""

from celery import Celery

from backend.core.config import get_settings
from backend.core.redis_client import resolve_redis_ssl_options

settings = get_settings()

celery_app = Celery(
    "sentinel_ai",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["backend.reviews.tasks", "backend.fixes.tasks"],
)

_celery_conf: dict = {
    "task_serializer": "json",
    "result_serializer": "json",
    "accept_content": ["json"],
    "timezone": "UTC",
    "enable_utc": True,
    "task_track_started": True,
    "task_acks_late": True,
    "worker_prefetch_multiplier": 1,
}

_broker_ssl = resolve_redis_ssl_options(settings.celery_broker_url, settings)
if _broker_ssl is not None:
    _celery_conf["broker_use_ssl"] = _broker_ssl

_backend_ssl = resolve_redis_ssl_options(settings.celery_result_backend, settings)
if _backend_ssl is not None:
    _celery_conf["redis_backend_use_ssl"] = _backend_ssl

celery_app.conf.update(**_celery_conf)
