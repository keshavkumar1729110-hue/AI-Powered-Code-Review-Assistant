"""Regression tests for Task 2: Frontend and Docker fixes."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def test_next_public_api_url_configured_for_docker_build_and_client() -> None:
    dockerfile = (ROOT / "infrastructure" / "docker" / "Dockerfile.frontend").read_text(
        encoding="utf-8"
    )
    assert "ARG NEXT_PUBLIC_API_URL" in dockerfile
    assert "ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL}" in dockerfile
    assert dockerfile.index("ARG NEXT_PUBLIC_API_URL") < dockerfile.index("RUN npm run build")

    for compose_name in ("docker-compose.yml", "docker-compose.staging.yml"):
        compose = yaml.safe_load((ROOT / compose_name).read_text(encoding="utf-8"))
        frontend_svc = compose["services"]["frontend"]
        assert "NEXT_PUBLIC_API_URL" in frontend_svc["build"]["args"]
        assert "NEXT_PUBLIC_API_URL" in frontend_svc["environment"]

    api_ts = (ROOT / "frontend" / "services" / "api.ts").read_text(encoding="utf-8")
    assert "NEXT_PUBLIC_API_URL" in api_ts
    assert '.replace(/\\/+$/, "")' in api_ts


def test_migrations_separated_from_api_startup() -> None:
    dockerfile_api = (ROOT / "infrastructure" / "docker" / "Dockerfile.api").read_text(
        encoding="utf-8"
    )
    assert "alembic" not in dockerfile_api.splitlines()[-1]
    assert "uvicorn" in dockerfile_api.splitlines()[-1]

    for compose_name in ("docker-compose.yml", "docker-compose.staging.yml"):
        compose = yaml.safe_load((ROOT / compose_name).read_text(encoding="utf-8"))
        services = compose["services"]
        assert "migrate" in services
        assert services["migrate"]["command"] == ["alembic", "upgrade", "head"]
        assert services["migrate"]["restart"] == "no"
        assert (
            services["api"]["depends_on"]["migrate"]["condition"]
            == "service_completed_successfully"
        )
        assert (
            services["worker"]["depends_on"]["migrate"]["condition"]
            == "service_completed_successfully"
        )


def test_worker_dependencies_include_semgrep_and_pip_audit() -> None:
    worker_reqs = (ROOT / "backend" / "requirements-worker.txt").read_text(encoding="utf-8")
    assert "-r requirements.txt" in worker_reqs
    assert "semgrep" in worker_reqs
    assert "pip-audit" in worker_reqs

    dockerfile_worker = (ROOT / "infrastructure" / "docker" / "Dockerfile.worker").read_text(
        encoding="utf-8"
    )
    assert "requirements-worker.txt" in dockerfile_worker


def test_staging_compose_configures_sentinel_sandbox_latest() -> None:
    staging = yaml.safe_load((ROOT / "docker-compose.staging.yml").read_text(encoding="utf-8"))
    services = staging["services"]
    assert "sandbox" in services
    sandbox = services["sandbox"]
    assert sandbox["image"] == "sentinel-sandbox:latest"
    assert sandbox["build"]["dockerfile"] == "infrastructure/docker/Dockerfile.sandbox"
    assert services["worker"]["depends_on"]["sandbox"]["condition"] == "service_completed_successfully"
    assert services["api"]["environment"]["ENVIRONMENT"] == "staging"
    assert services["api"]["environment"]["DEBUG"] == "false"


def test_stale_ui_text_and_duplicate_labels_removed() -> None:
    overview = (ROOT / "frontend" / "dashboard" / "overview-view.tsx").read_text(
        encoding="utf-8"
    )
    assert "arrive in Stage 2" not in overview
    assert "prepare for Stage 2" not in overview
    assert overview.count("Connected Repositories") == 1

    repos = (ROOT / "frontend" / "app" / "repositories" / "page.tsx").read_text(
        encoding="utf-8"
    )
    assert "arrives in Stage 6" not in repos
    assert "(Stage 6)" not in repos
    assert "(Phase 5)" not in repos
    assert repos.count("GitHub Webhook Integration") == 1

    roadmap = (ROOT / "frontend" / "app" / "roadmap" / "page.tsx").read_text(encoding="utf-8")
    assert "Scheduled module" not in roadmap
    assert "Stage 1" not in roadmap


def test_eslint_configuration_present() -> None:
    eslint_cfg = ROOT / "frontend" / "eslint.config.mjs"
    assert eslint_cfg.exists()
    content = eslint_cfg.read_text(encoding="utf-8")
    assert "next/core-web-vitals" in content
    assert "next/typescript" in content


def test_production_dockerfiles_and_bootstrap_hardening() -> None:
    fe_prod = (ROOT / "infrastructure" / "docker" / "Dockerfile.frontend.prod").read_text(
        encoding="utf-8"
    )
    assert "ARG NEXT_PUBLIC_API_URL" in fe_prod
    assert "NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL}" in fe_prod
    assert "tini" in fe_prod
    assert "HEALTHCHECK" in fe_prod

    sandbox_df = (ROOT / "infrastructure" / "docker" / "Dockerfile.sandbox").read_text(
        encoding="utf-8"
    )
    assert "PYTHONPATH=/sandbox" in sandbox_df
    assert "pytest>=9.0.3" in sandbox_df
    assert "8.3.4" not in sandbox_df

    worker_prod = (ROOT / "infrastructure" / "docker" / "Dockerfile.worker.prod").read_text(
        encoding="utf-8"
    )
    assert "SEMGREP_OFFLINE=true" in worker_prod
    assert "p-python.yml" in worker_prod
    assert "docker-cli" in worker_prod

    bootstrap_sql = (ROOT / "infrastructure" / "database" / "prod-bootstrap.sql").read_text(
        encoding="utf-8"
    )
    assert "ALTER FUNCTION public.current_org_id() OWNER TO sentinel_migrator;" in bootstrap_sql
    assert "ALTER FUNCTION public.current_user_id() OWNER TO sentinel_migrator;" in bootstrap_sql
    assert "SECURITY INVOKER" in bootstrap_sql
    assert "SET search_path = pg_catalog, public" in bootstrap_sql
    assert "REVOKE ALL ON FUNCTION public.current_org_id() FROM PUBLIC;" in bootstrap_sql
    assert "REVOKE ALL ON FUNCTION public.current_user_id() FROM PUBLIC;" in bootstrap_sql
