# Sentinel AI — Production Infrastructure Preparation Report

**Date:** 2026-12-16  
**Target Release:** `0.1.0`  
**Phase:** Task 10 — Infrastructure Preparation Only (No Public Deployment Executed)  
**Overall Readiness Status:** **INFRASTRUCTURE TEMPLATES PREPARED — PRODUCTION CUTOVER BLOCKED (NO-GO UNTIL PREREQUISITES & CODE BLOCKERS ARE RESOLVED)**

> **Strict Compliance Statement:** No production servers, cloud resources, DNS records, containers, or public endpoints were provisioned, deployed, or exposed during this preparation. Staging and production configurations remain strictly separated, no staging secrets were reused, and no real credentials were generated or committed.

---

## 1. Architecture Overview

Sentinel AI uses a multi-tier containerized service architecture split across an **Edge Ingress Zone**, an **Application Tier**, an **Async Processing & Isolated Sandbox Tier**, and a **Private Data & Persistence Tier**:

```text
[Internet / GitHub Webhooks]
           │  HTTPS (TLS 1.2/1.3)
           ▼
┌──────────────────────────────────────────────────────────┐
│ Edge Zone (reverse-proxy: Nginx TLS Termination)         │
│  - app.<DOMAIN>  ──▶ Next.js 15 Standalone (:3000)       │
│  - api.<DOMAIN>  ──▶ FastAPI / Uvicorn (:8000)           │
└──────────────────────────┬───────────────────────────────┘
                           │ sentinel_prod_edge
          ┌────────────────┴────────────────┐
          ▼                                 ▼
┌───────────────────┐             ┌───────────────────┐
│ frontend          │             │ api (2+ replicas) │
│ Next.js 15 Prod   │             │ FastAPI + Uvicorn │
└───────────────────┘             └─────────┬─────────┘
                                            │ sentinel_prod_internal (internal: true)
              ┌─────────────────────────────┼─────────────────────────────┐
              ▼                             ▼                             ▼
┌───────────────────────┐     ┌─────────────────────────┐     ┌───────────────────────┐
│ postgres              │     │ redis                   │     │ worker (2+ replicas)  │
│ PG 16 + pgvector + RLS│     │ Redis 7.4 TLS + AOF     │     │ Celery + Static/AI    │
│ (sentinel_app role)   │     │ (noeviction)            │     │ Engines               │
└───────────────────────┘     └─────────────────────────┘     └───────────┬───────────┘
                                                                          │ Isolated Runtime
                                                                          ▼
                                                              ┌───────────────────────┐
                                                              │ sandbox               │
                                                              │ --network=none        │
                                                              │ --read-only           │
                                                              │ --cap-drop=ALL        │
                                                              └───────────────────────┘
```

### Network Segmentation
- **`sentinel_prod_edge`:** Connects `reverse-proxy`, `frontend`, and `api` only.
- **`sentinel_prod_internal` (`internal: true`):** Isolates `postgres`, `redis`, `migrate`, `api`, and `worker` with zero direct external internet ingress and zero host port bindings.
- **`sandbox` (`network_mode: none`):** Ephemeral `pytest` execution container with zero network interfaces, read-only root filesystem, dropped Linux capabilities, and zero access to application secrets.

---

## 2. Required Services

| Service | Image / Build Artifact | Role & Responsibilities | Exposure |
| :--- | :--- | :--- | :--- |
| **`reverse-proxy`** | `nginx:1.27-alpine` ([sentinel.prod.conf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/nginx/sentinel.prod.conf)) | TLS 1.2/1.3 termination, security headers, upload body limits (`60m`), edge rate limiting, `X-Forwarded-*` & `X-Request-ID` forwarding | Edge HTTPS (`443`) when approved; prepared bound to `127.0.0.1` only |
| **`frontend`** | [Dockerfile.frontend.prod](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.frontend.prod) | Next.js 15 standalone production UI (`node server.js`, non-root `sentinel`) | Internal `3000` only |
| **`api`** | [Dockerfile.api.prod](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.api.prod) | FastAPI HTTP API via multi-worker `uvicorn` (`--proxy-headers`, `--no-access-log`), RBAC/JWT auth, upload ingestion, webhook verification | Internal `8000` only |
| **`worker`** | [Dockerfile.worker.prod](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.worker.prod) | Celery async worker running Ruff, Bandit, AST/CST, Semgrep, LLM `ModelRouter`, and fix synthesis/verification orchestration | No inbound ports |
| **`sandbox`** | [Dockerfile.sandbox](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.sandbox) | Ephemeral isolated `pytest` verification runner (`--network=none`, `--read-only`, `--cap-drop=ALL`, 256 MiB / 1 vCPU / 64 PIDs) | Zero network |
| **`migrate`** | [Dockerfile.api.prod](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.api.prod) | One-shot Alembic migration runner (`alembic upgrade head`) executed under `sentinel_migrator` before `api`/`worker` start | Internal only, exits `0` |
| **`postgres`** | `pgvector/pgvector:pg16` ([postgresql.prod.conf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/postgresql.prod.conf)) | System of record (16 tables), `pgcrypto`, `pgvector` HNSW embeddings (`learnings`), `FORCE ROW LEVEL SECURITY` | Internal `5432` only |
| **`redis`** | `redis:7.4-alpine` ([redis.prod.conf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/redis/redis.prod.conf)) | Celery broker (`db 0`), result backend (`db 1`), JWT JTI denylist, rate-limit counters, analysis cache, 24h webhook replay guard | Internal `6379` TLS only |
| **Observability & Backup** | Prometheus + exporters, log shipper, backup runner | Metrics scraping, alerting rules, structured JSON log aggregation, encrypted `pg_dump`/PITR + `/app/storage` snapshots | Private management network only |

---

## 3. Configuration Status

### 3.1 Prepared Local Infrastructure Artifacts (Ready for Target Provisioning)

| Component | Artifact Path | Status | Verification Scope |
| :--- | :--- | :--- | :--- |
| Production Compose Blueprint | [docker-compose.prod.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docker-compose.prod.yml) | **Prepared (Not Deployed)** | YAML structure validated; not launched against live hosts |
| Production Env Template | [production.env.example](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/env/production.env.example) | **Prepared (Placeholders Only)** | Uses `replace-with-*` fail-closed markers compatible with `Settings.validate_production_security()` |
| FastAPI Production Image | [Dockerfile.api.prod](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.api.prod) | **Prepared (Not Built)** | Configured multi-worker `uvicorn`, `--proxy-headers`, `pip>=26.2.0`, non-root user, `/api/v1/health` check |
| Worker Production Image | [Dockerfile.worker.prod](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.worker.prod) | **Prepared (Not Built)** | Configured writable `HOME=/home/sentinel`, `pip>=26.2.0`, Celery concurrency/memory caps, ping healthcheck |
| Next.js Build Config & Image | [next.config.ts](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/next.config.ts), [Dockerfile.frontend.prod](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.frontend.prod) | **Prepared** | Conditional `standalone` output (`NEXT_OUTPUT_STANDALONE=true`) + security headers; verified with `tsc` & `eslint` |
| PostgreSQL Role Bootstrap & Conf | [prod-bootstrap.sql](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/prod-bootstrap.sql), [postgresql.prod.conf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/postgresql.prod.conf) | **Prepared (Not Executed)** | Separates `sentinel_migrator` and `sentinel_app` (`NOSUPERUSER NOBYPASSRLS`), configures TLS, PITR WAL, `hnsw.ef_search` |
| Redis Production Config | [redis.prod.conf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/redis/redis.prod.conf) | **Prepared (Not Executed)** | TLS port, `appendonly yes`, `noeviction`, dangerous command disabling; URL parsing verified against `redis` & `kombu` |
| TLS Reverse Proxy Config | [sentinel.prod.conf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/nginx/sentinel.prod.conf) | **Prepared (Not Mounted)** | TLS 1.2/1.3, HSTS, `60m` upload limit, edge rate limiting, blocks `/docs`/`/redoc`/`/openapi.json` |
| Secrets Management Standard | [SECRETS_MANAGEMENT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/secrets/SECRETS_MANAGEMENT.md) | **Prepared** | Documents Vault/AWS/GCP secret injection, rotation, and fail-closed verification |
| Backup & Restore Scripts | [backup_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/backup_postgres.sh), [restore_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/restore_postgres.sh), [backup_storage.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/backup_storage.sh) | **Prepared (Not Scheduled)** | Includes integrity checks (`pg_restore -l`, SHA-256), encryption hooks, and live-DB safety guard |
| Monitoring & Alerting | [prometheus.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/prometheus.yml), [alert_rules.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/alert_rules.yml), [logging_config.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/logging_config.md) | **Prepared (Not Deployed)** | Scrape targets, 10 availability/saturation alert rules, JSON log shipping & Sentry guidance |
| Migration & Rollback Runbook | [MIGRATION_AND_ROLLBACK.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/MIGRATION_AND_ROLLBACK.md) | **Prepared** | Covers pre-migration snapshot, offline SQL inspection, downgrade, and PITR restore |
| Deployment Checklist | [PRODUCTION_DEPLOYMENT_CHECKLIST.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/PRODUCTION_DEPLOYMENT_CHECKLIST.md) | **Prepared** | Phased cutover and verification gates |

### 3.2 Cloud / Runtime Infrastructure Not Yet Provisioned
- Cloud compute hosts / Kubernetes / ECS cluster: **Not provisioned** (per strict requirement: no infrastructure purchased or deployed).
- Managed PostgreSQL / Managed Redis / KMS / Secrets Manager / S3 backup bucket: **Not provisioned**.
- Production DNS records & ACME / CA TLS certificates: **Not provisioned** (no public DNS changes made).
- Container image builds & vulnerability re-scans (`Dockerfile.*.prod`): **Not built or scanned yet**.

---

## 4. Security Requirements

1. **Multi-Tenant Database Isolation (`FORCE ROW LEVEL SECURITY`):**
   - Runtime connections (`DATABASE_URL`) MUST authenticate as `sentinel_app` (`NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`).
   - Schema migrations (`MIGRATION_DATABASE_URL`) MUST run exclusively under `sentinel_migrator` inside the ephemeral `migrate` job.
2. **Environment & Credential Hygiene:**
   - Complete separation of staging and production secrets, databases, Redis, storage buckets, and domains.
   - `ENVIRONMENT=production`, `DEBUG=false`, exact `CORS_ORIGINS` (`https://...`, never `*`), and `JWT_SECRET_KEY >= 64` cryptographic chars injected via Secrets Manager/Vault.
3. **Transport & Edge Hardening:**
   - TLS 1.2/1.3 only at edge proxy (`HSTS` enabled); TLS in transit to PostgreSQL (`sslmode=require`) and Redis (`rediss://...`).
   - Disable/block interactive OpenAPI docs (`/docs`, `/redoc`, `/openapi.json`) at edge ingress in production.
   - `FORWARDED_ALLOW_IPS` restricted to trusted proxy subnet (`172.28.0.0/16,127.0.0.1`), never `*`.
4. **Untrusted Code Sandbox Isolation:**
   - Fix verification (`pytest`) MUST run inside an isolated container/microVM runtime (`--network=none --read-only --cap-drop=ALL --security-opt no-new-privileges`, 256 MiB RAM, 1 vCPU, 64 PIDs, 15s timeout, zero environment secrets) rather than worker subprocess fallback (`BUG-02`).
5. **Authentication & Log Redaction:**
   - Redis-backed rate limiting (`RATE_LIMIT_ENABLED=true`) and JTI revocation active; `maxmemory-policy noeviction` enforced on Redis.
   - Extend `backend/core/logging.py` `_SENSITIVE_KEYS` (`BUG-04`) and evaluate migrating frontend JWT persistence from `localStorage` to `HttpOnly` Secure cookies.

---

## 5. Infrastructure Specifications

### Tier A: Lean Single-Region Production Baseline (Initial Launch / Low-Moderate Volume)
| Component | Specification | Notes |
| :--- | :--- | :--- |
| **API (`api`)** | 2 replicas × (1 vCPU, 1–2 GiB RAM) | 4 Uvicorn workers per container behind TLS LB |
| **Frontend (`frontend`)** | 2 replicas × (0.5 vCPU, 512 MiB–1 GiB RAM) | Next.js 15 standalone server |
| **Workers (`worker`)** | 2 replicas × (2–4 vCPU, 4 GiB RAM) | Runs Ruff, Bandit, Semgrep, Tree-sitter, AST, LLM pipeline |
| **Sandbox Runner (`sandbox`)** | Isolated runner node / gVisor (`runsc`) or Firecracker pool (2 vCPU, 4 GiB host) | Executes ephemeral 256 MiB / 1 vCPU `pytest` sandboxes |
| **PostgreSQL 16 + `pgvector`** | Managed RDS/Cloud SQL (`db.m6i.large` / 2–4 vCPU, 8–16 GiB RAM, 100 GiB gp3 encrypted SSD) | Daily automated snapshots + WAL PITR |
| **Redis 7** | Managed ElastiCache/Memorystore (`cache.t4g.medium` / 2 vCPU, 3.09 GiB RAM) | TLS + AUTH + AOF persistence + `noeviction` |
| **Shared Storage (`/app/storage`)** | 100 GiB encrypted EFS/NFS + S3 backup bucket (100 GiB) | Shared RW between `api` and `worker` |
| **Edge / LB + Monitoring** | ALB/Nginx TLS edge + Prometheus/Loki/Alertmanager node (2 vCPU, 4 GiB) | Structured logs + metrics + alerting |

### Tier B: Multi-AZ High-Availability Production (Recommended for SLA Customers)
- Multi-AZ Primary + Standby PostgreSQL (`4 vCPU, 16 GiB RAM`), Multi-AZ Redis replication group, autoscaling `api` (2–6 replicas) & `worker` (2–8 replicas), dedicated gVisor/Firecracker sandbox autoscaling group, and managed observability/Sentry.

---

## 6. Estimated Monthly Costs

> **Disclaimer:** Planning estimates only (illustrative USD/month using standard AWS/GCP managed pricing as of late 2026). **No infrastructure or cloud services have been purchased.** Actual spend varies by region, committed-use discounts, PR volume, and LLM provider choice.

| Cost Category | Tier A: Lean Single-Region (Est./mo) | Tier B: Multi-AZ HA (Est./mo) | Cost Drivers |
| :--- | :---: | :---: | :--- |
| **Managed PostgreSQL 16 (`pgvector`)** | \$115 – \$160 | \$280 – \$390 | Single-AZ vs Multi-AZ standby + 100–250 GiB gp3 + PITR WAL |
| **Managed Redis 7 (TLS + Persistence)** | \$45 – \$65 | \$110 – \$160 | Single node vs Primary/Replica Multi-AZ |
| **App Compute (`api`, `frontend`, `worker`, `sandbox`)** | \$85 – \$140 | \$210 – \$350 | 4–8 vCPU total (Tier A) vs 10–18 vCPU autoscaled + dedicated sandbox nodes |
| **Shared Storage (EFS/NFS) + Encrypted Backups (S3)** | \$15 – \$30 | \$35 – \$65 | Upload snapshot retention (`retention_days=30`) + 30-day DB dumps |
| **Load Balancer, TLS, Egress & Monitoring/Logs** | \$30 – \$50 | \$65 – \$110 | ALB/NAT/egress + log ingestion & Sentry |
| **Subtotal (Fixed Infrastructure)** | **\$290 – \$445 / mo** | **\$700 – \$1,075 / mo** | — |
| **Variable LLM API Usage** *(optional)* | **\$0 – \$80 / mo** *(at ~1,000 PRs)* | **\$40 – \$400 / mo** *(at 500–5,000 PRs)* | Blueprint target `< \$0.08/PR` via tiered fast/reasoning routing + Redis `AnalysisCache`; **\$0** in deterministic fallback mode |

---

## 7. Backup and Recovery Plan

- **PostgreSQL Logical + Physical Recovery:**
  - **Continuous PITR:** Managed WAL archiving / `archive_mode = on` (`archive_timeout = 300s`) supporting point-in-time recovery. **Target RPO:** <= 5 minutes; **Target RTO:** <= 30 minutes.
  - **Daily Logical Snapshots:** Scheduled execution of [backup_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/backup_postgres.sh) (`pg_dump -Fc`, `pg_restore -l` verification, SHA-256 checksum, GPG/KMS encryption, offsite S3 upload, 30-day retention).
  - **Monthly Restore Drills:** Automated or scheduled non-destructive restore into `sentinel_ai_restore_test` via [restore_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/restore_postgres.sh) verifying schema, row integrity, and `FORCE ROW LEVEL SECURITY` state.
- **Persistent Snapshot Storage (`/app/storage`):**
  - Daily encrypted backup via [backup_storage.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/backup_storage.sh) synchronized with DB backup window; enforce org `retention_days` cleanup policy.
- **Redis Recovery:**
  - AOF (`appendonly yes`, `appendfsync everysec`) + RDB snapshots for fast restart; cached analyses and webhook replay keys regenerate/expire within 24h, while short access token TTL (`30m`) bounds revocation window risk.
- **Migration Rollback:**
  - Pre-deploy `pg_dump -Fc` snapshot mandatory before `alembic upgrade head`; revert via `<PREVIOUS_TAG>` image rollback + `alembic downgrade <PREVIOUS_REV>` (or `pg_restore` if data-mutating), documented in [MIGRATION_AND_ROLLBACK.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/MIGRATION_AND_ROLLBACK.md).

---

## 8. Deployment Prerequisites

1. **Resolve all Outstanding Blockers (Section 9)** in application/Docker code and re-run staging validation (including active `LLM_API_KEY` and GitHub webhook smoke tests if enabled).
2. **Provision Isolated Production Infrastructure:** Managed PostgreSQL 16 + `pgvector`, Managed Redis 7 (TLS), shared encrypted `/app/storage`, container compute + isolated sandbox runner host, KMS/Secrets Manager, and private monitoring stack.
3. **Bootstrap Database Roles:** Run [prod-bootstrap.sql](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/prod-bootstrap.sql) and verify `sentinel_app` has `rolsuper = f` and `rolbypassrls = f`.
4. **Populate Secrets Manager:** Inject unique production credentials matching [production.env.example](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/env/production.env.example) and verify `Settings.validate_production_security()` passes.
5. **Build, Scan & Pin Images:** Build `Dockerfile.api.prod`, `Dockerfile.worker.prod`, `Dockerfile.frontend.prod`, and `Dockerfile.sandbox` under an immutable `<RELEASE_TAG>`, run `pip-audit` and `npm audit` gates, and push to private registry.
6. **Obtain Explicit Human Approval** to configure production DNS, mount TLS certificates, and execute [PRODUCTION_DEPLOYMENT_CHECKLIST.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/PRODUCTION_DEPLOYMENT_CHECKLIST.md).

---

## 9. Outstanding Blockers (Verified Open as of 2026-12-16)

Cross-checking [RELEASE_READINESS_REPORT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/RELEASE_READINESS_REPORT.md) against the current repository confirms the following **mandatory blockers remain unresolved** in the application/staging codebase and must be fixed and re-verified before production deployment:

| Blocker ID | Severity | Component / File | Verified Current Status | Required Remediation |
| :--- | :--- | :--- | :--- | :--- |
| **BLK-01 (RLS Role)** | **Critical** | [docker-compose.staging.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docker-compose.staging.yml), [init.sql](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/init.sql) | Staging uses superuser `sentinel` (`rolsuper=t, rolbypassrls=t`). Production template ([prod-bootstrap.sql](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/prod-bootstrap.sql) + [docker-compose.prod.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docker-compose.prod.yml)) is prepared, **not yet provisioned/verified on live Postgres**. | Provision `sentinel_app` (`NOSUPERUSER NOBYPASSRLS`) on target production DB (and update staging to test non-superuser RLS enforcement). |
| **BLK-02 (`BUG-01`)** | **High** | [Dockerfile.worker](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.worker), [semgrep_runner.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/security_analysis/semgrep_runner.py) | Staging `Dockerfile.worker` still omits writable `HOME`; `semgrep_runner.py` still silently returns `[]` without logging `proc.stderr`. ([Dockerfile.worker.prod](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.worker.prod) sets `HOME=/home/sentinel`, but `semgrep_runner.py` error logging & image rebuild are still pending.) | Patch `semgrep_runner.py` stderr logging + `Dockerfile.worker` `HOME`, pre-cache/verify `p/python` rules in air-gapped worker, and re-verify in staging. |
| **BLK-03 (`BUG-02`)** | **High** | [sandbox_runner.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/verification/sandbox_runner.py), [docker-compose.prod.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docker-compose.prod.yml) | Worker containers lack Docker CLI/daemon proxy or gVisor/Firecracker runner (`_docker_sandbox_available()` returns `False`, falling back to `local-isolated-subprocess` with `container_isolated=False`). | Wire production worker to a dedicated isolated sandbox host / gVisor (`runsc`) / Firecracker runner or scoped Docker socket proxy and verify `container_isolated=True`. |
| **BLK-04 (CVEs)** | **High / Med** | [Dockerfile.api](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/Dockerfile.api), [requirements-worker.txt](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/requirements-worker.txt), [package.json](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/package.json) | Base `pip 25.0.1` (`Dockerfile.*.prod` upgrades `pip>=26.2.0`, not yet built/audited); transitive `mcp 1.29.0` / `wcmatch 8.5.2` CVEs and `postcss <=8.5.22` (`next ^15.1.6`) remain open in manifests. | Pin/upgrade vulnerable worker & frontend packages, rebuild `.prod` images, and pass `pip-audit` + `npm audit` gates. |
| **BLK-05 (`BUG-03`)** | **Medium** | [verification/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/verification/page.tsx), [api.ts](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/services/api.ts) | `handleVerify` still displays `"Verification finished with status 'pending'"` immediately when verification is queued via Celery (`queued === true`). | Implement task-status polling in the verification UI when `queued === true`. |
| **BLK-06 (`BUG-04` & JWT Storage)** | **Low / Med** | [logging.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/core/logging.py), [api.ts](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/services/api.ts) | `_SENSITIVE_KEYS` still omits `github_webhook_secret`, `github_client_secret`, `github_token`, `database_url`, `redis_url`; JWTs remain in `localStorage`. | Expand `_SENSITIVE_KEYS` in `logging.py`; schedule `HttpOnly` cookie auth migration or strict CSP hardening. |
| **BLK-07 (Live Integrations & Observability)** | **Operational** | Target Cloud / Host | Automated backup cron/S3, Prometheus/Sentry alerting, TLS certificates, and live LLM/GitHub staging smoke tests are not yet provisioned/executed. | Provision backup + monitoring stack, run restore drill, and execute live LLM/GitHub smoke tests in staging. |

---

## 10. Approval Gate

**Action Required:** Review this infrastructure preparation report and the generated artifacts under `infrastructure/` and `docs/`. **Sentinel AI is held from production deployment** pending:
1. Resolution and re-verification of Blockers `BLK-01` through `BLK-07`, and
2. **Explicit human approval** to proceed with provisioning and executing [PRODUCTION_DEPLOYMENT_CHECKLIST.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/PRODUCTION_DEPLOYMENT_CHECKLIST.md).
