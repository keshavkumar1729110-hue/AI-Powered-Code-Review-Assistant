"""Regression tests for Alembic migration history and ORM schema consistency."""

import importlib
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine

from backend.db import models  # noqa: F401
from backend.db.base import Base

ROOT = Path(__file__).resolve().parents[2]


def test_alembic_single_head_and_clean_roundtrip(tmp_path: Path) -> None:
    cfg = Config(str(ROOT / "alembic.ini"))
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1
    assert heads[0] == "0002_harden_rls_policies"

    db_path = tmp_path / "migration_roundtrip.db"
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")

    command.upgrade(cfg, "head")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.connect() as conn:
            mc = MigrationContext.configure(conn)
            diffs = compare_metadata(mc, Base.metadata)
            structural_diffs = [
                diff
                for diff in diffs
                if not (isinstance(diff, list) and diff and diff[0][0] == "modify_type")
            ]
            assert structural_diffs == [], f"Unexpected schema/migration diffs: {structural_diffs}"
    finally:
        engine.dispose()

    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


def test_rls_migration_covers_all_tenant_tables_in_orm() -> None:
    mig = importlib.import_module("backend.db.migrations.versions.0002_harden_rls_policies")
    orm_tenant_tables = sorted(
        table.name for table in Base.metadata.sorted_tables if "organization_id" in table.c
    )
    assert sorted(mig.ALL_TENANT_TABLES) == orm_tenant_tables
