"""Health and readiness endpoints verifying database, migrations, cache, and sandbox."""

from functools import lru_cache
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.util.exc import CommandError
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.errors import error_response, success_response
from backend.core.redis_client import create_redis_client
from backend.db.session import get_db
from engines.verification.sandbox_runner import check_sandbox_health

router = APIRouter(tags=["health"])

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ALEMBIC_INI_PATH = _REPO_ROOT / "alembic.ini"


@lru_cache
def _get_expected_alembic_head() -> str | None:
    """Return the single expected Alembic head revision, or None if missing/ambiguous."""
    try:
        if not _ALEMBIC_INI_PATH.is_file():
            return None
        cfg = Config(str(_ALEMBIC_INI_PATH))
        script_location = cfg.get_main_option("script_location")
        if script_location:
            loc_path = Path(script_location)
            if not loc_path.is_absolute():
                cfg.set_main_option("script_location", str((_REPO_ROOT / loc_path).resolve()))
        script = ScriptDirectory.from_config(cfg)
        heads = script.get_heads()
        if len(heads) != 1:
            return None
        return heads[0]
    except (CommandError, OSError, ValueError, RuntimeError):
        return None


def _check_migrations(db: Session) -> dict[str, str | bool]:
    """Verify the database schema revision matches the single repository Alembic head."""
    expected_head = _get_expected_alembic_head()
    if not expected_head:
        return {"status": "unavailable", "ready": False}
    try:
        rows = db.execute(text("SELECT version_num FROM alembic_version")).fetchall()
    except SQLAlchemyError:
        return {"status": "unavailable", "ready": False}

    revisions = [str(row[0]).strip() for row in rows if row and row[0] is not None]
    if len(revisions) == 1 and revisions[0] == expected_head:
        return {"status": "at_head", "ready": True}
    return {"status": "out_of_date", "ready": False}


def _check_redis(redis_url: str) -> str:
    try:
        from redis.exceptions import RedisError

        client = create_redis_client(
            redis_url,
            socket_connect_timeout=0.3,
            socket_timeout=0.3,
        )
        try:
            client.ping()
            return "connected"
        except (RedisError, OSError, ValueError):
            return "unavailable"
        finally:
            client.close()
    except (ImportError, OSError, ValueError):
        return "unavailable"


@router.get("/health")
def health_check(db: Session = Depends(get_db)):
    settings = get_settings()
    db_status = "connected"
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db_status = "unavailable"

    redis_status = _check_redis(settings.redis_url)
    sandbox_status = check_sandbox_health()
    overall = "ok" if db_status == "connected" else "degraded"
    return success_response(
        {
            "status": overall,
            "service": settings.app_name,
            "environment": settings.environment,
            "database": db_status,
            "redis": redis_status,
            "sandbox": sandbox_status,
        }
    )


@router.get("/health/ready")
def readiness_check(db: Session = Depends(get_db)):
    """Readiness probe requiring database, Alembic head, and Redis availability."""
    settings = get_settings()
    db_status = "connected"
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db_status = "unavailable"

    if db_status == "connected":
        migration_check = _check_migrations(db)
        migration_status = str(migration_check["status"])
        migrations_ready = bool(migration_check["ready"])
    else:
        migration_status = "unavailable"
        migrations_ready = False

    redis_status = _check_redis(settings.redis_url)
    sandbox_status = check_sandbox_health()

    if db_status != "connected" or not migrations_ready or redis_status != "connected":
        return error_response(
            "service_unavailable",
            "Service is not ready.",
            503,
            details={
                "status": "not_ready",
                "database": db_status,
                "migrations": migration_status,
                "redis": redis_status,
                "sandbox": sandbox_status,
            },
        )

    return success_response(
        {
            "status": "ready",
            "service": settings.app_name,
            "environment": settings.environment,
            "database": db_status,
            "migrations": migration_status,
            "redis": redis_status,
            "sandbox": sandbox_status,
        }
    )


@router.get("/health/sandbox")
def sandbox_health_check():
    """Harmless read-only probe verifying isolated container sandbox availability."""
    return success_response(check_sandbox_health())
