"""Harden PostgreSQL Row-Level Security policies (fail-closed + FORCE RLS).

Revision ID: 0002_harden_rls_policies
Revises: 0001_initial_schema
Create Date: 2026-12-15
"""

from alembic import op

revision = "0002_harden_rls_policies"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None

STRICT_ORG_TABLES = [
    "repositories",
    "pull_requests",
    "commits",
    "changed_files",
    "reviews",
    "findings",
    "evidence",
    "suggested_fixes",
    "test_runs",
    "review_rules",
    "learnings",
    "feedback",
    "audit_logs",
]

ALL_TENANT_TABLES = ["memberships", *STRICT_ORG_TABLES]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.current_org_id() RETURNS uuid
        LANGUAGE plpgsql
        STABLE
        SECURITY INVOKER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            org_setting text;
        BEGIN
            org_setting := current_setting('app.current_org_id', true);
            IF org_setting IS NULL OR btrim(org_setting) = '' THEN
                RETURN NULL;
            END IF;
            RETURN org_setting::uuid;
        EXCEPTION WHEN invalid_text_representation THEN
            RETURN NULL;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.current_user_id() RETURNS uuid
        LANGUAGE plpgsql
        STABLE
        SECURITY INVOKER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            user_setting text;
        BEGIN
            user_setting := current_setting('app.current_user_id', true);
            IF user_setting IS NULL OR btrim(user_setting) = '' THEN
                RETURN NULL;
            END IF;
            RETURN user_setting::uuid;
        EXCEPTION WHEN invalid_text_representation THEN
            RETURN NULL;
        END;
        $$;
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.resolve_github_repository_org(p_full_name text)
        RETURNS uuid
        LANGUAGE plpgsql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
        DECLARE
            v_org_id uuid;
        BEGIN
            SELECT organization_id INTO v_org_id
            FROM public.repositories
            WHERE provider = 'github'
              AND full_name = p_full_name
              AND is_active = true
            LIMIT 1;
            RETURN v_org_id;
        END;
        $$;
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
            REVOKE ALL ON FUNCTION public.current_org_id() FROM PUBLIC;
            REVOKE ALL ON FUNCTION public.current_user_id() FROM PUBLIC;
            REVOKE ALL ON FUNCTION public.resolve_github_repository_org(text) FROM PUBLIC;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sentinel_app') THEN
                GRANT EXECUTE ON FUNCTION public.current_org_id() TO sentinel_app;
                GRANT EXECUTE ON FUNCTION public.current_user_id() TO sentinel_app;
                GRANT EXECUTE ON FUNCTION public.resolve_github_repository_org(text) TO sentinel_app;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sentinel_migrator') THEN
                GRANT EXECUTE ON FUNCTION public.current_org_id() TO sentinel_migrator;
                GRANT EXECUTE ON FUNCTION public.current_user_id() TO sentinel_migrator;
                GRANT EXECUTE ON FUNCTION public.resolve_github_repository_org(text) TO sentinel_migrator;
            END IF;
        END
        $$;
        """
    )

    # Memberships: fail-closed unless current_org_id() matches OR authenticated current_user_id() matches
    op.execute("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memberships FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS org_isolation_memberships ON memberships")
    op.execute(
        """
        CREATE POLICY org_isolation_memberships ON memberships
        USING (
            (current_org_id() IS NOT NULL AND organization_id = current_org_id())
            OR (current_user_id() IS NOT NULL AND user_id = current_user_id())
        )
        WITH CHECK (
            current_org_id() IS NOT NULL AND organization_id = current_org_id()
        )
        """
    )

    # All other tenant tables: strictly fail-closed on current_org_id()
    for table in STRICT_ORG_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS org_isolation_{table} ON {table}")
        op.execute(
            f"""
            CREATE POLICY org_isolation_{table} ON {table}
            USING (current_org_id() IS NOT NULL AND organization_id = current_org_id())
            WITH CHECK (current_org_id() IS NOT NULL AND organization_id = current_org_id())
            """
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    for table in ALL_TENANT_TABLES:
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"DROP POLICY IF EXISTS org_isolation_{table} ON {table}")
        op.execute(
            f"""
            CREATE POLICY org_isolation_{table} ON {table}
            USING (current_org_id() IS NULL OR organization_id = current_org_id())
            WITH CHECK (current_org_id() IS NULL OR organization_id = current_org_id())
            """
        )

    op.execute("DROP FUNCTION IF EXISTS resolve_github_repository_org(text)")
    op.execute("DROP FUNCTION IF EXISTS current_user_id()")
