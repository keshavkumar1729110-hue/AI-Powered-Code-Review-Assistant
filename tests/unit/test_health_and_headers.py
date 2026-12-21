"""Unit tests for readiness migration checks, secret sanitization, and RBAC rank/guards."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.routing import APIRoute
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from backend.api import health as health_module
from backend.authentication.dependencies import ROLE_RANK, require_org_role
from backend.db.models import OrgRole
from backend.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_expected_alembic_head_matches_single_repository_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    health_module._get_expected_alembic_head.cache_clear()
    try:
        # Must resolve relative to module path even from an arbitrary working directory.
        monkeypatch.chdir(tmp_path)
        head = health_module._get_expected_alembic_head()
        cfg = Config(str(REPO_ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "db" / "migrations"))
        script_heads = ScriptDirectory.from_config(cfg).get_heads()
        assert len(script_heads) == 1
        assert head == "0002_harden_rls_policies"
        assert head == script_heads[0]
    finally:
        health_module._get_expected_alembic_head.cache_clear()


def test_expected_alembic_head_returns_none_when_missing_or_ambiguous(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    health_module._get_expected_alembic_head.cache_clear()
    try:
        monkeypatch.setattr(health_module, "_ALEMBIC_INI_PATH", tmp_path / "missing.ini")
        assert health_module._get_expected_alembic_head() is None
    finally:
        health_module._get_expected_alembic_head.cache_clear()

    class _MultiHeadScript:
        def get_heads(self) -> list[str]:
            return ["head_a", "head_b"]

    health_module._get_expected_alembic_head.cache_clear()
    try:
        monkeypatch.setattr(
            health_module.ScriptDirectory,
            "from_config",
            staticmethod(lambda _cfg: _MultiHeadScript()),
        )
        assert health_module._get_expected_alembic_head() is None
    finally:
        health_module._get_expected_alembic_head.cache_clear()


def test_check_migrations_reports_at_head_and_out_of_date(db_session: Session) -> None:
    health_module._get_expected_alembic_head.cache_clear()
    assert health_module._check_migrations(db_session) == {"status": "at_head", "ready": True}

    db_session.execute(
        text("UPDATE alembic_version SET version_num = :rev"),
        {"rev": "0001_initial_schema"},
    )
    db_session.commit()
    assert health_module._check_migrations(db_session) == {"status": "out_of_date", "ready": False}

    db_session.execute(text("DELETE FROM alembic_version"))
    db_session.commit()
    assert health_module._check_migrations(db_session) == {"status": "out_of_date", "ready": False}


def test_check_migrations_handles_missing_table_and_sanitizes_db_errors(tmp_path: Path) -> None:
    health_module._get_expected_alembic_head.cache_clear()
    empty_db = tmp_path / "unmigrated.db"
    engine = create_engine(f"sqlite:///{empty_db.as_posix()}", future=True)
    SessionLocal = sessionmaker(bind=engine)
    try:
        with SessionLocal() as session:
            assert health_module._check_migrations(session) == {
                "status": "unavailable",
                "ready": False,
            }
    finally:
        engine.dispose()

    fake_secret = "postgresql://user:super-secret-password@db.internal:5432/sentinel"

    class _FailingSession:
        def execute(self, *_args, **_kwargs):
            raise OperationalError("SELECT version_num", {}, Exception(fake_secret))

    result = health_module._check_migrations(_FailingSession())  # type: ignore[arg-type]
    assert result == {"status": "unavailable", "ready": False}
    assert fake_secret not in str(result)
    assert "super-secret-password" not in str(result)


def test_check_migrations_at_head_with_temp_alembic_upgrade(tmp_path: Path) -> None:
    db_file = tmp_path / "fresh.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")

    engine = create_engine(db_url, future=True)
    SessionLocal = sessionmaker(bind=engine)
    try:
        with SessionLocal() as session:
            assert health_module._check_migrations(session) == {
                "status": "at_head",
                "ready": True,
            }
    finally:
        engine.dispose()


def test_role_rank_strict_monotonic_ordering() -> None:
    assert (
        ROLE_RANK[OrgRole.VIEWER]
        < ROLE_RANK[OrgRole.MEMBER]
        < ROLE_RANK[OrgRole.REVIEWER]
        < ROLE_RANK[OrgRole.ADMIN]
        < ROLE_RANK[OrgRole.OWNER]
    )


def test_require_org_role_viewer_allows_all_roles() -> None:
    checker = require_org_role(OrgRole.VIEWER)

    class _DummyCtx:
        def __init__(self, role: OrgRole) -> None:
            self.role = role

    for role in OrgRole:
        ctx = _DummyCtx(role)
        assert checker(ctx=ctx) is ctx  # type: ignore[arg-type]


def test_static_router_guard_for_org_scoped_get_endpoints() -> None:
    app = create_app()
    expected_viewer_get_paths = {
        "/api/v1/analytics/overview",
        "/api/v1/organizations/current/members",
        "/api/v1/findings",
        "/api/v1/findings/{finding_id}",
        "/api/v1/fixes",
        "/api/v1/fixes/{fix_id}/verification-status",
        "/api/v1/repositories",
        "/api/v1/reviews",
        "/api/v1/reviews/{review_id}",
        "/api/v1/reviews/{review_id}/export",
        "/api/v1/rules",
        "/api/v1/learnings",
        "/api/v1/reviews/{review_id}/visualizer",
        "/api/v1/reviews/{review_id}/files",
    }
    admin_only_get_paths = {"/api/v1/organizations/current/audit-logs"}

    observed_viewer: set[str] = set()
    observed_admin: set[str] = set()

    def _iter_effective_routes(routes):
        for route in routes:
            if isinstance(route, APIRoute):
                yield route.path, route.methods or set(), route.dependant
            elif hasattr(route, "effective_route_contexts"):
                for ctx in route.effective_route_contexts():
                    yield ctx.path, ctx.methods or set(), ctx.dependant

    for path, methods, dependant in _iter_effective_routes(app.routes):
        if "GET" not in methods:
            continue
        for dep in dependant.dependencies:
            call = dep.call
            if call is None or call.__qualname__ != "require_org_role.<locals>._checker":
                continue
            min_role = call.__closure__[0].cell_contents if call.__closure__ else None
            if path in admin_only_get_paths:
                assert min_role == OrgRole.ADMIN, f"{path} must remain ADMIN"
                observed_admin.add(path)
            else:
                assert min_role == OrgRole.VIEWER, (
                    f"{path} expected VIEWER for read-only GET, got {min_role}"
                )
                observed_viewer.add(path)

    assert observed_viewer == expected_viewer_get_paths
    assert observed_admin == admin_only_get_paths
