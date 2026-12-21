"""Celery task and JobDispatcher for async review execution."""

import uuid
from pathlib import Path

from fastapi import BackgroundTasks
from sqlalchemy.orm import Session, sessionmaker

from backend.core.config import get_settings
from backend.core.logging import get_logger
from backend.core.redis_client import create_redis_client
from backend.db.session import set_rls_org_context
from backend.reviews.celery_app import celery_app
from backend.reviews.orchestrator import execute_python_review

logger = get_logger(__name__)


def _redis_broker_reachable() -> bool:
    try:
        from redis.exceptions import RedisError

        client = create_redis_client(
            get_settings().celery_broker_url,
            socket_connect_timeout=0.25,
            socket_timeout=0.25,
        )
        try:
            client.ping()
            return True
        except (RedisError, OSError, ValueError):
            return False
        finally:
            client.close()
    except (ImportError, OSError, ValueError):
        return False


def run_review_with_session_factory(
    review_id: uuid.UUID,
    project_dir_str: str,
    session_factory: sessionmaker[Session],
    organization_id: uuid.UUID | None = None,
) -> None:
    db = session_factory()
    try:
        if organization_id is not None:
            set_rls_org_context(db, organization_id)
        execute_python_review(review_id, Path(project_dir_str), db)
    finally:
        db.close()


@celery_app.task(name="sentinel.run_python_review")
def run_python_review_task(
    review_id_str: str,
    project_dir_str: str,
    organization_id_str: str | None = None,
) -> dict:
    from backend.db.session import SessionLocal

    review_id = uuid.UUID(review_id_str)
    db = SessionLocal()
    try:
        if organization_id_str:
            set_rls_org_context(db, uuid.UUID(organization_id_str))
        review = execute_python_review(review_id, Path(project_dir_str), db)
        return {"review_id": review_id_str, "status": review.status.value}
    finally:
        db.close()


def dispatch_review_job(
    review_id: uuid.UUID,
    project_dir: Path,
    background_tasks: BackgroundTasks,
    session_factory: sessionmaker[Session],
    organization_id: uuid.UUID | None = None,
) -> str:
    """Dispatch review via Celery when Redis broker is online, else FastAPI BackgroundTasks."""
    org_str = str(organization_id) if organization_id is not None else None
    if _redis_broker_reachable():
        run_python_review_task.delay(str(review_id), str(project_dir), org_str)
        logger.info("Dispatched review to Celery worker", extra={"extra_data": {"review_id": str(review_id)}})
        return "celery"

    background_tasks.add_task(
        run_review_with_session_factory,
        review_id,
        str(project_dir),
        session_factory,
        organization_id,
    )
    logger.info(
        "Dispatched review to local background worker",
        extra={"extra_data": {"review_id": str(review_id)}},
    )
    return "background"
