"""Initial Sentinel AI schema (16 core entities + PostgreSQL RLS policies).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op

from backend.db.base import GUID, EmbeddingVector, JSONType

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

TENANT_TABLES = [
    "memberships",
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


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    if is_pg:
        op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')
        op.execute('CREATE EXTENSION IF NOT EXISTS "vector"')
        op.execute(
            """
            CREATE OR REPLACE FUNCTION current_org_id() RETURNS uuid AS $$
            DECLARE
                org_setting text;
            BEGIN
                org_setting := current_setting('app.current_org_id', true);
                IF org_setting IS NULL OR org_setting = '' THEN
                    RETURN NULL;
                END IF;
                RETURN org_setting::uuid;
            END;
            $$ LANGUAGE plpgsql STABLE;
            """
        )

    op.create_table(
        "users",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("password_hash", sa.String(512), nullable=True),
        sa.Column("avatar_url", sa.String(512), nullable=True),
        sa.Column("oauth_provider", sa.String(64), nullable=True),
        sa.Column("oauth_sub", sa.String(255), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_users_email", "users", ["email"])

    op.create_table(
        "organizations",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(120), nullable=False, unique=True),
        sa.Column("plan_tier", sa.String(50), nullable=False, server_default="free"),
        sa.Column("retention_days", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("vector_indexing_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_orgs_slug", "organizations", ["slug"])

    op.create_table(
        "memberships",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("user_id", GUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(32), nullable=False, server_default="member"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "organization_id", name="uq_memberships_user_org"),
    )
    op.create_index("idx_memberships_org_user", "memberships", ["organization_id", "user_id"])

    op.create_table(
        "repositories",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(32), nullable=False, server_default="upload"),
        sa.Column("external_id", sa.String(255), nullable=True),
        sa.Column("full_name", sa.String(300), nullable=False),
        sa.Column("default_branch", sa.String(120), nullable=False, server_default="main"),
        sa.Column("primary_language", sa.String(64), nullable=False, server_default="python"),
        sa.Column("installation_id", sa.String(128), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "provider", "full_name", name="uq_repos_org_provider_name"),
    )
    op.create_index("idx_repos_org", "repositories", ["organization_id"])

    op.create_table(
        "pull_requests",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column(
            "repository_id",
            GUID(),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("pr_number", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("author_handle", sa.String(120), nullable=False),
        sa.Column("source_branch", sa.String(200), nullable=False),
        sa.Column("target_branch", sa.String(200), nullable=False),
        sa.Column("head_sha", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("repository_id", "pr_number", name="uq_pr_repo_number"),
    )

    op.create_table(
        "commits",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column(
            "repository_id",
            GUID(),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "pull_request_id",
            GUID(),
            sa.ForeignKey("pull_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sha", sa.String(64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("author_name", sa.String(200), nullable=False),
        sa.Column("author_email", sa.String(320), nullable=False),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("repository_id", "sha", name="uq_commit_repo_sha"),
    )

    op.create_table(
        "reviews",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "repository_id",
            GUID(),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "pull_request_id",
            GUID(),
            sa.ForeignKey("pull_requests.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "triggered_by_user_id",
            GUID(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("source_type", sa.String(32), nullable=False, server_default="upload"),
        sa.Column("status", sa.String(32), nullable=False, server_default="queued"),
        sa.Column("quality_score", sa.Float(), nullable=True),
        sa.Column("token_usage", JSONType, nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("idx_reviews_org_status", "reviews", ["organization_id", "status"])
    op.create_index("idx_reviews_repo_created", "reviews", ["repository_id", "started_at"])

    op.create_table(
        "changed_files",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("commit_id", GUID(), sa.ForeignKey("commits.id", ondelete="SET NULL"), nullable=True),
        sa.Column("review_id", GUID(), sa.ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("file_path", sa.String(1024), nullable=False),
        sa.Column("change_type", sa.String(32), nullable=False, server_default="added"),
        sa.Column("language", sa.String(64), nullable=False, server_default="python"),
        sa.Column("additions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deletions", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("patch_hash", sa.String(128), nullable=False),
    )
    op.create_index("idx_changed_files_review", "changed_files", ["review_id"])

    op.create_table(
        "findings",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("review_id", GUID(), sa.ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "repository_id",
            GUID(),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code", sa.String(32), nullable=False),
        sa.Column("engine_name", sa.String(100), nullable=False),
        sa.Column("category", sa.String(100), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("impact", sa.Text(), nullable=False),
        sa.Column("file_path", sa.String(1024), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("severity", sa.String(32), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("verification_status", sa.String(32), nullable=False, server_default="detected"),
        sa.Column("cwe_id", sa.String(32), nullable=True),
        sa.Column("owasp_category", sa.String(100), nullable=True),
        sa.Column("fingerprint_hash", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_findings_review_sev", "findings", ["review_id", "severity"])
    op.create_index("idx_findings_fingerprint", "findings", ["fingerprint_hash"])
    op.create_index("idx_findings_org_status", "findings", ["organization_id", "status"])

    op.create_table(
        "evidence",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("finding_id", GUID(), sa.ForeignKey("findings.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("code_snippet", sa.Text(), nullable=True),
        sa.Column("metadata_json", JSONType, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_evidence_finding", "evidence", ["finding_id"])

    op.create_table(
        "suggested_fixes",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("finding_id", GUID(), sa.ForeignKey("findings.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("diff_patch", sa.Text(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("generated_test_code", sa.Text(), nullable=True),
        sa.Column("verification_status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column(
            "approved_by_user_id",
            GUID(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_fixes_finding", "suggested_fixes", ["finding_id"])

    op.create_table(
        "test_runs",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column(
            "suggested_fix_id",
            GUID(),
            sa.ForeignKey("suggested_fixes.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("review_id", GUID(), sa.ForeignKey("reviews.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("run_type", sa.String(32), nullable=False),
        sa.Column("runner_image", sa.String(200), nullable=False),
        sa.Column("exit_code", sa.Integer(), nullable=False),
        sa.Column("passed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stdout_excerpt", sa.Text(), nullable=True),
        sa.Column("stderr_excerpt", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_test_runs_fix", "test_runs", ["suggested_fix_id"])
    op.create_index("idx_test_runs_review", "test_runs", ["review_id"])

    op.create_table(
        "review_rules",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "repository_id",
            GUID(),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("rule_type", sa.String(64), nullable=False),
        sa.Column("rule_payload", JSONType, nullable=False),
        sa.Column("severity_override", sa.String(32), nullable=True),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_rules_org_repo", "review_rules", ["organization_id", "repository_id"])

    op.create_table(
        "feedback",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("finding_id", GUID(), sa.ForeignKey("findings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", GUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_feedback_finding", "feedback", ["finding_id"])
    op.create_index("idx_feedback_org", "feedback", ["organization_id"])

    op.create_table(
        "learnings",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "repository_id",
            GUID(),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column(
            "source_feedback_id",
            GUID(),
            sa.ForeignKey("feedback.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("pattern_summary", sa.Text(), nullable=False),
        sa.Column("rule_guidance", sa.Text(), nullable=False),
        sa.Column("scope", sa.String(32), nullable=False, server_default="repo"),
        sa.Column("embedding", EmbeddingVector(1536), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_learnings_repo", "learnings", ["repository_id"])

    op.create_table(
        "audit_logs",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column(
            "organization_id",
            GUID(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id",
            GUID(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action", sa.String(120), nullable=False),
        sa.Column("resource_type", sa.String(100), nullable=False),
        sa.Column("resource_id", sa.String(120), nullable=False),
        sa.Column("ip_address", sa.String(64), nullable=True),
        sa.Column("user_agent", sa.String(512), nullable=True),
        sa.Column("details_json", JSONType, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("idx_audit_org_created", "audit_logs", ["organization_id", "created_at"])

    if is_pg:
        op.execute(
            "CREATE INDEX idx_learnings_embedding_hnsw ON learnings USING hnsw (embedding vector_cosine_ops)"
        )
        for table in TENANT_TABLES:
            op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
            op.execute(
                f"""
                CREATE POLICY org_isolation_{table} ON {table}
                USING (current_org_id() IS NULL OR organization_id = current_org_id())
                WITH CHECK (current_org_id() IS NULL OR organization_id = current_org_id())
                """
            )


def downgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        for table in TENANT_TABLES:
            op.execute(f"DROP POLICY IF EXISTS org_isolation_{table} ON {table}")

    for table in [
        "audit_logs",
        "learnings",
        "feedback",
        "review_rules",
        "test_runs",
        "suggested_fixes",
        "evidence",
        "findings",
        "changed_files",
        "reviews",
        "commits",
        "pull_requests",
        "repositories",
        "memberships",
        "organizations",
        "users",
    ]:
        op.drop_table(table)
