# Sentinel AI — Production Deployment Checklist

**Target Version:** `0.1.0`  
**Execution Rule:** **DO NOT** run this checklist or expose any endpoint publicly until Task 12 cloud provisioning prerequisites in [TASK12_PRODUCTION_INFRASTRUCTURE_PLAN.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/TASK12_PRODUCTION_INFRASTRUCTURE_PLAN.md) are completed and explicit human approval is granted.

---

## Phase 1: Pre-Deployment Blocker & Gate Verification

- [ ] **1.1 Explicit Release & Cloud Provisioning Sign-Off:** Human approval recorded for Task 12 infrastructure provisioning and production cutover.
- [x] **1.2 Local Docker & Sandbox Remediation Blockers Resolved (Verified in [FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md)):**
  - [x] `BUG-01` fixed & verified: Semgrep `p/python` pre-cached in `Dockerfile.worker.prod` (`SEMGREP_OFFLINE=true`), executes in `--network=none`.
  - [x] `BUG-02` fixed & verified: `sandbox-proxy` mTLS + `sentinel-sandbox:0.1.0` verified (`container_isolated=true`, `--network=none`, fail-closed).
  - [x] `BUG-03` fixed & verified: Frontend polls `/api/v1/fixes/{fix_id}/verification-status` when `queued === true`.
  - [x] `BUG-04` fixed & verified: `backend/core/logging.py` `_SENSITIVE_KEYS` & `_URI_CREDS_RE` redact secrets and URI credentials.
  - [x] Dependency CVEs remediated (`pip>=26.2.0`, `mcp>=1.30.0,<2.0`, `wcmatch>=11.2`, `next@16.5.2`) with `0` known CVEs (`pip-audit` & `npm audit`).
- [x] **1.3 CI Quality Gates Green (Verified in Task 11C):**
  - [x] `pytest -q` (`66 passed, 0 failed, 0 skipped`)
  - [x] `ruff check` (`0` errors) and `bandit -r backend engines ai integrations -ll` (`0` High/Critical)
  - [x] `frontend`: `npm run typecheck`, `npm run lint`, and `npm run build` (`NEXT_OUTPUT_STANDALONE=true`) passing
- [ ] **1.4 Target Cloud Infrastructure Provisioned (Task 12):**
  - [ ] Isolated VPC, Managed RDS PostgreSQL 16 (`pgvector`), Managed Redis 7 (TLS + `noeviction`), KMS/Secrets Manager, EFS, S3 backups, and Dedicated `gVisor` Sandbox host provisioned per [TASK12_PRODUCTION_INFRASTRUCTURE_PLAN.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/TASK12_PRODUCTION_INFRASTRUCTURE_PLAN.md).

---

## Phase 2: Secrets, Networking & Data Store Provisioning (Zero Staging Reuse)

- [ ] **2.1 Complete Staging / Production Separation Confirmed:**
  - [ ] Distinct VPC / Docker network, domain (`app.<PROD_DOMAIN>`, `api.<PROD_DOMAIN>`), PostgreSQL database (`sentinel_ai_prod`), Redis instance, and object storage bucket.
  - [ ] Zero staging credentials copied to production (`JWT_SECRET_KEY`, DB passwords, Redis password, `LLM_API_KEY`, `GITHUB_*`).
- [ ] **2.2 Secrets Manager / Vault Provisioned:**
  - [ ] All values from [production.env.example](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/env/production.env.example) stored in Secrets Manager / Vault per [SECRETS_MANAGEMENT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/secrets/SECRETS_MANAGEMENT.md).
  - [ ] `Settings.validate_production_security()` passes against injected production env (prints metadata only, zero secrets).
- [ ] **2.3 PostgreSQL 16 + `pgvector` Bootstrapped:**
  - [ ] TLS (`sslmode=require`) and encryption at rest enabled.
  - [ ] [prod-bootstrap.sql](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/prod-bootstrap.sql) executed; verified `sentinel_app` has `rolsuper = f` and `rolbypassrls = f`.
  - [ ] Automated daily `pg_dump -Fc` + WAL PITR configured and dry-run restore verified via [restore_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/restore_postgres.sh).
- [ ] **2.4 Redis 7 Hardened:**
  - [ ] TLS (`rediss://`) + `requirepass` active; `appendonly yes` + `maxmemory-policy noeviction` verified.
  - [ ] Port `6379` reachable only on internal network (`sentinel_prod_internal`).
- [ ] **2.5 TLS & Edge Ingress Configured:**
  - [ ] Valid TLS 1.2/1.3 certificates mounted for `app` and `api` domains.
  - [ ] [sentinel.prod.conf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/nginx/sentinel.prod.conf) syntax validated (`nginx -t`), `client_max_body_size 60m` active, `/docs`, `/redoc`, `/openapi.json` blocked externally.
- [ ] **2.6 Monitoring, Logging & Alerting Active:**
  - [ ] Log shipper tailing JSON container logs (`X-Request-ID` correlation verified).
  - [ ] Prometheus scraping exporters with [alert_rules.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/alert_rules.yml) routed to on-call.
  - [ ] Sentry DSN (optional/recommended) tested with scrubbed PII.

---

## Phase 3: Controlled Cutover

- [ ] **3.1 Build & Push Pinned Release Images** (`<RELEASE_TAG>`, never `:latest`) for `api`, `worker`, `frontend`, and `sandbox`.
- [ ] **3.2 Pre-Migration Snapshot:** Run [backup_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/backup_postgres.sh) and confirm `pg_restore --list` succeeds.
- [ ] **3.3 Run Alembic Migrations (`migrate` one-shot job):**
  - [ ] `docker compose -f docker-compose.prod.yml run --rm migrate alembic upgrade head`
  - [ ] Confirm `alembic current` matches single expected head.
- [ ] **3.4 Start Internal Services (`postgres`, `redis`, `worker`, `api`, `frontend`)** and confirm container healthchecks pass before binding public ingress.
- [ ] **3.5 Enable Edge Reverse Proxy (`reverse-proxy`)** and switch DNS / load balancer target only after internal health probes are green.

---

## Phase 4: Post-Deploy Verification & Rollback Readiness

- [ ] **4.1 Health & Auth Checks:**
  - [ ] `GET https://api.<DOMAIN>/api/v1/health` -> `200 OK` (`environment: "production"`, `database: "connected"`, `redis: "connected"`).
  - [ ] Unauthenticated `GET https://api.<DOMAIN>/api/v1/reviews` -> `401 Unauthorized`.
  - [ ] `GET https://app.<DOMAIN>/` and `/login` -> `200 OK`, TLS cert valid, HSTS/security headers present.
- [ ] **4.2 Worker & Sandbox Verification:**
  - [ ] `celery -A backend.reviews.celery_app:celery_app inspect ping` -> `pong`.
  - [ ] Canary organization synthetic upload review completes cleanly with `container_isolated=true` on fix verification.
- [ ] **4.3 Rollback Package Ready:** Previous release tag `<PREVIOUS_TAG>` and pre-deploy dump path recorded; rollback command rehearsed per [MIGRATION_AND_ROLLBACK.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/MIGRATION_AND_ROLLBACK.md).
