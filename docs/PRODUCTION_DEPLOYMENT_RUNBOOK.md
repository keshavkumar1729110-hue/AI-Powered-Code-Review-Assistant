# Sentinel AI — Production Deployment & Recovery Runbook

**Document Version:** 1.0  
**Target Release:** `0.1.0`  
**Last Validated:** 2026-12-16 (Staging validation baseline)  

> **Deployment Gate:** Do **not** execute production deployment without explicit human sign-off on [RELEASE_READINESS_REPORT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/RELEASE_READINESS_REPORT.md) and completion of all mandatory pre-deployment prerequisites below.

---

## 1. Production Architecture Overview

Sentinel AI runs as a multi-service containerized stack defined in [docker-compose.staging.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docker-compose.staging.yml) (staging reference):

| Service | Image / Dockerfile | Role | Network / Ports |
| :--- | :--- | :--- | :--- |
| `postgres` | `pgvector/pgvector:pg16` | Primary relational store + `pgvector` embeddings + Row-Level Security (RLS) | Internal `5432` (never publicly exposed) |
| `redis` | `redis:7-alpine` (`--appendonly yes`) | Celery broker (`db 0`), Celery result backend (`db 1`), JWT revocation store, rate limiter, analysis cache, webhook replay cache | Internal `6379` (require `AUTH` + TLS in production) |
| `migrate` | [Dockerfile.api](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.api) | One-shot Alembic migration runner (`alembic upgrade head`) | Exits `0` before `api` / `worker` start |
| `api` | [Dockerfile.api](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.api) | FastAPI HTTP API (`uvicorn backend.main:app`) | Internal `8000` behind TLS reverse proxy / LB |
| `worker` | [Dockerfile.worker](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.worker) | Celery worker (`celery -A backend.reviews.celery_app:celery_app worker`) | No inbound ports; outbound HTTPS only if LLM/GitHub enabled |
| `sandbox` | [Dockerfile.sandbox](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.sandbox) | Ephemeral `pytest` verification runner (`--network=none --read-only --cap-drop=ALL`) | Zero network (`network_mode: none`) |
| `frontend` | [Dockerfile.frontend](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.frontend) | Next.js 15 App Router production server | Internal `3000` behind TLS reverse proxy / LB |

---

## 2. Infrastructure & Resource Requirements (Minimum Production Baseline)

- **Compute (API + Frontend + Workers):**
  - `api`: 2+ stateless replicas, 1 vCPU / 1 GiB RAM each (uvicorn behind TLS ingress with `--proxy-headers`).
  - `worker`: 2+ replicas, 2 vCPU / 2–4 GiB RAM each (concurrent Bandit, Ruff, Semgrep, Tree-sitter, AST, and subprocess/sandbox tasks).
  - `frontend`: 2 replicas, 0.5–1 vCPU / 512 MiB–1 GiB RAM each.
  - `sandbox`: Dedicated isolated runner host / Docker socket proxy / gVisor (`runsc`) or Firecracker microVM runtime (256 MiB RAM, 1 vCPU, 64 PIDs, 15s timeout per execution).
- **Data Stores:**
  - **PostgreSQL 16 + `pgvector`:** Managed RDS/Cloud SQL or HA Postgres with AES-256 disk encryption, automated daily snapshots + WAL Point-in-Time Recovery (PITR), and `pgcrypto` + `vector` extensions enabled.
  - **Redis 7:** Persistent AOF enabled, password authentication (`requirepass`), TLS in transit, `maxmemory-policy noeviction` for Celery broker DBs.
  - **Storage (`/app/storage`):** Encrypted shared persistent volume (NFS/EFS or S3-backed gateway) accessible by both `api` (upload/webhook snapshot writer) and `worker` (review & fix-verification reader).
- **Ingress & TLS:**
  - HTTPS (TLS 1.2/1.3) termination at reverse proxy/load balancer.
  - Proxy `max_body_size >= 60m` (matching `MAX_UPLOAD_MB=50` plus multipart overhead).
  - Forward `X-Forwarded-For`, `X-Forwarded-Proto`, and `X-Request-ID` headers.

---

## 3. Secrets & Environment Configuration Checklist

Store all production secrets in a KMS/Vault/Secrets Manager (never commit `.env` files to source control). Verify with `Settings().validate_production_security()` before starting services:

| Variable | Production Requirement |
| :--- | :--- |
| `ENVIRONMENT` | `production` |
| `DEBUG` | `false` (enforced by startup validator) |
| `LOG_LEVEL` | `INFO` (or `WARNING`) |
| `CORS_ORIGINS` | Exact production HTTPS frontend origin(s), e.g. `https://sentinel.example.com` (never `*`) |
| `NEXT_PUBLIC_API_URL` | Baked into `frontend` Docker build arg (`https://api.sentinel.example.com/api/v1`) |
| `DATABASE_URL` | `postgresql+psycopg://<app_user>:<strong_password>@<pg_host>:5432/sentinel_ai?sslmode=require` — **`<app_user>` MUST have `NOSUPERUSER NOBYPASSRLS`** |
| `MIGRATION_DATABASE_URL` | Separate privileged migration/DDL role used **only** by the `migrate` job |
| `REDIS_URL` / `CELERY_BROKER_URL` / `CELERY_RESULT_BACKEND` | Authenticated TLS Redis URIs (`rediss://:...`) |
| `JWT_SECRET_KEY` | Random cryptographic secret `>= 64` characters, unique from staging |
| `LLM_PROVIDER` / `LLM_API_KEY` | Set `gemini`, `openai`, or `anthropic` + valid API key (or leave `LLM_API_KEY` empty for deterministic-only mode) |
| `GITHUB_WEBHOOK_SECRET` / `GITHUB_TOKEN` | Required if GitHub PR webhook ingestion & review publishing are enabled |
| `HOME` (worker container) | Must point to a writable directory (e.g., `/tmp` or `/home/sentinel`) so Semgrep CLI can initialize `.semgrep/` |

---

## 4. Database Role & RLS Setup (One-Time Production Bootstrap)

1. Run [init.sql](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/init.sql) as DB admin to install `pgcrypto`, `vector`, and helper functions (`current_org_id()`, `current_user_id()`).
2. Create a non-superuser application role so PostgreSQL `FORCE ROW LEVEL SECURITY` cannot be bypassed:
   ```sql
   CREATE ROLE sentinel_app LOGIN PASSWORD '<strong-app-password>' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
   GRANT USAGE ON SCHEMA public TO sentinel_app;
   GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO sentinel_app;
   ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO sentinel_app;
   ```
3. Keep schema migrations (`alembic upgrade head`) under a dedicated `sentinel_migrator` role that owns the tables, separate from `sentinel_app`.

---

## 5. Pre-Deployment Verification Gates

Before promoting a release image tag `<RELEASE_TAG>` to production:

1. **Tag & Archive Current Production State:**
   - Record current running image digests (`api`, `worker`, `frontend`, `sandbox`) and current Alembic revision (`alembic current`).
   - Take a verified pre-deploy database snapshot:
     ```bash
     pg_dump -h "$PG_HOST" -U "$MIGRATOR_USER" -d sentinel_ai -Fc -f "predeploy_$(date -u +%Y%m%dT%H%M%SZ).dump"
     pg_restore -l predeploy_*.dump > /dev/null
     ```
2. **Validate Secrets & Config:**
   - Run `python -c "from backend.core.config import get_settings; get_settings()"` against production config (must pass `validate_production_security()`).
3. **Verify Release Artifacts:**
   - Confirm CI passed: `pytest -v` (58/58), `ruff check`, `bandit -ll`, `npm run typecheck`, `npm run lint`, `npm run build`, and dependency vulnerability gates (`pip-audit`, `npm audit`).

---

## 6. Production Deployment Steps (Controlled Rollout)

1. **Pull / Build Pinned Images** using immutable digest/tag `<RELEASE_TAG>` (never `:latest` in production).
2. **Run Database Migrations First (Dedicated Job):**
   ```bash
   docker compose -f docker-compose.prod.yml run --rm migrate alembic upgrade head
   docker compose -f docker-compose.prod.yml run --rm migrate alembic current
   ```
   Confirm output shows the expected single head revision (`0002_harden_rls_policies` or newer).
3. **Roll Out Backend Workers & API:**
   - Gracefully drain/restart `worker` instances (allowing in-flight Celery tasks to finish with `SIGTERM`, `task_acks_late=True` re-queues unacknowledged tasks).
   - Start/update `api` instances with `--proxy-headers` enabled and wait for `/api/v1/health` to return HTTP `200` with `"status": "ok"`, `"database": "connected"`, `"redis": "connected"`.
4. **Roll Out Frontend:**
   - Deploy `frontend` built with production `NEXT_PUBLIC_API_URL`.
   - Verify HTTP `200` on `/`, `/login`, `/reviews`, `/analytics`.
5. **Post-Deploy Smoke Validation:**
   - `GET /api/v1/health` -> `200 OK`, `"environment": "production"`, `"database": "connected"`, `"redis": "connected"`.
   - Unauthenticated `GET /api/v1/reviews` -> `401 Unauthorized` (uniform `{data, meta, error}` JSON envelope).
   - Celery ping: `celery -A backend.reviews.celery_app:celery_app inspect ping` -> `OK pong`.
   - Synthetic upload review smoke test in a dedicated canary/test organization; verify `COMPLETED` status and clean audit log entry; delete canary test artifacts if required.

---

## 7. Backup, Recovery & Rollback Plan

### 7.1 Automated Backup & Recovery Policy
- **PostgreSQL:** Daily full logical `pg_dump -Fc` + continuous WAL archiving (PITR), encrypted at rest, replicated offsite, 30-day retention. Test restore (`pg_restore`) monthly into an isolated recovery DB.
- **Redis:** AOF persistence (`appendonly yes`); treat Redis as recoverable state (rate-limit/cache/replay windows expire within 24h; active JWT revocations should be preserved or short-lived access token TTL `<= 30m` limits exposure).
- **Object/Snapshot Storage (`/app/storage`):** Daily encrypted volume snapshots synchronized with DB backups.

### 7.2 Immediate Rollback Procedure (Application / Image Regression)
1. **Halt New Traffic / Workers (if severe):** Scale `api` ingress or put maintenance page if data corruption is occurring; stop `worker` intake (`celery control cancel_consumer`).
2. **Revert Containers to Previous Known-Good `<PREVIOUS_TAG>`:**
   - Redeploy `<PREVIOUS_TAG>` images for `api`, `worker`, and `frontend`.
3. **Database Schema Compatibility Check:**
   - **Backward-compatible migration (preferred):** Leave schema at head if `<PREVIOUS_TAG>` works cleanly with it.
   - **Incompatible schema change:** Drain `api` and `worker` first, then execute `alembic downgrade <PREVIOUS_REV>` (verified round-trip via `test_alembic_single_head_and_clean_roundtrip`).
   - **Data corruption / failed migration:** Restore from the pre-deploy `pg_dump -Fc` snapshot (`pg_restore --clean --if-exists -d sentinel_ai predeploy_*.dump`).
4. **Verify Health & Smoke Checks:**
   - Confirm `/api/v1/health` is `ok`, `celery inspect ping` responds `pong`, and login + review list endpoints succeed.
5. **Incident Post-Mortem:** Capture structured JSON logs (correlated by `X-Request-ID`) and `audit_logs` records before rotating any ephemeral containers.
