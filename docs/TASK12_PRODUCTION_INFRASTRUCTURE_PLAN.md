# Sentinel AI — Task 12: Production Infrastructure Provisioning Plan

**Document Date:** 2026-12-16  
**Target Release:** `0.1.0`  
**Scope:** Infrastructure Planning, Production Security Design, Cost Estimation, and Provisioning Preparation  
**Provisioning Status:** **PREPARED — HELD FOR EXPLICIT HUMAN APPROVAL**

> **Strict Compliance Statement (Task 12 Restrictions):**
> - Zero cloud services have been purchased and zero paid resources have been created.
> - Zero public DNS records have been created or modified (`enable_public_dns = false`).
> - Zero application endpoints have been exposed publicly (`expose_public_ingress = false`, reverse proxy bound to `127.0.0.1` only).
> - Zero staging credentials have been copied or reused; zero connections to existing production databases were made.
> - Zero application containers have been deployed to production.

---

## Executive Summary

Following the successful completion of all Docker and sandbox remediation verification gates in [FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md) (**10 / 10 Final Verification Gates Passed**, including `66/66` backend tests, `0` CVEs across Python and 477 frontend packages, verified `sentinel_app` RLS enforcement, Redis mTLS, PostgreSQL TLSv1.3 + WAL archiving, offline Semgrep, and fail-closed mTLS `sandbox-proxy`), Sentinel AI is ready for **infrastructure provisioning preparation**.

This document defines the complete cloud hosting architecture, resource sizing, managed PostgreSQL (`pgvector`) and managed Redis (TLS) specifications, firewall/networking boundaries, HTTPS/domain setup, KMS/Secrets Manager design, automated backup/recovery architecture, itemized monthly budget, security configuration, and step-by-step provisioning checklist.

---

## Phase 1: Infrastructure Planning

### 1. Review of Completed Docker Verification Report

Reviewing [FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md) establishes the verified baseline and the exact adjustments required to move from local Docker Compose to cloud production hosting:

| Verification Gate (Task 11C) | Verified Baseline Evidence | Cloud Hosting Transition Requirement |
| :--- | :--- | :--- |
| **Backend & Frontend Tests/Scans** | `66 passed` (`pytest`), `ruff` `0` errors, `bandit` `0` High/Critical, `pip-audit` `0` CVEs, `npm audit` `0` CVEs across `477` deps, Next.js `16.5.2` standalone (`15` routes, `tini` graceful stop in `416 ms`). | Build and push immutable `:0.1.0` images (never `:latest`) into a private container registry (AWS ECR / GCP Artifact Registry) with `NEXT_PUBLIC_API_URL` set at build time. |
| **Container Image Footprints** | `sentinel-frontend:0.1.0` (`303 MB`), `sentinel-api:0.1.0` (`471 MB`), `sentinel-worker:0.1.0` (`926 MB`), `sentinel-sandbox:0.1.0` (`215 MB`), `sentinel-sandbox-proxy:0.1.0` (`177 MB`). | Minimum `100 GiB` gp3 root volume on App/Worker hosts and `50 GiB` gp3 on Sandbox host to accommodate image layers, container logs, and ephemeral overlay storage. |
| **PostgreSQL 16 + `pgvector` + RLS** | `prod-bootstrap.sql` & `alembic upgrade head` (`0001` → `0002`) verified; `sentinel_app` enforced `rolsuper=f, rolbypassrls=f`; `TLSv1.3` (`pg_stat_ssl`) and `archive_wal.sh` verified. | Provision Managed RDS PostgreSQL 16 (`pgvector`, `pgcrypto`, `pg_stat_statements`), `rds.force_ssl = 1`, automated snapshots + continuous WAL PITR, and execute `prod-bootstrap.sql` once as DBA admin. |
| **Redis 7.4 (TLS + `noeviction`)** | Verified `PONG` over mTLS from `create_redis_client()`, `celery_app.connection()`, and `celery_app.backend.client.ping()` while rejecting unauthenticated/non-cert TLS clients. | Provision Managed ElastiCache Redis 7 with **Cluster Mode Disabled** (preserving `db 0` for Celery broker/cache/JTI/rate-limits and `db 1` for Celery results), `transit_encryption_enabled = true`, `auth_token`, and `maxmemory-policy = noeviction`. `backend/core/redis_client.py` supports both managed server-TLS (`ssl_cert_reqs=required` + CA bundle) and mTLS. |
| **Offline Semgrep SAST** | `sentinel-worker:0.1.0` executed `run_semgrep_analysis()` inside `--network=none` using pre-cached `/home/sentinel/.semgrep/rules/p-python.yml` in `14s`. | Worker nodes need no outbound internet access to `semgrep.dev` at runtime (`SEMGREP_OFFLINE=true`); outbound HTTPS is only needed if `LLM_API_KEY` or GitHub API integration is active. |
| **Isolated Sandbox + `sandbox-proxy`** | mTLS `sentinel-sandbox-proxy:0.1.0` verified fail-closed (`container_isolated=true`), blocking unauthorized Docker API endpoints (`403`) and bridge networking (`NetworkMode='none'`), using `SANDBOX_SCRATCH_VOLUME` subpath mounts. | **Critical Cloud Constraint:** Because `sandbox_runner.py` mounts `SANDBOX_SCRATCH_VOLUME` subpaths from the worker into ephemeral `sentinel-sandbox` containers via `sandbox-proxy`, `worker` and the sandbox Docker daemon must share POSIX scratch storage (via EFS/NFS or colocated scratch volume) and run on EC2/EKS Linux hosts supporting **`gVisor` (`runsc`)** rather than serverless AWS Fargate alone. |
| **Cloud Compose Separation Gap** | `docker-compose.prod.yml` binds `api`/`worker`/`migrate` via `depends_on: postgres / redis` containers. | Created [docker-compose.prod.cloud.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/docker-compose.prod.cloud.yml) and [production.managed.env.example](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/env/production.managed.env.example) targeting external Managed PostgreSQL and Managed Redis endpoints while retaining `docker-compose.prod.yml` for local parity. |

---

### 2. Production Architecture & Topology Diagram

Sentinel AI uses a zero-trust, multi-tier cloud topology split across **Public Edge**, **Private Application**, **Isolated Sandbox**, **Private Air-Gapped Data**, and **Private Management/Observability** subnets inside a dedicated production VPC (`10.20.0.0/16`).

```mermaid
flowchart TB
    Internet["Internet / GitHub Webhooks"]
    DNS["Route 53 / Cloudflare DNS (NOT PROVISIONED YET)"]
    WAF["AWS WAF + CloudFront / Edge"]
    ALB["Application Load Balancer (TLS 1.2/1.3 ACM, /docs blocked 404)"]

    subgraph VPC["Production VPC (10.20.0.0/16) — Isolated from Staging (10.10.0.0/16)"]
        subgraph PubSub["Public Subnets (10.20.0.0/24, 10.20.1.0/24)"]
            ALB
            NAT["NAT Gateway (Outbound HTTPS only for LLM/GitHub/ECR)"]
        end

        subgraph AppSub["Private App Subnets (10.20.10.0/24, 10.20.11.0/24)"]
            FE["frontend: Next.js 16 (:3000)"]
            API["api: FastAPI + Uvicorn x4 (:8000)"]
            Worker["worker: Celery + Ruff/Bandit/Semgrep/AI"]
            Migrate["migrate: One-shot Alembic Job (sentinel_migrator)"]
        end

        subgraph SandboxSub["Dedicated Isolated Sandbox Node (Private App Subnet + gVisor runsc)"]
            Proxy["sandbox-proxy: mTLS (:2376, policy-enforced)"]
            Sandbox["sentinel-sandbox:0.1.0 (--network=none, --read-only, --cap-drop=ALL, 256MiB, 1vCPU, 64 PIDs)"]
        end

        subgraph DataSub["Private Data Subnets (10.20.20.0/24, 10.20.21.0/24) — Zero Internet Route"]
            PG[("Managed PostgreSQL 16 + pgvector + RLS (sentinel_app)")]
            Redis[("Managed Redis 7 TLS + AUTH + noeviction (db0/db1)")]
            EFS[("Encrypted EFS (/app/storage & /sandbox_scratch)")]
        end

        subgraph MgmtSub["Private Mgmt Subnets (10.20.30.0/24, 10.20.31.0/24)"]
            Mon["Prometheus + Alertmanager + Exporters + Log Shipper"]
            BackupRunner["Backup & Restore Drill Runner"]
        end
    end

    SM["AWS Secrets Manager + KMS CMK"]
    S3[("KMS-Encrypted S3 Backup Bucket (Versioned + Lifecycle)")]
    ExtLLM["External LLM APIs / GitHub API (HTTPS 443)"]

    Internet --> DNS --> WAF --> ALB
    ALB -->|"app.domain"| FE
    ALB -->|"api.domain"| API
    API -->|"5432 SSL"| PG
    API -->|"6379 TLS"| Redis
    API -->|"2049 NFSv4"| EFS
    Migrate -->|"5432 SSL (sentinel_migrator)"| PG
    Worker -->|"5432 SSL"| PG
    Worker -->|"6379 TLS"| Redis
    Worker -->|"2049 NFSv4"| EFS
    API -->|"2376 mTLS"| Proxy
    Worker -->|"2376 mTLS"| Proxy
    Proxy -->|"Unix socket allowlist"| Sandbox
    Worker -->|"443 HTTPS via NAT"| ExtLLM
    AppSub -.->|"IAM GetSecretValue"| SM
    BackupRunner -->|"Encrypted pg_dump / EFS snapshots"| S3
    Mon -.->|"Internal scrape & health probes"| AppSub
    Mon -.->|"Exporters"| DataSub
```

#### Simplified ASCII Topology
```text
[Clients / GitHub] --(HTTPS TLS 1.3)--> [WAF + ALB (app./api., /docs->404)]
                                                    |
             +--------------------------------------+--------------------------------------+
             v (Private App Subnet)                                                        v
     [frontend :3000]                                                              [api :8000 (x4)]
                                                                                           |
             +---------------------------+---------------------------+---------------------+
             v                           v                           v                     v
   [Managed PG 16 + pgvector]  [Managed Redis 7 TLS]       [Encrypted EFS]      [worker (Celery)]
   (Private Data Subnet:5432)  (Private Data Subnet:6379)  (/app/storage)                  |
   - sentinel_app (NOBYPASSRLS) - db0 broker/cache/JTI                                     v (mTLS :2376)
   - sentinel_migrator (DDL)    - db1 results (noeviction)                    [Dedicated Sandbox Host]
                                                                               - sandbox-proxy (mTLS)
                                                                               - gVisor (runsc)
                                                                               - sentinel-sandbox
                                                                                 (--network=none)
```

---

### 3. Suitable Cloud Hosting Requirements

**Primary Recommended Cloud:** **AWS (Amazon Web Services)** in a dedicated production AWS Account (completely separate from staging), region `us-east-1` (or closest EU/US customer region).

| Capability | Primary AWS Service | GCP Equivalent | Why Selected for Sentinel AI |
| :--- | :--- | :--- | :--- |
| **Compute (App & Worker)** | EC2 Auto Scaling Group (Ubuntu 24.04 LTS + Docker Engine) or EKS Linux Nodes | Compute Engine MIG / GKE Standard | Supports Docker Compose / Kubernetes pods with shared POSIX EFS mounts (`SANDBOX_SCRATCH_VOLUME`) and direct mTLS access to `sandbox-proxy`. |
| **Isolated Sandbox Pool** | Dedicated EC2 Host (`m6i.large`) with **gVisor (`runsc`)** + `sandbox-proxy` | Dedicated GKE Sandbox (`gVisor`) / GCE Node | Mandatory kernel-level isolation for untrusted third-party `pytest` execution (`--network=none`, `--read-only`, `--cap-drop=ALL`). Serverless Fargate cannot run privileged sibling sandbox containers. |
| **Managed PostgreSQL** | Amazon RDS for PostgreSQL 16 (`pgvector` built-in) | Cloud SQL for PostgreSQL 16 (`vector`) | Native `pgvector`, `pgcrypto`, `pg_stat_statements`, KMS encryption, automated daily snapshots, and continuous WAL PITR. |
| **Managed Redis** | Amazon ElastiCache for Redis 7 (Cluster Mode Disabled) | Memorystore for Redis 7 (TLS enabled) | Enforces TLS in transit (`rediss://`), `AUTH` token, `noeviction` parameter group, and supports both `db 0` and `db 1` natively. |
| **Shared Persistent Storage** | Amazon EFS (KMS-encrypted, Elastic throughput) | Cloud Filestore | POSIX RW shared mount across `api`, `worker`, and `sandbox` scratch subpath volumes. |
| **Backup Object Store** | Amazon S3 (KMS CMK, Versioning, Lifecycle, TLS-only policy) | Cloud Storage (CMEK, Versioning) | Durable offsite storage for encrypted `pg_dump -Fc`, WAL archives, and `/app/storage` tarballs. |
| **Edge, TLS & WAF** | AWS ALB + ACM + AWS WAFv2 (+ optional CloudFront) | Cloud Load Balancing + Cloud Armor | Managed TLS 1.2/1.3 certificates, automatic renewal, edge rate limiting, and `/docs` path blocking. |
| **Secrets & Encryption** | AWS Secrets Manager + AWS KMS (Customer Managed Key) | Secret Manager + Cloud KMS | Zero-plaintext secret storage, IAM role scoping, automatic audit trails via CloudTrail. |

---

### 4. CPU, RAM, and Storage Requirements

#### 4.1 Container-Level Resource Allocations (Aligned with `docker-compose.prod.yml`)

| Service | Replicas (Lean / HA) | CPU Limit / Container | RAM Limit / Container | Disk / Storage Requirement |
| :--- | :---: | :---: | :---: | :--- |
| **`reverse-proxy` (Nginx)** | 1 / 2 | `0.5 vCPU` | `256 MiB` | Stateless; rotated logs (`5 × 50 MiB`) |
| **`frontend` (Next.js 16)** | 1 / 2 | `1.0 vCPU` | `1 GiB` | `303 MB` image; stateless |
| **`api` (FastAPI + 4 Uvicorn)** | 1 / 2+ | `2.0 vCPU` | `2 GiB` | `471 MB` image; mounts shared `/app/storage` |
| **`worker` (Celery x4)** | 1 / 2+ | `4.0 vCPU` | `4 GiB` | `926 MB` image (incl. Semgrep offline rules); mounts `/app/storage` & `/sandbox_scratch` |
| **`sandbox-proxy` (mTLS)** | 1 / 2 | `0.5 vCPU` | `256 MiB` | `177 MB` image; read-only rootfs |
| **`sandbox` (Ephemeral `pytest`)** | Up to 4 concurrent | `1.0 vCPU` each | `256 MiB` each (`64 MiB` `/tmp`, `64` PIDs) | `215 MB` image; read-only rootfs + ephemeral `:ro` subpath |
| **`migrate` (One-shot)** | Ephemeral | `1.0 vCPU` | `1 GiB` | Runs `alembic upgrade head` pre-deploy only |

#### 4.2 Cloud Host & Data Tier Sizing Profiles

| Component | Profile A: Lean Single-Region Baseline (Launch) | Profile B: Multi-AZ High Availability (SLA / Growth) |
| :--- | :--- | :--- |
| **App + Worker Compute** | `1 × c6i.2xlarge` (`8 vCPU`, `16 GiB RAM`, `100 GiB gp3`) | `2 × c6i.2xlarge` across 2 AZs (`16 vCPU`, `32 GiB RAM`, `2 × 100 GiB gp3`) |
| **Dedicated Sandbox Host** | `1 × m6i.large` (`2 vCPU`, `8 GiB RAM`, `50 GiB gp3`, `gVisor runsc`) | `2 × m6i.large` across 2 AZs (`4 vCPU`, `16 GiB RAM`, `2 × 50 GiB gp3`, `gVisor runsc`) |
| **Managed PostgreSQL 16 (`pgvector`)** | `db.m6i.large` Single-AZ (`2 vCPU`, `8 GiB RAM`, `100 GiB gp3` autoscale to `500 GiB`) | `db.m6i.xlarge` Multi-AZ (`4 vCPU`, `16 GiB RAM`, `250 GiB gp3` autoscale to `1 TiB`) |
| **Managed Redis 7 (TLS)** | `cache.t4g.medium` (`2 vCPU`, `3.09 GiB RAM`, Single node) | `cache.r6g.large` Multi-AZ Replication Group (`2 vCPU`, `13.07 GiB RAM`, Primary + Replica) |
| **Shared Storage (EFS)** | `~25–100 GiB` Elastic (IA transition after 30 days) | `~100–250 GiB` Elastic (IA transition after 30 days) |
| **Offsite Backup Storage (S3)** | `~100 GiB` (30d Standard → IA → Glacier) | `~500 GiB` (30d Standard → IA → Glacier + Cross-Region optional) |
| **Monitoring / Ops Node** | `1 × t3.small` (`2 vCPU`, `2 GiB RAM`, `40 GiB gp3`) in Private Mgmt Subnet | `1 × t3.medium` (`2 vCPU`, `4 GiB RAM`, `80 GiB gp3`) in Private Mgmt Subnet |

---

### 5. Managed PostgreSQL with `pgvector` Plan

- **Engine & Version:** Amazon RDS PostgreSQL `16.6` (matching local `pgvector/pgvector:pg16` verification).
- **Extensions:** `pgcrypto` (UUIDs/crypto), `vector` (`pgvector` HNSW cosine index on `learnings.embedding`), `pg_stat_statements`.
- **Parameter Group (`sentinel-prod-pg16-pgvector` in [database.tf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/terraform/database.tf)):**
  - `rds.force_ssl = 1` (rejects unencrypted connections; app connects with `?sslmode=require`)
  - `password_encryption = scram-sha-256`
  - `statement_timeout = 30000` (30s), `lock_timeout = 5000` (5s), `idle_in_transaction_session_timeout = 60000` (60s)
  - `log_min_duration_statement = 500`, `log_connections = 1`, `log_disconnections = 1`, `log_lock_waits = 1`
  - Session tuning for `learnings`: `hnsw.ef_search = 64` (aligned with [postgresql.prod.conf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/postgresql.prod.conf)).
- **Database Account Separation (Enforced by [prod-bootstrap.sql](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/prod-bootstrap.sql) & [config.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/core/config.py)):**
  - `postgres` (RDS Master Admin): Managed by AWS Secrets Manager (`manage_master_user_password = true`); used only for initial bootstrap and DBA emergencies.
  - `sentinel_migrator`: Owns tables, sequences, and RLS helper functions (`current_org_id()`, `current_user_id()`, `resolve_github_repository_org`); used strictly by the one-shot `migrate` job (`MIGRATION_DATABASE_URL`).
  - `sentinel_app`: Runtime role with `NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION` and DML-only grants (`SELECT, INSERT, UPDATE, DELETE`), guaranteeing `FORCE ROW LEVEL SECURITY` on all 14 tenant tables cannot be bypassed. `Settings.validate_production_security()` rejects `postgres`, `rdsadmin`, `cloudsqlsuperuser`, and `sentinel_migrator` in runtime `DATABASE_URL`.

---

### 6. Managed Redis with TLS Plan

- **Engine & Topology:** Amazon ElastiCache for Redis `7.1` in **Cluster Mode Disabled** mode so Celery's multi-DB URLs (`db 0` for broker/cache/rate-limits/JWT JTI revocation/webhook replay guard, `db 1` for Celery result backend) operate identically to the verified local configuration.
- **Security & Encryption:**
  - `transit_encryption_enabled = true`, `transit_encryption_mode = "required"` (`rediss://` exclusively).
  - `at_rest_encryption_enabled = true` using KMS CMK.
  - `auth_token` (>= 32 random chars) injected from `sentinel/prod/redis` in Secrets Manager.
  - App verification: `Settings.validate_production_security()` enforces `rediss://` across `REDIS_URL`, `CELERY_BROKER_URL`, and `CELERY_RESULT_BACKEND` with `ssl_cert_reqs=required`. `backend/core/redis_client.py` passes normalized SSL parameters cleanly to both `redis.Redis` and Celery/Kombu.
- **Persistence & Eviction:**
  - `maxmemory-policy = noeviction` (mandatory so queued tasks, rate-limit counters, webhook replay tokens, and revoked JWT JTIs are never silently evicted).
  - Daily automated RDB snapshots (`snapshot_retention_limit = 7` days, window `02:00–03:00 UTC`), plus Multi-AZ automatic failover in `ha` tier.

---

### 7. Networking and Firewall Requirements

- **VPC Isolation:** Production VPC `10.20.0.0/16` in a dedicated AWS account—zero VPC peering, Transit Gateway links, or shared routes with Staging (`10.10.0.0/16`).
- **Four-Tier Subnet Architecture (2 Availability Zones):**
  1. **Public Subnets (`10.20.0.0/24`, `10.20.1.0/24`):** Edge ALB + NAT Gateways only (`map_public_ip_on_launch = false`).
  2. **Private App Subnets (`10.20.10.0/24`, `10.20.11.0/24`):** `reverse-proxy`, `frontend`, `api`, `worker`, and the dedicated `sandbox` host.
  3. **Private Data Subnets (`10.20.20.0/24`, `10.20.21.0/24`):** RDS PostgreSQL, ElastiCache Redis, EFS mount targets. Route table contains **zero IGW and zero NAT routes** (air-gapped from internet).
  4. **Private Management Subnets (`10.20.30.0/24`, `10.20.31.0/24`):** Prometheus, Alertmanager, Grafana, backup runner (accessible only via AWS SSM Session Manager or corporate VPN CIDR).

#### Firewall / Security Group Rules Matrix

| Security Group | Inbound Rules (Allowed Sources & Ports) | Outbound Rules (Allowed Destinations & Ports) |
| :--- | :--- | :--- |
| **`sentinel-prod-alb-sg`** | `443/tcp`, `80/tcp` from `admin_vpn_cidrs` (held locked until `expose_public_ingress = true`, then `0.0.0.0/0` via WAF/CloudFront) | `3000/tcp`, `8000/tcp`, `443/tcp` → `sentinel-prod-app-sg` only |
| **`sentinel-prod-app-sg`** | `3000/tcp`, `8000/tcp`, `443/tcp` ← `sentinel-prod-alb-sg` only | `5432/tcp`, `6379/tcp`, `2049/tcp` → `Private Data Subnets`; `2376/tcp` → `sentinel-prod-sandbox-sg`; `443/tcp` → `0.0.0.0/0` (LLM/GitHub/AWS APIs via NAT) |
| **`sentinel-prod-sandbox-sg`** | `2376/tcp` (mTLS `sandbox-proxy`) ← `sentinel-prod-app-sg` only | `2049/tcp` (EFS scratch) → `Private Data Subnets`; `443/tcp` → ECR/SSM only. **Ephemeral `sentinel-sandbox` containers run `--network=none`** |
| **`sentinel-prod-data-sg`** | `5432/tcp` ← `app-sg`, `mgmt-sg`; `6379/tcp` ← `app-sg`, `mgmt-sg`; `2049/tcp` ← `app-sg`, `sandbox-sg`, `mgmt-sg` | **None (`0` outbound rules)** |
| **`sentinel-prod-mgmt-sg`** | `3001/tcp` (Grafana) ← `admin_vpn_cidrs` only (admin via AWS SSM, zero port `22` open) | Scrape exporters (`app-sg`, `data-sg`), RDS backup (`5432`), S3/CloudWatch (`443`) |

- **Instance Metadata Protection:** All compute launch templates enforce **IMDSv2 (`http_tokens = required`)** with **`http_put_response_hop_limit = 1`**, blocking container workloads from accessing `169.254.169.254` instance IAM credentials.

---

### 8. Domain and HTTPS Configuration

- **Subdomain Plan (Strictly NOT Created Yet — `enable_public_dns = false`):**
  - Frontend Web UI: `https://app.<PROD_DOMAIN>` → ALB target group `sentinel-prod-fe-tg` (`:3000`)
  - Backend API & GitHub Webhooks: `https://api.<PROD_DOMAIN>` → ALB target group `sentinel-prod-api-tg` (`:8000`)
  - Staging remains strictly on separate domain/subdomain (e.g., `*.staging.<DOMAIN>`).
- **TLS & Edge Hardening:**
  - Public TLS 1.2/1.3 managed via AWS ACM (`ELBSecurityPolicy-TLS13-1-2-2021-06`) with HTTP `:80` → HTTPS `:443` `301` redirect.
  - Internal Nginx (`infrastructure/nginx/sentinel.prod.conf`) enforces `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `client_max_body_size 60m`, edge rate limits (`15r/m` auth, `120r/m` API), and returns `404` on `/docs`, `/redoc`, `/openapi.json` (also enforced at ALB priority `5` rule in [edge_ingress.tf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/terraform/edge_ingress.tf)).
  - Prepared DNS Records (Apply ONLY after approval):
    - `A` / `ALIAS`: `app.<PROD_DOMAIN>` → `<ALB_DNS_NAME>`
    - `A` / `ALIAS`: `api.<PROD_DOMAIN>` → `<ALB_DNS_NAME>`
    - `CNAME`: ACM DNS validation record
    - `CAA`: `0 issue "amazon.com"` and `0 issuewild "amazon.com"`

---

### 9. Secrets Management Design

Aligned with [SECRETS_MANAGEMENT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/secrets/SECRETS_MANAGEMENT.md) and [secrets_iam.tf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/terraform/secrets_iam.tf):

| Secrets Manager Path | Contents | Allowed IAM Principal(s) | Rotation Cadence |
| :--- | :--- | :--- | :--- |
| `sentinel/prod/app` | `JWT_SECRET_KEY` (>= 64 random chars), `CORS_ORIGINS`, `SENTRY_DSN` | `app_runtime` (`api`, `worker`) | 90 days |
| `sentinel/prod/db-app` | `DATABASE_URL` (`sentinel_app` credentials) | `app_runtime` (`api`, `worker`) | 90 days |
| `sentinel/prod/db-migrator` | `MIGRATION_DATABASE_URL` (`sentinel_migrator` credentials) | `ops_backup_migrate` (`migrate` job / DBA) | 90 days |
| `sentinel/prod/redis` | `REDIS_PASSWORD`, `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | `app_runtime` (`api`, `worker`) | 90 days |
| `sentinel/prod/integrations` | `LLM_API_KEY`, `GITHUB_CLIENT_SECRET`, `GITHUB_WEBHOOK_SECRET`, `GITHUB_TOKEN` | `app_runtime` (`api`, `worker`) | 90–180 days |
| `sentinel/prod/sandbox-mtls-certs` | Internal CA + `sandbox-proxy` server & client mTLS certs | `app_runtime` (client cert only), `sandbox_host` (server cert only) | 180 days |
| RDS Master Secret (AWS Managed) | `postgres` master DBA password | DBA break-glass IAM Admin only | 30–90 days |

- **Zero Secrets in Sandbox:** `sandbox_host` IAM role cannot read `app`, `db-app`, `db-migrator`, `redis`, or `integrations` secrets, and `sandbox-proxy` actively strips any env var containing `SECRET`, `PASSWORD`, `TOKEN`, `API_KEY`, `DATABASE_URL`, `REDIS_URL`, `CELERY_`, or `PRIVATE_KEY`.
- **Fail-Closed Pre-Start Check:** Containers render secrets into ephemeral `tmpfs` (`/run/secrets/sentinel.env`, mode `0400`) and run `Settings.validate_production_security()` before accepting traffic.

---

### 10. Automated Backup and Recovery Architecture

| Data Store | Backup Mechanism | Frequency | Target RPO / RTO | Integrity & Verification |
| :--- | :--- | :--- | :--- | :--- |
| **PostgreSQL 16 (`pgvector`)** | RDS Automated Snapshots + Continuous WAL PITR **plus** scheduled logical [backup_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/backup_postgres.sh) (`pg_dump -Fc`) encrypted to S3 (`aws:kms`) | Continuous WAL (5 min) + Daily `03:00 UTC` | **RPO:** <= 5 min<br>**RTO:** <= 30 min | `pg_restore --list`, `.sha256` verification, and **monthly automated restore drill** via [restore_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/restore_postgres.sh) into `sentinel_ai_restore_test` asserting `FORCE ROW LEVEL SECURITY`. |
| **Shared Storage (`/app/storage`)** | AWS Backup EFS daily snapshot + [backup_storage.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/backup_storage.sh) (`tar.gz` + `.sha256` + S3 KMS) | Daily `03:30 UTC` | **RPO:** <= 24 h<br>**RTO:** <= 60 min | `.sha256` checksum validation + org `retention_days` pruning. |
| **Redis 7** | ElastiCache Automated RDB Snapshots (`02:00 UTC`) | Daily | **RPO:** <= 24 h<br>**RTO:** <= 15 min | Treated as recoverable cache/queue state; short `30m` JWT TTL bounds revocation exposure. |
| **Application & Schema Rollback** | Pre-deploy `pg_dump -Fc` mandatory + immutable `<PREVIOUS_TAG>` images | Every release | **RTO:** <= 15 min | Documented in [MIGRATION_AND_ROLLBACK.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/MIGRATION_AND_ROLLBACK.md). |

---

## Phase 2: Production Security Configuration

1. **Complete Staging vs. Production Separation:**
   - Dedicated AWS Account / VPC (`10.20.0.0/16` vs staging `10.10.0.0/16`), separate domains, separate RDS & Redis instances, separate S3 buckets, separate ECR tags, separate `JWT_SECRET_KEY`, separate GitHub App / Webhook secrets, and separate LLM API quota keys.
2. **Least-Privilege Database Accounts:**
   - Runtime (`api`, `worker`) uses `sentinel_app` (`NOSUPERUSER NOBYPASSRLS`, DML only). DDL migrations (`migrate`) run ephemerally under `sentinel_migrator`. `PUBLIC` privileges on database, schema, tables, sequences, and functions are revoked in [prod-bootstrap.sql](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/prod-bootstrap.sql).
3. **Mandatory Sandbox Isolation:**
   - Verified fail-closed in [sandbox_runner.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/verification/sandbox_runner.py) and [proxy.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/sandbox-proxy/proxy.py): mTLS authentication on `:2376`, strict image allowlist (`sentinel-sandbox:0.1.0`), `NetworkMode='none'`, `ReadonlyRootfs=true`, `CapDrop=['ALL']`, `no-new-privileges`, `256 MiB` RAM, `1 vCPU`, `64` PIDs, `15s` timeout, read-only `:ro` subpath mount, `SANDBOX_DOCKER_RUNTIME=runsc` (`gVisor`) on a dedicated sandbox host, and zero local subprocess fallback.
4. **Secure Network Access & Credential Protection:**
   - Zero public IPs on compute/data nodes; zero inbound SSH (`22`) anywhere (SSM Session Manager only); IMDSv2 hop-limit `1`; TLS 1.2/1.3 enforced everywhere (ALB/Nginx edge, RDS `rds.force_ssl=1`, Redis `rediss://`, `sandbox-proxy` mTLS).
   - Structured log redaction in [logging.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/core/logging.py) (`_SENSITIVE_KEYS` + `_URI_CREDS_RE` regex scrubbing).
5. **Monitoring & Audit Logging:**
   - **Database Audit Trail:** Immutable `audit_logs` table recording tenant actions, approvals, rejections, rule changes, and logins.
   - **Infrastructure Audit Trail:** AWS CloudTrail (account-wide API audit), VPC Flow Logs (`ALL` traffic to KMS-encrypted CloudWatch Logs), and RDS connection/slow-query/lock-wait logs.
   - **Metrics & Alerting:** Private observability stack ([docker-compose.monitoring.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/docker-compose.monitoring.yml), [prometheus.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/prometheus.yml), [alert_rules.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/alert_rules.yml), [alertmanager.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/alertmanager.yml)) + Sentry (`send_default_pii=False`) + dead-man's-switch alert if no verified DB backup completes within `26h`.
6. **Backup & Log Retention Policies:**

| Artifact / Store | Hot / Standard Retention | Archive / Cold Retention | Total Retention | Encryption |
| :--- | :---: | :---: | :---: | :--- |
| **RDS Automated Snapshots & PITR WAL** | 30 days | N/A (managed PITR) | 30 days | KMS CMK (`AES-256`) |
| **S3 Logical `pg_dump -Fc` & WAL** | 30 days (`Standard`) | 60 days (`Standard-IA`) → 275 days (`Glacier`) | **365 days** | KMS CMK (`aws:kms`) + TLS-only |
| **S3 `/app/storage` Snapshots** | 30 days (`Standard`) | 150 days (`Standard-IA`) | **180 days** | KMS CMK (`aws:kms`) |
| **ElastiCache Redis Snapshots** | 7 days | — | **7 days** | KMS CMK |
| **Application, VPC Flow & Audit Logs** | 90 days (CloudWatch / Loki) | 275 days (S3 archive) | **365 days** | KMS CMK |

---

## Phase 3: Cost Estimation

> **Disclaimer:** Planning estimates in **USD** based on standard AWS `us-east-1` on-demand pricing as of late 2026. **Zero cloud resources have been purchased.** Savings Plans / 1-year Reserved Instances reduce compute and RDS costs by ~25–35%.

### 3.1 Initial / One-Time Infrastructure Costs

| Item | Description | Estimated One-Time Cost |
| :--- | :--- | :---: |
| **Domain Registration (if new)** | Annual `.com` / `.io` domain registration (Route 53 / Registrar) | \$12 – \$45 |
| **TLS Certificates (ACM)** | Public TLS 1.3 certificates for `app.` & `api.` via AWS ACM | \$0 |
| **Initial State & Registry Bootstrap** | S3 tfstate bucket, DynamoDB lock table, ECR initial image push (~2.1 GB total across 5 prod images) | < \$2 |
| **Pre-Cutover Load & Restore Verification** | ~4 hours running staging/canary soak test + restore drill before launch | \$5 – \$15 |
| **Total Initial Setup Cost** | | **\$17 – \$62** |

### 3.2 Monthly Recurring Infrastructure Budget (Lean Baseline vs. Multi-AZ HA)

| Cost Category | Profile A: Lean Single-Region (Est. / mo) | Profile B: Multi-AZ HA SLA (Est. / mo) | Detailed Drivers |
| :--- | :---: | :---: | :--- |
| **1. Monthly Hosting (Compute)** | **\$180 – \$255** | **\$390 – \$530** | **Lean:** `1 × c6i.2xlarge` (~\$245 on-demand or ~\$160 1yr RI) or `c6i.xlarge` + `1 × m6i.large` sandbox node (~\$70).<br>**HA:** `2 × c6i.2xlarge` + `2 × m6i.large` sandbox nodes. |
| **2. Managed PostgreSQL 16 (`pgvector`)** | **\$130 – \$175** | **\$340 – \$450** | **Lean:** `db.m6i.large` Single-AZ (~\$128) + `100 GiB` gp3 (~\$12) + snapshot/PITR storage + Performance Insights.<br>**HA:** `db.m6i.xlarge` Multi-AZ + `250 GiB` gp3. |
| **3. Managed Redis 7 (TLS)** | **\$50 – \$70** | **\$175 – \$230** | **Lean:** `cache.t4g.medium` single node (~\$49) + 7d snapshot storage.<br>**HA:** `cache.r6g.large` 2-node Multi-AZ replication group. |
| **4. Storage, EFS & Backups** | **\$20 – \$40** | **\$45 – \$90** | Encrypted EFS Elastic (`25–100 GiB`), EBS gp3 OS volumes (`150–300 GiB`), S3 KMS backups (`100–500 GiB`), KMS CMK (\$1/key + API calls). |
| **5. Networking, Edge LB & Monitoring** | **\$65 – \$110** | **\$135 – \$210** | ALB (\$16+LCU), NAT Gateway (1× \$33 vs 2× \$66 + data processing), WAFv2 (\$5+rules), `t3.small`/`t3.medium` Prometheus node (\$15–\$30), CloudWatch/VPC Flow Logs ingestion (\$10–\$30), Sentry Team (\$0–\$26). |
| **Subtotal (Fixed Cloud Infra)** | **\$445 – \$650 / mo** *(~\$345/mo w/ 1yr RI)* | **\$1,085 – \$1,510 / mo** *(~\$820/mo w/ 1yr RI)* | — |
| **6. Variable LLM API Usage** *(optional)* | **\$0 – \$80 / mo** | **\$80 – \$400 / mo** | Blueprint target `< \$0.08/PR` via tiered `gemini-2.5-flash` / `gemini-2.5-pro` routing + Redis `AnalysisCache`; **\$0** in deterministic-only mode. |
| **Total Estimated Monthly Budget** | **\$445 – \$730 / mo** | **\$1,165 – \$1,910 / mo** | |

### 3.3 Expected Scaling Costs (PR Volume Growth Model)

| Scale Tier | Monthly Volume | Compute + Sandbox | Data (RDS + Redis + Storage) | Monitoring & Edge | Variable LLM (`< \$0.08/PR`) | Total Est. Monthly Cost |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **1× Launch (Lean)** | ~1,000 PRs / mo | \$180 – \$255 | \$200 – \$285 | \$65 – \$110 | \$0 – \$80 | **\$445 – \$730 / mo** |
| **5× Growth (Multi-AZ HA)** | ~5,000 PRs / mo | \$390 – \$530 | \$560 – \$770 | \$135 – \$210 | \$150 – \$400 | **\$1,235 – \$1,910 / mo** |
| **20× Scale (Autoscaled)** | ~20,000 PRs / mo | \$950 – \$1,400 *(4–6 App + 4 Sandbox nodes)* | \$1,100 – \$1,600 *(RDS `2xlarge` + read replica + `r6g.xlarge`)* | \$250 – \$420 | \$600 – \$1,600 | **\$2,900 – \$5,020 / mo** |

---

## Phase 4: Provisioning Preparation & Artifact Inventory

All configuration templates and IaC blueprints are prepared in the repository without creating cloud resources or modifying DNS:

| Category | Artifact Path | Purpose |
| :--- | :--- | :--- |
| **Terraform IaC Blueprint** | [infrastructure/terraform/](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/terraform/README.md) | Modular AWS VPC, subnets, Security Groups, RDS PG 16 (`pgvector`), ElastiCache Redis 7 TLS, KMS, EFS, S3 backups, Secrets Manager shells, IAM roles, ALB/ACM (`enable_public_dns = false`), EC2/gVisor launch templates. |
| **Cloud Production Compose** | [docker-compose.prod.cloud.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/docker-compose.prod.cloud.yml) | Production container topology wired to Managed PostgreSQL & Managed Redis (`sandbox-proxy` mTLS + `gVisor runsc` + loopback-bound Nginx). |
| **Managed Env Template** | [production.managed.env.example](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/env/production.managed.env.example) | Fail-closed (`replace-with-*`) env template for RDS `?sslmode=require`, ElastiCache `rediss://`, `SANDBOX_DOCKER_RUNTIME=runsc`, and S3/KMS backup vars. |
| **Monitoring Stack** | [docker-compose.monitoring.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/docker-compose.monitoring.yml), [prometheus.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/prometheus.yml), [alert_rules.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/alert_rules.yml), [blackbox.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/blackbox.yml), [alertmanager.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/monitoring/alertmanager.yml) | Loopback/mgmt-network Prometheus, Alertmanager, Blackbox, PostgreSQL, Redis, and Celery exporters. |
| **Database & Backup Scripts** | [prod-bootstrap.sql](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/prod-bootstrap.sql), [postgresql.prod.conf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/postgresql.prod.conf), [backup_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/backup_postgres.sh), [restore_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/restore_postgres.sh), [backup_storage.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/backup_storage.sh), [archive_wal.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/archive_wal.sh) | Least-privilege role bootstrap, RLS assertions, encrypted backups, and safe restore verification. |
| **Edge, Secrets & Runbooks** | [sentinel.prod.conf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/nginx/sentinel.prod.conf), [SECRETS_MANAGEMENT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/secrets/SECRETS_MANAGEMENT.md), [MIGRATION_AND_ROLLBACK.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/MIGRATION_AND_ROLLBACK.md), [PRODUCTION_DEPLOYMENT_CHECKLIST.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/PRODUCTION_DEPLOYMENT_CHECKLIST.md) | TLS edge proxy, credential lifecycle, migration rollback, and operational cutover checklist. |

---

## Provisioning Checklist (Do Not Execute Until Approved)

### Pre-Provisioning Gate
- [ ] **Explicit Human Approval Granted** for target cloud account, region, sizing tier (`lean` vs `ha`), and estimated monthly budget.
- [ ] Confirm separate AWS Account / Project from Staging (`zero` shared credentials, networks, domains, or storage).
- [ ] Confirm target production domain (`prod_root_domain`) and corporate VPN CIDR (`admin_vpn_cidrs`).

### Step A: Account, State & Network Foundation
- [ ] Create dedicated encrypted S3 state bucket + DynamoDB lock table; configure `backend "s3"` in [versions.tf](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/terraform/versions.tf).
- [ ] Populate `terraform.tfvars` from [terraform.tfvars.example](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/terraform/terraform.tfvars.example) keeping `enable_public_dns = false` and `expose_public_ingress = false`.
- [ ] Provision KMS CMK, VPC `10.20.0.0/16`, 4 subnet tiers, VPC Flow Logs, Security Groups, EFS, and S3 backup bucket (`terraform apply`).

### Step B: Secrets, Managed Data Stores & Bootstrap
- [ ] Generate unique 256-bit cryptographic secrets (`JWT_SECRET_KEY`, `sentinel_app` pw, `sentinel_migrator` pw, `REDIS_PASSWORD`, `GITHUB_WEBHOOK_SECRET`, internal mTLS CA/certs) and store in AWS Secrets Manager (`sentinel/prod/*`).
- [ ] Provision Managed RDS PostgreSQL 16 (`pgvector`) and Managed ElastiCache Redis 7 (TLS + `noeviction`).
- [ ] Execute [prod-bootstrap.sql](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/database/prod-bootstrap.sql) against RDS; verify `sentinel_app` reports `rolsuper = f`, `rolbypassrls = f` and helper functions are owned by `sentinel_migrator`.

### Step C: Container Registry, Compute & Sandbox Isolation
- [ ] Build & push pinned `:0.1.0` images (`frontend`, `api`, `worker`, `sandbox`, `sandbox-proxy`) to private ECR with vulnerability scanning enabled (`0` High/Critical CVEs).
- [ ] Provision App/Worker ASG and Dedicated Sandbox ASG (`gVisor runsc` installed, IMDSv2 hop-limit `1`, `SANDBOX_SCRATCH_VOLUME` mounted via EFS).
- [ ] Run `migrate` one-shot job (`alembic upgrade head`) and confirm single head revision.
- [ ] Start `sandbox-proxy`, `api`, `worker`, `frontend`, and private monitoring stack (`prometheus` + `alertmanager` + exporters).

### Step D: Internal Verification & Backup Drill (Before Public Exposure)
- [ ] Verify `Settings.validate_production_security()` exits `0` without printing secrets.
- [ ] Verify private `/api/v1/health` reports `database: "connected"`, `redis: "connected"`, `sandbox.available: true`, `sandbox.container_isolated: true`.
- [ ] Run initial [backup_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/backup_postgres.sh) + [restore_postgres.sh](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/backup/restore_postgres.sh) into `sentinel_ai_restore_test` and confirm Alertmanager + backup dead-man's-switch alerts fire cleanly.

### Step E: Approval-Gated Public DNS & Cutover
- [ ] Obtain **second explicit sign-off** to enable public ingress.
- [ ] Set `enable_public_dns = true` and `expose_public_ingress = true`, validate ACM TLS 1.3 certificates, create `app.` and `api.` DNS records, and execute final smoke checks per [PRODUCTION_DEPLOYMENT_CHECKLIST.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/PRODUCTION_DEPLOYMENT_CHECKLIST.md).
