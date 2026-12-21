"""Database engine, session factory, and PostgreSQL RLS helpers."""

import uuid
from collections.abc import Generator

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from backend.core.config import get_settings


def build_engine(database_url: str | None = None) -> Engine:
    url = database_url or get_settings().database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args=connect_args,
        future=True,
    )


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


@event.listens_for(Session, "after_begin")
def _apply_rls_on_transaction_begin(session: Session, transaction, connection) -> None:
    """Re-apply transaction-local PostgreSQL RLS context on every new transaction."""
    if connection.dialect.name != "postgresql":
        return
    org_id = session.info.get("rls_org_id")
    if org_id:
        connection.execute(
            text("SELECT set_config('app.current_org_id', :org_id, true)"),
            {"org_id": str(org_id)},
        )
    user_id = session.info.get("rls_user_id")
    if user_id:
        connection.execute(
            text("SELECT set_config('app.current_user_id', :user_id, true)"),
            {"user_id": str(user_id)},
        )


def get_db() -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.info.pop("rls_org_id", None)
        db.info.pop("rls_user_id", None)
        db.close()


def set_rls_org_context(db: Session, organization_id: uuid.UUID) -> None:
    """Bind current organization_id for PostgreSQL Row-Level Security."""
    org_str = str(organization_id)
    db.info["rls_org_id"] = org_str
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT set_config('app.current_org_id', :org_id, true)"),
            {"org_id": org_str},
        )


def set_rls_user_context(db: Session, user_id: uuid.UUID) -> None:
    """Bind current user_id for PostgreSQL Row-Level Security on user-owned memberships."""
    user_str = str(user_id)
    db.info["rls_user_id"] = user_str
    bind = db.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        db.execute(
            text("SELECT set_config('app.current_user_id', :user_id, true)"),
            {"user_id": user_str},
        )
