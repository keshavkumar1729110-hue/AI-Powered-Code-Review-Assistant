# Sentinel AI — Commercial Feature Gap Analysis & Development Roadmap

**Document ID:** `TASK-15-COMMERCIAL-ROADMAP`  
**Date:** 2026-12-19  
**Baseline Version:** `0.1.0` | **Alembic Head:** `0002_harden_rls_policies`  
**Source Audit:** [SENTINEL_AI_COMMERCIAL_FEATURE_AUDIT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/SENTINEL_AI_COMMERCIAL_FEATURE_AUDIT.md)  
**Budget Constraint:** **₹0 infrastructure budget** (open-source, self-hosted, and free-tier options only; no paid external services purchased)  
**Phase Status:** Planning only — **no source code modified, no credentials exposed, no deployments executed.**

> [!IMPORTANT]
> **Approval Gate:** Per Task 15 requirements, zero code or configuration changes have been made. Implementation begins only after explicit approval of the roadmap and task order below.

---

## Executive Summary

Cross-referencing [SENTINEL_AI_COMMERCIAL_FEATURE_AUDIT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/SENTINEL_AI_COMMERCIAL_FEATURE_AUDIT.md) against direct verification of the repository (`backend/`, `ai/`, `engines/`, `integrations/`, `frontend/`, `infrastructure/`, `tests/`), this roadmap evaluates **21 commercial features** across the four target tiers (**Starter**, **Professional**, **Business**, **Enterprise**), plus a cross-reference to **Priority Support Infrastructure** from the baseline audit.

### Readiness Snapshot (21 Task-15 Features)

| Classification | Count | % | Features |
| :--- | :---: | :---: | :--- |
| **A — Fully implemented & verified** | **4** | 19.0% | Bug detection *(Python)*, Code quality analysis *(Python)*, Multi-file analysis *(Python)*, Team dashboard |
| **B — Implemented, not fully tested** | **3** | 14.3% | Review history, Audit logs, Role-based access control *(confirmed `VIEWER` bug)* |
| **C — Partially implemented** | **7** | 33.3% | Security vulnerability analysis, Fix recommendations, Centralized reports, Team management, Usage analytics, Organization management, Advanced security policies |
| **D — Not implemented** | **3** | 14.3% | Monthly usage limits, Custom integrations, Custom onboarding |
| **E — Requires external service / infra** | **4** | 19.0% | Basic AI code reviews, Advanced AI code reviews, GitHub repository integration, Private deployment |

*(Note: Audit item #14, **Priority support infrastructure** — `D`, is tracked as a cross-reference under Business Tier below so nothing from the audit is dropped.)*

### Top 5 Commercial Blockers Verified Directly in Code
1. **No live LLM runtime or `LLM_BASE_URL` setting:** All 6 LLM/GitHub env vars are `EMPTY`; `OpenAICompatibleProvider` accepts `base_url` ([provider.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/model_router/provider.py#L132)), yet `_build_provider_from_settings()` ([provider.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/model_router/provider.py#L299-L309)) never passes it and `Settings` ([config.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/core/config.py#L56-L60)) has no `llm_base_url` field — blocking ₹0 local Ollama/vLLM or free OpenAI-compatible endpoints.
2. **Confirmed `VIEWER` RBAC bug (14 read endpoints blocked):** Across all **28** `require_org_role(...)` route handlers in 10 backend routers, **zero** use `OrgRole.VIEWER` (rank `1`). Every read-only `GET` endpoint (excluding `ADMIN`-only audit logs) enforces `OrgRole.MEMBER` (rank `2`), returning HTTP `403` to `viewer` accounts.
3. **No plan-tier alignment, entitlements, or monthly quota enforcement:** `Organization.plan_tier` only permits `free | pro | enterprise` ([organizations.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/organizations.py#L22)) — misaligned with `starter | professional | business | enterprise` — and is never checked on `POST /api/v1/reviews` or `POST /api/v1/webhooks/github`.
4. **Single-tenant GitHub wiring & missing OAuth/App flows:** `get_github_client()` ([webhooks.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/webhooks.py#L47-L49)) instantiates a single server-wide `GITHUB_TOKEN`. GitHub OAuth login ([router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/authentication/router.py#L149-L157)) returns `503`/`400`, and no GitHub App installation callback, token minting, repo picker, or Check Runs CI gate exists.
5. **Commercial governance, reporting, and usage-analytics gaps:** `backend/analytics/router.py` reports code quality metrics only (no token/cost/quota/seat analytics); `backend/reviews/exporter.py` exports single-review Markdown/JSON only (no org-wide CSV/SARIF/PDF); `audit_logs` has no DB append-only trigger and misses `PATCH /rules/{id}`, `PATCH /learnings/{id}`, and failed-login events; `pip-audit` is already declared in [requirements-worker.txt](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/requirements-worker.txt#L3) but never called in [orchestrator.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/orchestrator.py).

### ₹0 Infrastructure Strategy Summary

Every external dependency in this roadmap has a **₹0-cost** primary path (self-hosted open-source or verified free tier), with optional paid upgrades deferred until commercial revenue justifies them:

| Capability | ₹0 Primary Implementation Path | Optional Future Paid Path |
| :--- | :--- | :--- |
| **LLM Inference** | Local **Ollama** / **vLLM** via `LLM_BASE_URL` (OpenAI-compatible) or free-tier **Gemini API** (`GeminiProvider` already implemented) | OpenAI / Anthropic / Azure OpenAI paid tiers |
| **Database & Vector Search** | Self-hosted **PostgreSQL 16 + pgvector + pgcrypto** (already in Docker Compose) | Managed RDS PG16 / Supabase Pro |
| **Queue, Cache & Replay Guard** | Self-hosted **Redis 7** (already in Docker Compose) | Managed ElastiCache / Upstash |
| **SAST & SCA Scanning** | **Ruff**, **Bandit**, **Semgrep** (offline OSS rules), **`pip-audit`** (already in `requirements-worker.txt`) | Commercial SAST rulepacks / Snyk |
| **GitHub Integration & Dev Webhooks** | Free **GitHub App** + free **Cloudflare Tunnel** (local/staging HTTPS webhook ingress) | Dedicated production domain + ingress |
| **Transactional Email (Invites/Reports)** | **Mailpit** (local/staging dev SMTP sink) + generic `smtplib`/STARTTLS adapter (compatible with free SMTP relays) | Amazon SES / Resend / Postmark |
| **PDF Reports** | Free Python library (**ReportLab** / **WeasyPrint**) or client print stylesheet | Managed document generation service |
| **Enterprise SSO (OIDC/SAML)** | Generic OIDC/SAML 2.0 adapter tested against self-hosted **Keycloak** container | Okta / Entra ID customer-provided IdP |
| **Billing / Subscription Metering** | Internal entitlement engine + manual/admin plan assignment + webhook-ready interface | **Stripe** / **Razorpay** live merchant billing |
| **Support & Escalation** | Built-in PostgreSQL `support_tickets` table + `/support` UI + email/webhook alerts | Zendesk / Intercom / Linear |
| **Monitoring, Alerting & Backups** | Self-hosted **Prometheus + Alertmanager + Grafana** + existing backup shell scripts (`infrastructure/backup/`) | CloudWatch / Datadog / S3 Object Lock |
| **Sandbox Isolation & TLS** | Existing Docker + `sentinel-sandbox-proxy` mTLS with self-signed CA certs (`infrastructure/certs/`) | Managed HSM / KMS / gVisor cloud nodes |

---

## PHASE 1: Feature Gap Analysis (All 4 Commercial Tiers)

### Reconciliation Note on Baseline Audit
- Task 15 evaluates **Usage analytics** under Business (not present as a standalone row in `SENTINEL_AI_COMMERCIAL_FEATURE_AUDIT.md`, where #14 was **Priority support infrastructure**) and **Advanced security policies** under Enterprise (partially covered under #17 Organization-level controls in the baseline audit).
- Both features were audited directly against repository source files during this task so every status below is factually grounded.
- **No mock or deterministic-fallback feature is counted as completed AI capability.**

---

### Tier 1: STARTER

| # | Feature | Audit Status | Verified Existing Capability | Concrete Commercial Gaps |
| :---: | :--- | :---: | :--- | :--- |
| 1 | **Basic AI code reviews** | **E** | `POST /api/v1/reviews`, `GET /api/v1/reviews/{id}` ([reviews/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py)), `execute_python_review()` ([orchestrator.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/orchestrator.py)), `OpenAICompatibleProvider` / `AnthropicProvider` / `GeminiProvider` / `DisabledLLMProvider` ([provider.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/model_router/provider.py)), `report_agent.py`. | `LLM_API_KEY` is empty; runtime falls back to `deterministic_fallback` (0 LLM tokens). `Settings` lacks `llm_base_url`, preventing ₹0 local Ollama/vLLM or custom OpenAI-compatible endpoints. Live AI review quality, latency, and token accuracy are unverified. Python-only (`.py` / `.zip`). |
| 2 | **Bug detection** | **A** *(Python only)* | `python_ast.py` (syntax, bare `except:`, duplicate dict keys, mutable defaults), `ruff_runner.py` (`E,W,F,B,BLE,S,SIM,UP`), `bug_analyst.py`, `verification_agent.py`. Verified by `test_stage2_engines.py`, `test_stage2_reviews_api.py`, `test_python_benchmark.py`, `test_task7_benchmark.py`. | Python-only. Semantic logic bugs beyond AST/Ruff require live LLM. Duplicate-code detection is missing (`0.0` recall in benchmark report). Deterministic `F1 ≈ 0.71`. |
| 3 | **Code quality analysis** | **A** *(Python only)* | `complexity.py` (McCabe threshold `10`), `static_perf.py` (nested loops, N+1 heuristics, blocking calls in `async def`), `ruff_runner.py`, `code_quality_analyst.py`, `test_analyst.py`, `compute_quality_score()`. Verified by unit + integration tests. | Python-only. No token-based code-duplication detector. `TestAnalystAgent` uses static AST call matching rather than runtime coverage. |
| 4 | **Monthly usage limits** | **D** | Only unrelated fixed-window burst limiters exist in [rate_limit.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/core/rate_limit.py) (`auth`: 10/60s, `chat`: 20/60s). `Organization.plan_tier` is an inert `free \| pro \| enterprise` string ([organizations.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/organizations.py#L22)). | Zero monthly review counters, seat/repo caps, token budgets per plan, entitlement guards, quota error responses (`402`/`429`), usage API, or frontend usage meter / upgrade prompt. Tier names do not match `starter \| professional \| business \| enterprise`. |

**Starter Verdict:** **NOT READY** for commercial billing (`1 × E`, `2 × A`, `1 × D`). Static Python core is solid, but live AI review execution and monthly quota enforcement are mandatory launch blockers.

---

### Tier 2: PROFESSIONAL

| # | Feature | Audit Status | Verified Existing Capability | Concrete Commercial Gaps |
| :---: | :--- | :---: | :--- | :--- |
| 5 | **Advanced code reviews** | **E** | 8-agent pipeline (`ai/agents/pipeline.py`), tiered `fast`/`reasoning` routing with 40,000-token cap ([provider.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/model_router/provider.py#L30)), nonce prompt hardening (`ai/prompts/security.py`), `AnalysisCache` (`ai/cache.py`), custom rules/learnings injection ([rules_engine.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/rules_engine.py)), AI Assistant (`backend/assistant/router.py`). | Live LLM reasoning & live assistant chat unverified (`LLM_API_KEY` empty). `Learning.embedding` (`EmbeddingVector(1536)` at [models.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/models.py#L527)) is never generated, stored, or queried via `pgvector`. `CoordinatorAgent` caps LLM prioritization at 20 files ([coordinator.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/coordinator.py#L57)). No tier entitlement gate locking Pro features. |
| 6 | **Security vulnerability analysis** | **C** | `bandit_runner.py` (CWE/OWASP mapping), `secret_scanner.py` + `redaction.py`, `semgrep_runner.py` (offline cached rules), Ruff `S*`, `security_analyst.py`, `security/page.tsx`. | **No SCA / dependency CVE scanning** in `orchestrator.py` (even though `pip-audit>=2.7.0` is already listed in [requirements-worker.txt](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/requirements-worker.txt#L3)). Python-only (no JS/TS/Go/Java/Dockerfile/IaC). No inter-procedural taint analysis. `semgrep` silently skipped if CLI missing locally. [security/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/security/page.tsx) lacks severity/category filters, search, status triage, and bulk dismiss. |
| 7 | **Multi-file analysis** | **A** *(Python only)* | Multi-file `.zip`/`.py` ingestion with zip-slip/symlink/size guards (`ingestion.py`), import dependency graph + DFS cycle detection + fan-in (`dependency_graph.py`), `architecture_analyst.py`, `graph_builder.py` (call graph, CFG, intra-procedural data-flow), `treesitter_parser.py`, React Flow visualizer (`visualizer/page.tsx`). | Python-only. Cross-file / inter-procedural taint propagation not implemented. `CoordinatorAgent` limits LLM pass to top 20 prioritized files. |
| 8 | **Fix recommendations** | **C** | Deterministic AST-safe patches for **6 Python patterns** in [fix_generator.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/testing/fix_generator.py) (bare `except:`, single-line mutable defaults, `subprocess shell=True`, `eval(`, hardcoded secret, blocking `time.sleep(` in `async def`), optional LLM synthesis, `patch_applier.py`, fail-closed Docker sandbox runner + mTLS proxy, Celery verification polling in UI. | Only 6 hardcoded fix templates work without an LLM. Live `_try_llm_fix_synthesis` unverified. No UI button to invoke existing `POST /findings/{id}/fixes`. No downloadable `.patch`/`.diff` bundle, no GitHub PR suggestion block or approval-gated branch commit. Sandbox requires Docker + proxy runtime (`container_isolated=False` in bare hosts). |
| 9 | **GitHub repository integration** | **E** | Paginated REST v3 client (`integrations/github/client.py`), constant-time HMAC-SHA256 verification + 24h Redis replay guard (`integrations/github/webhook.py`), idempotent PR summary/inline comment publisher (`integrations/github/publisher.py`), `POST /webhooks/github`, `POST /reviews/{id}/publish-github`, `POST /repositories/connect`, `repositories/page.tsx`. | All 5 GitHub env vars are `EMPTY`. Single global `GITHUB_TOKEN` ([webhooks.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/webhooks.py#L47-L49)) — not multi-tenant. GitHub OAuth login returns `503`/`400` ([router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/authentication/router.py#L149-L157)). No GitHub App install callback, short-lived installation token minting, repo picker UI, auto-webhook setup, or GitHub Check Runs CI status gates. Analyzes changed `.py` files only (no baseline repo indexing). |

**Professional Verdict:** **NOT READY** (`2 × E`, `1 × A`, `2 × C`). Multi-file Python analysis works well; SCA integration, Fix UX, multi-tenant GitHub App/OAuth, and live LLM verification are required.

---

### Tier 3: BUSINESS

| # | Feature | Audit Status | Verified Existing Capability | Concrete Commercial Gaps |
| :---: | :--- | :---: | :--- | :--- |
| 10 | **Team dashboard** | **A** | Org/repo KPIs, severity/category/verification breakdowns, CWE counts, fix acceptance & verification rates, latency min/max/p50/p95, daily trends ([analytics/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/analytics/router.py)), `overview-view.tsx`, `analytics/page.tsx`. | Org- and repo-level only (no sub-team or per-developer dashboards). No automated Playwright E2E tests. `VIEWER` role currently gets `403` due to RBAC bug. |
| 11 | **Centralized reports** | **C** | Single-review Markdown and JSON export via `GET /api/v1/reviews/{id}/export?format=markdown\|json` ([exporter.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/exporter.py), [reviews/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py#L356-L379)). | No org-wide or cross-repository report export. No CSV, SARIF, or PDF formats. No `/reports` hub page or persisted report archive table. No scheduled/recurring report delivery. No compliance report templates (SOC 2 / ISO 27001 / OWASP executive pack). |
| 12 | **Team management** | **C** | `GET/POST /api/v1/organizations/current/members` ([organizations.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/organizations.py#L111-L189)), add registered user by email + role in [settings/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/settings/page.tsx). | Cannot invite unregistered users (`404` at `organizations.py:150`). No email invite tokens, expiry, revoke, or acceptance flow. No `PATCH` (role change) or `DELETE` (member removal) endpoints or UI. No ownership transfer or last-owner protection. No seat-count enforcement. No sub-teams/groups. |
| 13 | **Review history** | **B** | Backend `GET /api/v1/reviews` supports `page`, `limit`, `repository_id` ([reviews/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py#L280-L331)); recent 15 reviews embedded in `GET /analytics/overview`. | `sentinelApi.listReviews()` ([api.ts](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/services/api.ts#L578-L581)) accepts **zero** pagination/filter arguments — UI shows only the first 20 rows. No filter by `status`, `source_type`, `repository_id`, date range, or `triggered_by_user_id`. No integration tests for multi-page pagination or `repository_id` filtering. `Organization.retention_days` is never enforced. |
| 14 | **Usage analytics** *(Task 15 addition)* | **C** | `Review.token_usage` stores per-review JSON (`mode`, `budget_tokens`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `calls`, `models_used` via [provider.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/model_router/provider.py#L54-L63)). `GET /api/v1/analytics/overview` tracks engineering metrics (review volume, findings, latency). | **No commercial usage analytics endpoint or UI:** zero aggregation of LLM prompt/completion tokens over time, estimated cost per model/repo/user, quota utilization %, active seats vs seat limit, repository count vs repo limit, assistant chat message volume, webhook delivery count, or fix sandbox compute minutes (`TestRun.duration_ms`). No CSV export of usage data. |
| *ref* | *Priority support infrastructure (Audit #14)* | **D** | None anywhere in codebase. | No `/support` UI, ticket API, SLA priority tagging by plan tier, or escalation notifications. *(Addressed in P1 via zero-cost internal PostgreSQL ticket queue + webhook/email alert.)* |

**Business Verdict:** **NOT READY** (`1 × A`, `1 × B`, `3 × C`, plus Audit #14 `D`). Team dashboard is strong, but reports, team lifecycle, usage analytics, review history UX, and support infrastructure need completion.

---

### Tier 4: ENTERPRISE

| # | Feature | Audit Status | Verified Existing Capability | Concrete Commercial Gaps |
| :---: | :--- | :---: | :--- | :--- |
| 15 | **Private deployment** | **E** | Hardened prod Dockerfiles (`Dockerfile.{api,worker,frontend,sandbox,sandbox-proxy}.prod`), Compose files (`docker-compose.prod.yml`, `docker-compose.prod.cloud.yml`), Terraform blueprints (`infrastructure/terraform/`), non-superuser DB bootstrap (`prod-bootstrap.sql`), Nginx config, mTLS sandbox proxy, backup scripts, Prometheus/Alertmanager configs. | Zero production/cloud environments provisioned or deployed. No Kubernetes manifests / Helm chart. No `LLM_BASE_URL` setting for private Ollama/vLLM endpoints. No automated air-gapped image/offline-bundle packager or license-check utility. Backup/restore drills and Prometheus alerts not live-verified on target private host. |
| 16 | **Custom integrations** | **D** | GitHub PR webhooks only. `RepoProvider` enum ([models.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/models.py#L37-L42)) declares `gitlab`, `bitbucket`, `ado` placeholders with zero clients, handlers, or UI options. | No org-scoped API keys / PATs (hashed, scoped, revocable) for CI/CD integration. No outbound generic signed webhook subscriptions with retry/delivery logs. No GitLab/Bitbucket/ADO adapters. No Slack/Teams/Jira/Linear notification integrations. No `/integrations` management UI. |
| 17 | **Organization management** | **C** | `Organization` model (`name`, `slug`, `plan_tier`, `retention_days`, `vector_indexing_enabled`), `GET/POST /api/v1/organizations`, PostgreSQL `FORCE ROW LEVEL SECURITY` ([0002_harden_rls_policies.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/migrations/versions/0002_harden_rls_policies.py)), org switcher in `app-shell.tsx`. | No `PATCH /api/v1/organizations/current` or `DELETE /api/v1/organizations/current` endpoint or UI. `retention_days` and `vector_indexing_enabled` are stored/returned only — never editable or enforced by runtime jobs. No domain verification, org-level BYOK LLM config, or data-residency metadata. |
| 18 | **Role-based access control** | **B** | 5-tier hierarchy (`viewer < member < reviewer < admin < owner`) in [dependencies.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/authentication/dependencies.py#L18-L24), applied across 28 handlers in 10 routers + PostgreSQL RLS. | **Confirmed Bug:** Zero handlers use `OrgRole.VIEWER` — all **14** non-admin `GET` read endpoints block `viewer` with `403`. Missing 5-role × endpoint RBAC integration test matrix. No member role update/delete API. Frontend does not gate/disable buttons by active user role. No per-repository ACLs, custom roles, or SSO/SCIM group mapping. |
| 19 | **Audit logs** | **B** | `record_audit_log()` ([audit.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/core/audit.py)), `AuditLog` table, `GET /api/v1/organizations/current/audit-logs` (`ADMIN+`, paginated), Settings UI viewer. | Immutability is convention only — no PostgreSQL append-only trigger or `REVOKE UPDATE, DELETE` on `audit_logs`. Missing events for `PATCH /rules/{id}`, `PATCH /learnings/{id}`, failed logins, token refreshes, and org/member edits. No `403` RBAC or pagination tests. UI lacks pagination, action/actor/date filters, IP/details drawer, and CSV/JSON/SIEM export. |
| 20 | **Advanced security policies** *(Task 15 addition)* | **C** | **Code-level policies exist** in [rules_engine.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/rules_engine.py): `AST_POLICY` (forbidden calls/imports, max function lines, regex), `SEMGREP_YAML`, `NATURAL_LANGUAGE_GUIDELINE`, `QUALITY_GATE` (`block_severity`, `min_quality_score`, `max_findings`). Also JWT revocation, Redis rate limiting, prompt-injection nonce hardening, secret redaction, and mTLS sandbox proxy. | **Tenant/platform security policies are missing:** no enforced TOTP MFA (`User` has no MFA columns), no org IP allowlist (CIDR), no configurable session lifetime / password policy, no org-level external-LLM egress block (`allow_external_llm=false` / local-only mode), no SAML/OIDC SSO enforcement, no API security headers middleware (HSTS/CSP/X-Frame-Options/nosniff in [main.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/main.py)), no automated `retention_days` purge worker, and `QUALITY_GATE` violations are **not** wired to block GitHub PR merges via Check Runs. |
| 21 | **Custom onboarding** | **D** | Only self-serve `POST /api/v1/auth/register` ([router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/authentication/router.py#L90-L139)) creating a personal workspace. *(Note: `frontend/app/roadmap/page.tsx` is a static module directory, not an onboarding wizard.)* | No persisted onboarding checklist/progress API, guided setup wizard UI (Connect Repo → Set Rules → First Review → Invite Team), sample Python demo project seeder, enterprise tenant provisioning CLI/script, or SSO/SCIM onboarding playbook automation. |

**Enterprise Verdict:** **NOT READY** (`1 × E`, `2 × B`, `2 × C`, `2 × D`). Foundational multi-tenancy (PostgreSQL `FORCE RLS`), production blueprints, and code-level policy engine exist, but governance, immutability, RBAC `VIEWER` fix, tenant security policies, integrations, and onboarding are incomplete.

---

## PHASE 2: Technical Requirements (Feature-by-Feature)

Every non-`A` feature (plus language/coverage extensions for `A` features) is broken down across all **7 required dimensions**. All external dependencies specify a **₹0 primary option**.

### 1. Basic & Advanced AI Code Reviews (Features #1 & #5) — Status `E`
- **Frontend:** Show active AI mode badge (`llm:ollama` / `llm:gemini` / `deterministic_fallback`) on `/reviews/[id]` and `/assistant`; surface clear notice when org disables external LLM or quota is exhausted; gate Pro-only specialist tabs / assistant behind plan entitlements.
- **Backend APIs:** Expose active provider mode & health (non-secret: provider name, model tier, reachable boolean) in `GET /api/v1/health`; pass entitlement feature flags (`ai_multi_agent`, `ai_assistant`, `custom_rules`) in `GET /api/v1/auth/me` and `/organizations`.
- **Database Schema:** No mandatory new tables for core LLM enablement; reuse `Review.token_usage` and add `organization_settings.llm_mode` (`inherit | local_only | disabled | byok`) if combined with #20. For `Learning.embedding` semantic retrieval (P3), add pgvector `HNSW` index on `learnings.embedding` (`vector(1536)` or configurable dim matching local embedding model, e.g., `768`/`384`).
- **AI Engine:**
  - Add `llm_base_url: str = ""` to `Settings` ([config.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/core/config.py#L56-L60)) and pass it to `OpenAICompatibleProvider(api_key, base_url=...)` ([provider.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/model_router/provider.py#L309)).
  - Allow empty `api_key` when `llm_base_url` points to an explicit local loopback/internal host (e.g., Ollama at `http://ollama:11434/v1` or `http://host.docker.internal:11434/v1`).
  - Make `CoordinatorAgent` file cap configurable via `Settings.llm_max_prioritized_files` (default `20`, raised for Pro/Business/Enterprise).
  - Add prompt/response latency telemetry and structured retry with exponential backoff on HTTP `429`/`503`.
- **Security:** Keep SSRF protection on `llm_base_url` (admin-only env var or allowlisted private CIDR for BYOK); never log prompts containing unredacted secrets or API keys; retain nonce prompt-injection boundaries (`ai/prompts/security.py`).
- **Testing:** Unit tests for `llm_base_url` routing and local-no-key Ollama mode; live smoke test against free-tier Gemini or local Ollama verifying non-empty grounded findings, line-bound citations, and accurate `token_usage` counts; benchmark regression comparing deterministic vs LLM F1/latency.
- **External Dependencies (₹0):** Local **Ollama** (`qwen2.5-coder` / `llama3.1`) or free-tier **Google Gemini API**; Redis 7 (already local) for `AnalysisCache`.

### 2. Monthly Usage Limits & Plan Entitlements (Feature #4) — Status `D`
- **Frontend:** Add usage progress bar & quota warnings (80% / 100%) in `app-shell.tsx` and `/settings`; build plan/quota overview card showing tier (`Starter | Professional | Business | Enterprise`), reviews used/limit, seats used/limit, repos used/limit, and upgrade request button (no paid checkout needed for ₹0 launch).
- **Backend APIs:**
  - `GET /api/v1/organizations/current/usage` (returns current `YYYY-MM` period counters, limits, entitlement flags, reset date).
  - `GET /api/v1/plans` (public/authenticated catalog of plan tiers & entitlements).
  - Enforce atomic quota checks inside `POST /api/v1/reviews` (`reviews/router.py`), `POST /api/v1/webhooks/github` (`webhooks.py`), `POST /api/v1/repositories/connect` (`repositories/router.py`), and `POST /api/v1/organizations/current/members` (`organizations.py`), returning HTTP `429` (or `402` for plan feature gate) with machine-readable error code (`quota_exceeded`, `seat_limit_reached`, `feature_not_in_plan`).
  - `PATCH /api/v1/admin/organizations/{org_id}/plan` (internal/platform admin or CLI script for ₹0 manual tier upgrades prior to payment processor integration).
- **Database Schema (Alembic `0003_*`):**
  - Align `Organization.plan_tier` default/enum to `starter | professional | business | enterprise` (backward-compatible mapping: `free → starter`, `pro → professional`, `enterprise → enterprise`).
  - New `plan_definitions` table (`slug PK`, `monthly_review_limit`, `max_seats`, `max_repositories`, `max_files_per_review`, `retention_days`, `monthly_token_budget`, `features_json`).
  - New `organization_usage_periods` table (`id`, `organization_id FK`, `period_key VARCHAR(7)` e.g. `'2026-12'`, `reviews_count`, `pr_reviews_count`, `tokens_prompt`, `tokens_completion`, `sandbox_duration_ms`, `assistant_messages_count`, `updated_at`), `UNIQUE(organization_id, period_key)`, **RLS enabled & forced**.
  - Optional future `billing_events` table (stubbed webhook idempotency schema only; no paid gateway wired in ₹0 phase).
- **AI Engine:** Read `monthly_token_budget` and per-review `token_budget` from org plan entitlements; fall back cleanly to deterministic mode when LLM token budget is hit (instead of failing review).
- **Security:** Use atomic SQL `UPDATE ... SET reviews_count = reviews_count + 1 WHERE reviews_count < :limit RETURNING ...` (prevents TOCTOU race conditions under parallel PR webhooks); enforce RLS on `organization_usage_periods`; audit log plan changes.
- **Testing:** Unit tests for entitlement resolution and legacy tier migration (`free → starter`, `pro → professional`); concurrency integration test submitting simultaneous reviews at `limit - 1`; webhook quota-exceeded graceful handling test; UI badge/error state verification.
- **External Dependencies (₹0):** PostgreSQL 16 + Redis 7 only. *(Payment processor like Stripe/Razorpay explicitly deferred until post-launch revenue.)*

### 3. Security Vulnerability Analysis (Feature #6) — Status `C`
- **Frontend:** Upgrade [security/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/security/page.tsx) with severity/category/engine/status filter dropdowns, CWE/file search input, pagination, quick-triage actions (`Accept`, `Dismiss / False Positive`, `Create Learning`), and a **Dependencies / SCA** tab.
- **Backend APIs:** Extend `GET /api/v1/findings` with `search`, `repository_id`, `cwe_id`, and `engine` query params (plus bulk triage endpoint `POST /api/v1/findings/bulk-status` gated at `REVIEWER+` with audit logging).
- **Database Schema:** Reuse `Finding` (`category="dependency_vulnerability"`, `cwe_id`, `owasp_category`) and `Evidence` (`EvidenceSourceType.DEPENDENCY` already exists in [models.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/models.py#L101)!).
- **AI Engine / Scanners:**
  - Add `engines/security_analysis/sca_runner.py` invoking **`pip-audit --format json`** (already listed in [requirements-worker.txt](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/requirements-worker.txt#L3)) against discovered `requirements*.txt` / `pyproject.toml` / `poetry.lock` / `uv.lock`, with offline OSV cache support & graceful skip when offline/absent.
  - Wire `sca_runner` into [orchestrator.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/orchestrator.py#L142-L157).
  - Add explicit diagnostic logging/metric flag in `Review.token_usage.scanners_executed` so skipped tools (`semgrep`, `pip-audit`) are visible rather than silently ignored.
  - P3: Multi-language SAST rulepacks (Semgrep JS/TS/Go/Java/Dockerfile/YAML) and inter-procedural taint graph.
- **Security:** Run `pip-audit` with timeout (`30s`), `--disable-pip` or isolated tempdir, no arbitrary `setup.py` execution; redact any embedded PyPI index credentials from lockfiles; keep secret scanner redaction active.
- **Testing:** Unit tests with mocked `pip-audit` JSON output + vulnerable fixture `requirements.txt`; integration test confirming `dependency_vulnerability` findings persist with `EvidenceSourceType.DEPENDENCY` and appear in `/security`; RBAC test for `bulk-status`.
- **External Dependencies (₹0):** `pip-audit` (PyPI OSS, Apache-2.0, already in `requirements-worker.txt`), free **OSV.dev** vulnerability DB API (no API key required) or cached local DB dump; OSS Semgrep rules (already bundled in prod worker Dockerfile).

### 4. Fix Recommendations (Feature #8) — Status `C`
- **Frontend:** Add **"Generate Fix"** button on findings without a fix in `/reviews/[id]` (wiring existing `POST /api/v1/findings/{id}/fixes`); add **"Download `.patch`"** and **"Copy GitHub Suggestion"** actions on `diff-viewer.tsx` and `/verification`; surface clear `container_isolated` verification badge distinguishing mock/skipped vs real sandbox-verified runs.
- **Backend APIs:**
  - `GET /api/v1/fixes/{fix_id}/download` (returns `text/x-diff` attachment with secret redaction).
  - `GET /api/v1/reviews/{review_id}/fixes/bundle` (returns combined `.patch` or `.zip` of approved fixes).
  - Optional P3: `POST /api/v1/fixes/{fix_id}/apply-github-pr` (approval-gated `REVIEWER+`, creates branch + commit via GitHub Contents/Git Trees API).
- **Database Schema:** Add optional `generation_source VARCHAR(32)` (`template | llm`) and `patch_sha256` column to `SuggestedFix` for traceability.
- **AI Engine:** Expand deterministic AST templates in [fix_generator.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/testing/fix_generator.py) (e.g., `yaml.load → yaml.safe_load`, `pickle.loads` warning/safe alternative, `hashlib.md5/sha1` weak hash, `requests` missing `timeout=`, multi-line mutable defaults, bare `assert` in prod auth). Verify `_try_llm_fix_synthesis()` live with Ollama/Gemini and validate every synthesized patch via `ast.parse` + `apply_single_file_diff` before persisting.
- **Security:** Always pass exported diffs through `redact_secrets_in_text()`; preserve path traversal checks in `patch_applier.py`; keep fail-closed Docker + mTLS proxy isolation in `sandbox_runner.py`; require `REVIEWER+` to approve or apply patches.
- **Testing:** Unit tests for each new AST fix template (syntax validity + idempotency + regression test code check); download endpoint redaction test; live LLM fix synthesis smoke test; sandbox container verification test on Docker host.
- **External Dependencies (₹0):** Local Docker Engine + `sentinel-sandbox` + `sentinel-sandbox-proxy` (already built with self-signed mTLS certs); Ollama/free Gemini for LLM fix synthesis.

### 5. GitHub Repository Integration (Feature #9) — Status `E`
- **Frontend:**
  - Add **"Sign in with GitHub"** button on `/login` and `/register` (auto-hidden/disabled with explanation if server OAuth env vars are unset).
  - Add **GitHub App Install / Connect Repo Picker** modal on `/repositories` (lists accessible repos from installation token instead of forcing manual `owner/repo` typing).
  - Show webhook status, last delivery timestamp, and Check Run enforcement toggle per connected repo.
- **Backend APIs:**
  - `GET /api/v1/auth/oauth/github/start` & `GET /api/v1/auth/oauth/github/callback` (Authorization Code + PKCE + Redis CSRF `state`).
  - `GET /api/v1/integrations/github/install-url` & `POST /api/v1/integrations/github/install-callback` (stores `installation_id` per org).
  - `GET /api/v1/integrations/github/installations/{id}/repositories` (repo picker proxy).
  - Upgrade `get_github_client()` ([webhooks.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/webhooks.py#L47-L49)) to mint **short-lived per-installation tokens** (RS256 App JWT → `/app/installations/{id}/access_tokens`, cached in Redis for ~50 min), falling back to global `GITHUB_TOKEN` only in single-tenant self-hosted dev mode.
  - Add `publish_check_run()` in `integrations/github/publisher.py` so `QUALITY_GATE` violations (`rules_engine.py:457-507`) post a real GitHub Check Run (`success` / `failure` / `neutral`).
- **Database Schema:**
  - New `github_installations` table (`id`, `organization_id FK`, `installation_id UNIQUE`, `account_login`, `account_type`, `permissions_json`, `is_active`, `created_at`), **RLS enabled & forced**.
  - Add `webhook_last_received_at` and `enforce_check_runs` boolean to `repositories`.
- **AI Engine:** Support PR diff-context awareness (include unchanged surrounding lines and cross-file imports from repo tree when diff references another module).
- **Security:** Encrypt GitHub App private key via env/secret file (never commit); PKCE + one-time `state` in Redis for OAuth; preserve HMAC-SHA256 signature verification + 24h replay guard; enforce strict `organization_id` mapping on `installation_id` so Org A cannot access Org B's repos.
- **Testing:** Unit tests for RS256 App JWT signing, installation token caching, OAuth state/PKCE validation, and Check Run payload generation; integration tests with `httpx.MockTransport` covering multi-tenant two-org isolation; **live smoke test** using a free GitHub App + free Cloudflare Tunnel against a real scratch repo.
- **External Dependencies (₹0):** Free **GitHub App** + free **Cloudflare Tunnel** (`cloudflared`) for public HTTPS webhook callback during staging/local testing.

### 6. Centralized Reports (Feature #11) — Status `C`
- **Frontend:** Create dedicated `/reports` page in `frontend/app/reports/page.tsx` with scope selectors (entire org / repository / single review, date range, severity threshold), format selector (`Markdown`, `JSON`, `CSV`, `SARIF 2.1.0`, `PDF`), generated report history table, and download buttons. Add nav link in `app-shell.tsx`.
- **Backend APIs:**
  - `GET /api/v1/reports/export?scope=org|repo&repo_id=&from=&to=&severity=&format=markdown|json|csv|sarif|pdf` (`VIEWER+`).
  - `POST /api/v1/reports` (persists generated report metadata/artifact path for archive/re-download, `MEMBER+`) + `GET /api/v1/reports`.
  - Keep existing `GET /api/v1/reviews/{id}/export` backward-compatible and extend `format` regex to accept `csv|sarif|pdf`.
- **Database Schema:** New `generated_reports` table (`id`, `organization_id FK`, `repository_id FK nullable`, `created_by_user_id FK`, `report_type`, `format`, `filters_json`, `storage_path`, `finding_count`, `created_at`), **RLS enabled & forced**.
- **AI Engine:** Optional executive summary synthesis across multiple reviews (uses deterministic aggregation template when LLM is disabled or over budget).
- **Security:** Redact secrets in every export format; neutralize CSV formula injection (`=`, `+`, `-`, `@` prefix escaping); prevent path traversal when serving archived files; enforce `organization_id` RLS and audit log bulk exports (`report.exported`).
- **Testing:** Unit tests validating **SARIF 2.1.0** schema compliance (usable directly in GitHub Code Scanning), CSV formula escaping, PDF binary header/size, and Markdown/JSON parity; integration tests for date/repo/severity scoping and cross-org `403`.
- **External Dependencies (₹0):** **ReportLab** (BSD, pure Python, no OS cairo deps — works cleanly on Windows + Alpine/Slim Docker) for PDF generation; local disk storage under `STORAGE_ROOT`.

### 7. Team Management (Feature #12) — Status `C`
- **Frontend:** Upgrade [settings/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/settings/page.tsx): role dropdown per member (calls `PATCH`), remove member button with confirm dialog (calls `DELETE`), ownership transfer control (`OWNER` only), pending invitations list with **Copy Invite Link** (crucial for ₹0 environments without outbound email!), resend, and revoke actions. Add `/invites/accept?token=...` page.
- **Backend APIs:**
  - `POST /api/v1/organizations/current/invitations` (`ADMIN+`, creates signed opaque token, works for **unregistered** emails, enforces `max_seats` including pending invites, optionally sends email via SMTP adapter).
  - `GET /api/v1/organizations/current/invitations` (`ADMIN+`), `DELETE /api/v1/organizations/current/invitations/{id}` (`ADMIN+`).
  - `POST /api/v1/invitations/accept` (public/authenticated; accepts token, optionally registers new user or attaches existing user to org).
  - `PATCH /api/v1/organizations/current/members/{membership_id}` (`ADMIN+`; only `OWNER` can assign/demote `OWNER`).
  - `DELETE /api/v1/organizations/current/members/{membership_id}` (`ADMIN+`; blocks removing the last `OWNER` with `409 Conflict`).
  - `POST /api/v1/organizations/current/transfer-ownership` (`OWNER` only).
- **Database Schema:** New `organization_invitations` table (`id`, `organization_id FK`, `email`, `role`, `token_hash UNIQUE`, `invited_by_user_id FK`, `expires_at`, `accepted_at`, `revoked_at`, `created_at`), **RLS enabled & forced**.
- **AI Engine:** None.
- **Security:** Store SHA-256 hash of invite tokens only (never raw token in DB); 7-day expiry; single-use atomic accept; prevent privilege escalation (`admin` cannot assign `owner` or remove `owner`); rate limit `/invitations/accept`; audit log every invite/accept/revoke/role-change/remove/transfer.
- **Testing:** Integration tests covering invite unregistered user → accept → verify membership, expired/reused token `400`, `admin` attempting `owner` assignment `403`, last-owner removal `409`, seat-limit `429`, and cross-org isolation.
- **External Dependencies (₹0):** Python stdlib `smtplib` + **Mailpit** container in `docker-compose.local.yml` (plus **Copy Invite Link** UI fallback so onboarding works even without SMTP).

### 8. Review History (Feature #13) — Status `B`
- **Frontend:** Update `sentinelApi.listReviews(params)` ([api.ts](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/services/api.ts#L578-L581)) to pass `page`, `limit`, `repository_id`, `status`, `source_type`, `date_from`, `date_to`, `triggered_by_user_id`. Upgrade [reviews/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/page.tsx) with filter bar, page size selector, Previous/Next pagination controls, and total count.
- **Backend APIs:** Extend `GET /api/v1/reviews` ([reviews/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py#L280-L331)) with `status`, `source_type`, `date_from`, `date_to`, `triggered_by_user_id` filters and optimize the N+1 `finding_count` query (currently one `SELECT COUNT(*)` per review inside the loop at lines 306-312!) into a single `GROUP BY` subquery.
- **Database Schema:** Add composite index `(organization_id, started_at DESC)` on `reviews` for fast paginated history scans.
- **AI Engine:** None.
- **Security:** Lower route dependency from `OrgRole.MEMBER` to `OrgRole.VIEWER`; validate date range bounds; keep strict RLS.
- **Testing:** Add integration tests verifying multi-page pagination totals/boundaries, `repository_id`/`status`/`source_type`/date filters, query count (no N+1 regression), and `VIEWER` read access.
- **External Dependencies (₹0):** None.

### 9. Usage Analytics (Feature #14) — Status `C`
- **Frontend:** Add **"Usage & Metering"** tab/section on `/analytics` (or `/analytics/usage`) displaying:
  - Monthly review quota burn chart vs plan limit (`reviews_count` + `pr_reviews_count`)
  - LLM token usage breakdown (`prompt_tokens`, `completion_tokens`, `deterministic_fallback` vs live LLM ratio, by model)
  - Estimated compute/API cost card (configurable per-model cost table; `$0.00 / ₹0.00` for local Ollama!)
  - Top repositories and top triggering users by review/token consumption
  - Active seats vs limit & connected repos vs limit
  - Sandbox verification minutes (`TestRun.duration_ms`) & CSV export button
- **Backend APIs:**
  - `GET /api/v1/analytics/usage?period=YYYY-MM|window_days=30&repo_id=` (`VIEWER+` for org summary; `ADMIN+` for per-user breakdown if privacy policy enabled).
  - `GET /api/v1/analytics/usage/export?format=csv` (`ADMIN+`).
- **Database Schema:** Powered by `organization_usage_periods` (from Feature #4) plus aggregation queries over `reviews.token_usage`, `reviews.triggered_by_user_id`, `test_runs.duration_ms`, `memberships`, `repositories`. Add lightweight `usage_events` table only if assistant message counts or API calls need granular daily rollups.
- **AI Engine:** Ensure `TokenUsageTracker` always records `provider`, `model`, `prompt_tokens`, `completion_tokens`, `calls`, and `estimated_cost_usd` (default `0.0` for local/free providers) on every review and assistant chat call.
- **Security:** Never expose raw prompts or API keys in usage analytics; enforce org RLS; CSV formula-injection escaping on export.
- **Testing:** Integration tests verifying accurate rollup of tokens across multiple reviews (mixing `deterministic_fallback` and mocked LLM), per-repo/per-user breakdown, quota % calculation, CSV export, and cross-org isolation.
- **External Dependencies (₹0):** PostgreSQL 16 only (recharts/CSS bars or existing Tailwind bar rendering in `analytics/page.tsx` — zero paid analytics SaaS).

### 10. Priority Support Infrastructure *(Audit #14 Cross-Reference)* — Status `D`
- **Frontend:** Add `/support` page with ticket submission form (subject, category, severity, optional `review_id` link), SLA response target badge derived from `plan_tier`, and ticket list/thread view.
- **Backend APIs:** `POST /api/v1/support/tickets`, `GET /api/v1/support/tickets`, `GET /api/v1/support/tickets/{id}`, `POST /api/v1/support/tickets/{id}/comments`. Auto-tag `priority` (`standard` for Starter/Pro, `high` for Business, `urgent` for Enterprise) and `sla_due_at`.
- **Database Schema:** New `support_tickets` and `support_ticket_comments` tables with RLS enabled & forced.
- **AI Engine:** Optional P3 auto-triage summary attaching sanitized review diagnostic JSON (status, latency, scanners executed — never secrets).
- **Security:** Sanitize attached diagnostics through `redaction.py`; enforce org RLS; rate limit ticket creation.
- **Testing:** Unit tests for tier→priority/SLA mapping; integration tests for ticket CRUD and cross-org isolation.
- **External Dependencies (₹0):** Internal PostgreSQL tables + Mailpit/SMTP notification webhook (optional Zendesk/Linear adapter later).

### 11. Private Deployment (Feature #15) — Status `E`
- **Frontend:** Ensure `NEXT_PUBLIC_API_URL` and runtime API base URL support reverse-proxied single-origin private deployments without rebuild where possible.
- **Backend APIs:** Add `GET /api/v1/health/ready` readiness probe verifying DB migrations at head, Redis connectivity, LLM mode status, and optional sandbox health (separate from fast liveness `/health`).
- **Database Schema:** Existing PostgreSQL 16 + `pgvector` + `FORCE RLS` + `prod-bootstrap.sql` non-superuser role separation.
- **AI Engine:** Expose `LLM_BASE_URL` (Feature #1) so private deployments run fully air-gapped with local Ollama/vLLM.
- **Security:** Automated script to generate deployment-specific CA + mTLS certs (no committed static keys in prod); enforce `validate_production_security()` (already in [config.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/core/config.py#L76-L169)); document air-gapped offline image tarball & Semgrep rules export.
- **Testing:** End-to-end Docker Compose prod-profile smoke test, backup + restore drill (`infrastructure/backup/`), Prometheus scrape + Alertmanager test rule fire, and RLS non-superuser isolation verification.
- **External Dependencies (₹0):** Self-hosted Docker Engine + Compose (local/on-prem host or free-tier VM); Helm chart files authored statically for customer-owned K8s clusters (validated via `helm lint` / `helm template`).

### 12. Custom Integrations (Feature #16) — Status `D`
- **Frontend:** Build `/integrations` page with tabs: **API Keys (PATs)** (create with scopes & expiry, show secret once, revoke), **Outbound Webhooks** (URL, subscribed events, secret rotation, test ping, delivery log), and **SCM / Chat Providers** (GitHub active; GitLab/Bitbucket/Slack/Generic Webhook status).
- **Backend APIs:**
  - `GET/POST/DELETE /api/v1/api-keys` (`ADMIN+`; scopes e.g. `reviews:read`, `reviews:write`, `findings:read`, `reports:export`).
  - Support `Authorization: Bearer sk_sentinel_...` (or `X-API-Key`) in `get_current_user` / org auth dependency for CI/CD pipelines.
  - `GET/POST/PATCH/DELETE /api/v1/webhooks/outbound`, `POST /api/v1/webhooks/outbound/{id}/test`, `GET /api/v1/webhooks/outbound/{id}/deliveries`.
  - Event dispatcher Celery task firing HMAC-SHA256 signed payloads (`review.completed`, `quality_gate.failed`, `security.critical_found`, `fix.verified`) with exponential backoff retries.
  - P3: GitLab/Bitbucket/Azure DevOps SCM adapters matching existing `RepoProvider` enum; Slack/Teams/Jira/Linear webhook templates.
- **Database Schema:** New `api_keys` (`id`, `organization_id`, `name`, `key_prefix`, `key_hash UNIQUE`, `scopes_json`, `expires_at`, `last_used_at`, `revoked_at`, `created_by_user_id`), `outbound_webhooks` (`id`, `organization_id`, `url`, `events_json`, `secret_encrypted`, `is_enabled`, `created_at`), `webhook_deliveries` (`id`, `webhook_id`, `organization_id`, `event_type`, `status_code`, `attempt_count`, `response_excerpt`, `created_at`) — all **RLS enabled & forced**.
- **AI Engine:** None.
- **Security:** Hash API keys with SHA-256 (prefix stored for display, raw key returned once); **SSRF guard** on outbound webhook URLs (block RFC1918/loopback/link-local/cloud metadata IPs `169.254.169.254` unless explicitly allowlisted for private on-prem); HMAC-SHA256 timestamped signature header (`X-Sentinel-Signature`); audit log key creation/revocation and webhook mutations.
- **Testing:** Unit tests for API key scope enforcement, expiry, revocation, and SSRF blocker; integration tests for outbound webhook HMAC signing, retry queue, delivery logs, and cross-org isolation.
- **External Dependencies (₹0):** Celery + Redis 7 (already local) + Python `httpx`.

### 13. Organization Management (Feature #17) — Status `C`
- **Frontend:** Add editable Organization Profile & Governance form in [settings/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/settings/page.tsx): rename org, update `retention_days`, toggle `vector_indexing_enabled`, view `plan_tier` & slug, delete organization danger zone (`OWNER` only with typed slug confirmation).
- **Backend APIs:**
  - `PATCH /api/v1/organizations/current` (`ADMIN+` for name/settings; `OWNER` only for destructive/security flags).
  - `DELETE /api/v1/organizations/current` (`OWNER` only; soft-delete or cascade with typed confirmation slug).
  - `POST /api/v1/jobs/enforce-retention` (Celery Beat periodic task deleting expired reviews/findings/storage artifacts older than `org.retention_days` while **preserving immutable `audit_logs`**).
- **Database Schema:** Add `deleted_at` nullable column for soft-delete grace window and `settings_json` on `organizations` (or dedicated `organization_security_policies` table under #20).
- **AI Engine:** Respect `org.vector_indexing_enabled` inside pipeline when embedding indexing is enabled (P3).
- **Security:** Audit log every org setting change (`organization.updated`, `organization.deleted`) with before/after diff; prevent non-owners from deleting orgs; ensure retention purge never removes `audit_logs` or crosses org RLS boundaries.
- **Testing:** Integration tests for `PATCH`/`DELETE` RBAC (`MEMBER`/`ADMIN`/`OWNER`), retention purge preserving `audit_logs` and deleting only expired tenant files/rows, and cross-org isolation.
- **External Dependencies (₹0):** Celery Beat (bundled with Celery, already installed).

### 14. Role-Based Access Control (Feature #18) — Status `B` *(Confirmed Bug)*
- **Frontend:** Create `useActiveOrgRole()` helper hook/context reading active org role; disable/hide mutating forms and buttons (`Connect Repo`, `Upload Review`, `Create Rule`, `Approve/Reject/Verify Fix`, `Publish to GitHub`, `Add/Edit/Remove Member`, `Audit Logs`) when active role lacks permission, with clear tooltip explanation.
- **Backend APIs:**
  - **Fix `VIEWER` bug:** Change all **14 read-only `GET` endpoints** from `require_org_role(OrgRole.MEMBER)` to `require_org_role(OrgRole.VIEWER)`:
    - [analytics/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/analytics/router.py#L49) (`GET /analytics/overview`)
    - [organizations.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/organizations.py#L113) (`GET /organizations/current/members`)
    - [findings/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/findings/router.py#L101) & line `147` (`GET /findings`, `GET /findings/{id}`)
    - [fixes/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/fixes/router.py#L97) & line `334` (`GET /fixes`, `GET /fixes/{id}/verification-status`)
    - [repositories/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/repositories/router.py#L39) (`GET /repositories`)
    - [reviews/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py#L285), `341`, `360` (`GET /reviews`, `GET /reviews/{id}`, `GET /reviews/{id}/export`)
    - [rules/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/rules/router.py#L57) & `235` (`GET /rules`, `GET /learnings`)
    - [visualizer/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/visualizer/router.py#L26) & `73` (`GET /reviews/{id}/visualizer`, `GET /reviews/{id}/files`)
  - Keep `POST /reviews`, `POST /assistant/chat`, and `POST /findings/{id}/feedback` at `MEMBER+`; fix approvals/verifications/GitHub publish at `REVIEWER+`; repo connect/rules toggle/member admin/audit logs at `ADMIN+`; owner assignment/transfer/org delete at `OWNER`.
  - P3 Enterprise: Optional `repository_role_overrides` table for per-repo ACLs and SSO/SCIM group-to-role mapping.
- **Database Schema:** No migration required for P0 `VIEWER` fix; P3 adds `repository_permissions` table if per-repo ACLs are requested.
- **AI Engine:** None.
- **Security:** Backend remains sole authority (UI gating is UX only); audit log role changes.
- **Testing:** Add comprehensive **5-role (`viewer`, `member`, `reviewer`, `admin`, `owner`) × all endpoints** automated RBAC matrix test in `tests/integration/test_rbac_matrix.py`.
- **External Dependencies (₹0):** None.

### 15. Audit Logs (Feature #19) — Status `B`
- **Frontend:** Upgrade Audit Log card in [settings/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/settings/page.tsx) (or `/settings/audit-logs`) with pagination, filters (`action`, `actor_user_id`, `resource_type`, `date_from`, `date_to`), expandable `details` JSON & IP/user-agent modal, and **Export CSV / JSON (SIEM)** buttons.
- **Backend APIs:**
  - Extend `GET /api/v1/organizations/current/audit-logs` with `action`, `actor_user_id`, `resource_type`, `date_from`, `date_to` filters (`ADMIN+`).
  - Add `GET /api/v1/organizations/current/audit-logs/export?format=csv|ndjson` (`ADMIN+`, NDJSON streams cleanly into SIEM tools).
  - Add missing `record_audit_log()` calls in: `PATCH /rules/{id}` ([rules/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/rules/router.py#L127-L144)), `PATCH /learnings/{id}` ([rules/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/rules/router.py#L258-L275)), failed login attempts ([authentication/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/authentication/router.py#L164-L167)), token refresh, and all new org/member/invite/key/webhook/security-policy endpoints.
- **Database Schema (Alembic):**
  - PostgreSQL **append-only immutability trigger**: `BEFORE UPDATE OR DELETE ON audit_logs` raising exception + `REVOKE UPDATE, DELETE, TRUNCATE ON audit_logs FROM sentinel_app;`.
  - Add index `(organization_id, action, created_at DESC)` on `audit_logs`.
- **AI Engine:** None.
- **Security:** Redact sensitive fields from `details_json` (never log passwords, tokens, raw API keys, or invite tokens); enforce DB-level immutability so compromised app creds cannot rewrite history; protect CSV export from formula injection.
- **Testing:** PostgreSQL test asserting `UPDATE`/`DELETE` on `audit_logs` fails; RBAC tests asserting `403` for `viewer`, `member`, `reviewer` on `/audit-logs` and `/export`; pagination boundary and filter tests; test verifying failed-login & rule/learning toggle events are logged.
- **External Dependencies (₹0):** PostgreSQL 16 triggers + standard CSV/NDJSON streaming.

### 16. Advanced Security Policies (Feature #20) — Status `C`
- **Frontend:** Add **Security Policies** tab in `/settings` (`OWNER`/`ADMIN`) covering:
  - Enforce TOTP MFA toggle & personal MFA enrollment QR/recovery codes flow
  - Org IP allowlist (CIDR entries with current-IP lock-out safeguard!)
  - Session timeout / max refresh token lifetime & minimum password length
  - AI Data-Egress Policy (`Allow External LLM` vs `Local-Only / Deterministic Only`)
  - Quality Gate CI Enforcement summary (linked to `/rules` `quality_gate` rules & GitHub Check Runs)
- **Backend APIs:**
  - Global **security headers middleware** in [main.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/main.py) (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, configurable HSTS in prod, strict CSP).
  - `GET/PATCH /api/v1/organizations/current/security-policy` (`ADMIN+` read, `OWNER` write).
  - TOTP MFA endpoints: `POST /api/v1/auth/mfa/enroll`, `POST /api/v1/auth/mfa/verify`, `POST /api/v1/auth/mfa/disable`, MFA challenge step in `/auth/login`.
  - OIDC / SAML 2.0 foundation (P2): `GET /api/v1/auth/sso/{org_slug}/start` & callback (configurable per org, tested against self-hosted Keycloak).
  - Enforce IP allowlist CIDR check inside `resolve_org_context()` ([dependencies.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/authentication/dependencies.py#L56-L98)) and `allow_external_llm` check inside `ModelRouter` before calling non-local providers.
- **Database Schema:**
  - New `organization_security_policies` table (`organization_id PK/FK`, `enforce_mfa`, `ip_allowlist_cidrs_json`, `min_password_length`, `session_ttl_minutes`, `allow_external_llm`, `block_merge_on_quality_gate`, `sso_provider`, `sso_config_encrypted_json`, `updated_at`), **RLS enabled & forced**.
  - Add `mfa_enabled`, `mfa_secret_encrypted`, `mfa_recovery_hashes_json` to `users`.
- **AI Engine:** Respect `allow_external_llm=False` (force `DisabledLLMProvider` or verified local `LLM_BASE_URL` only — zero source code leaves the private network!). Wire `quality_gate` violation report from `rules_engine.py:503-507` into `Review.token_usage.quality_gate` and GitHub Check Run conclusion.
- **Security:** Encrypt TOTP secrets & SSO configs at rest (Fernet symmetric key from `DATA_ENCRYPTION_KEY` env var); prevent admin self-lockout when enabling IP allowlist (require current IP matches CIDR list before save); constant-time TOTP/recovery code checks; strict audit logging of every policy change.
- **Testing:** Unit tests for CIDR matching, self-lockout guard, TOTP verification/recovery codes, `allow_external_llm=False` egress block, and security headers presence; integration tests with self-hosted Keycloak OIDC mock/container.
- **External Dependencies (₹0):** `pyotp` (MIT) + `cryptography` (already transitively installed / Apache/BSD) + `qrcode` (BSD) for TOTP MFA; optional self-hosted **Keycloak** Docker container for OIDC/SAML verification.

### 17. Custom Onboarding (Feature #21) — Status `D`
- **Frontend:** Build interactive `/onboarding` checklist wizard (4 steps: `1. Connect Repo or Load Demo`, `2. Configure Review Rules / Quality Gate`, `3. Run First Review`, `4. Invite Team`) triggered automatically for newly registered org owners and dismissible/re-openable from sidebar. Replace static `roadmap/page.tsx` link confusion with clear navigation.
- **Backend APIs:**
  - `GET /api/v1/organizations/current/onboarding` (returns step completion booleans derived from real org state + persisted dismissal flag).
  - `POST /api/v1/organizations/current/onboarding/seed-sample` (`MEMBER+`; creates a small safe Python sample repo containing intentional bugs/CWEs/perf smells and triggers a real review through `orchestrator.py` — no mock findings!).
  - `PATCH /api/v1/organizations/current/onboarding` (mark dismissed/completed).
  - Add CLI script `scripts/provision_enterprise_org.py` for automated private-deployment tenant setup (creates org, owner, plan tier, initial security policy, optional sample rules).
- **Database Schema:** New `organization_onboarding_state` table (`organization_id PK/FK`, `dismissed`, `completed_at`, `sample_seeded_at`, `current_step`, `updated_at`), **RLS enabled & forced**.
- **AI Engine:** None (sample repo runs through the real AST/Ruff/Bandit/Semgrep/SCA/LLM pipeline).
- **Security:** Sample seed endpoint is idempotent, rate-limited, org-scoped, and audit logged; CLI refuses default insecure passwords.
- **Testing:** Integration tests verifying onboarding step transitions from real DB actions (repo connected → rule created → review completed → member invited) and sample-seed idempotency.
- **External Dependencies (₹0):** None.

### Extensions for Already-Verified `A` Features (Differentiation / P3)
- **Bug Detection (#2), Code Quality (#3), Multi-File Analysis (#7):** Add multi-language Tree-sitter grammars & Semgrep/ESLint-equivalent rules for **JS/TS, Go, Java, Dockerfile/IaC**; add token-based **duplicate-code detector**; add **inter-procedural cross-file taint propagation** in `graph_builder.py`.
- **Team Dashboard (#10):** Add sub-team (`teams`, `team_memberships`) aggregation filter + per-developer metrics (privacy opt-in) + **Playwright E2E** tests and **`pytest-cov`** CI coverage gate.

---

## PHASE 3: Prioritization Matrix

| Priority | Theme | Task ID | Feature(s) | Complexity | ₹0 External Deps |
| :---: | :--- | :---: | :--- | :---: | :--- |
| **P0** | Essential Product Functionality | **P0-1** | Fix `VIEWER` RBAC bug on all 14 read endpoints + 5-role matrix test | `S` | None |
| **P0** | Essential Product Functionality | **P0-2** | Add `LLM_BASE_URL` & enable/verify live ₹0 LLM (Ollama / Gemini Free) | `S` | Ollama / Gemini Free |
| **P0** | Essential Product Functionality | **P0-3** | Align `plan_tier`, plan entitlements, atomic monthly usage quotas & UI meter | `L` | PG16 + Redis |
| **P0** | Essential Product Functionality | **P0-4** | Multi-tenant GitHub App token exchange, OAuth login, repo picker & live smoke test | `L` | Free GitHub App + Cloudflare Tunnel |
| **P0** | Essential Product Functionality | **P0-5** | Baseline HTTP security headers middleware + `GET /health/ready` | `S` | None |
| **P1** | Pro & Business Completeness | **P1-1** | Team management lifecycle (invites + token accept + copy link, `PATCH`/`DELETE` member, owner guard) | `M` | Mailpit / stdlib SMTP |
| **P1** | Pro & Business Completeness | **P1-2** | Review history filters, frontend pagination & N+1 query fix | `S` | None |
| **P1** | Pro & Business Completeness | **P1-3** | Usage analytics API, token/cost/seat metering & UI dashboard + CSV export | `M` | PG16 |
| **P1** | Pro & Business Completeness | **P1-4** | Centralized reports (`/reports` UI, org-wide CSV/SARIF/Markdown/PDF exports, archive) | `M` | ReportLab |
| **P1** | Pro & Business Completeness | **P1-5** | Integrate `pip-audit` SCA into `orchestrator.py` + Security Center filter/triage UI | `M` | `pip-audit` + OSV.dev |
| **P1** | Pro & Business Completeness | **P1-6** | Fix recommendations upgrade (6+ new AST templates, UI `Generate Fix`, `.patch` download, live LLM check) | `M` | Docker sandbox / Ollama |
| **P1** | Pro & Business Completeness | **P1-7** | Frontend role-based UI gating (`useActiveOrgRole`) | `S` | None |
| **P1** | Pro & Business Completeness | **P1-8** | Priority support infrastructure (internal ticket DB + SLA tagging + `/support` UI) | `M` | PG16 + Mailpit |
| **P2** | Enterprise Capabilities | **P2-1** | Audit log DB append-only trigger, missing events, filters, CSV/NDJSON SIEM export & RBAC tests | `M` | PG16 |
| **P2** | Enterprise Capabilities | **P2-2** | Organization `PATCH`/`DELETE` endpoints, UI, & Celery Beat `retention_days` purge worker | `M` | Celery Beat |
| **P2** | Enterprise Capabilities | **P2-3** | Advanced security policies (TOTP MFA, IP allowlist CIDR, session TTL, `allow_external_llm` local-only lock) | `L` | `pyotp`, `cryptography` |
| **P2** | Enterprise Capabilities | **P2-4** | GitHub Check Runs API wired to `QUALITY_GATE` rules (merge-blocking CI gate) | `M` | Free GitHub App |
| **P2** | Enterprise Capabilities | **P2-5** | Custom integrations (org API keys/PATs + outbound HMAC-signed webhooks + SSRF guard + `/integrations` UI) | `L` | Celery + Redis |
| **P2** | Enterprise Capabilities | **P2-6** | Custom onboarding wizard (`/onboarding`), real sample repo seeder & enterprise provisioning CLI | `M` | None |
| **P2** | Enterprise Capabilities | **P2-7** | Private deployment verification (air-gapped Helm chart, cert generator, backup/restore & Prometheus drill) | `L` | Self-hosted Docker / Helm CLI |
| **P2** | Enterprise Capabilities | **P2-8** | Generic OIDC / SAML 2.0 SSO adapter (tested against self-hosted Keycloak) | `L` | Self-hosted Keycloak |
| **P3** | Advanced Differentiators | **P3-1** | Multi-language code analysis (JS/TS, Go, Java, Dockerfile/IaC via Tree-sitter + Semgrep) | `XL` | OSS Tree-sitter / Semgrep |
| **P3** | Advanced Differentiators | **P3-2** | `pgvector` semantic retrieval for `Learning.embedding` (local/free embeddings) | `M` | pgvector + Ollama embeddings |
| **P3** | Advanced Differentiators | **P3-3** | Cross-file inter-procedural taint analysis & token-based duplicate-code detector | `XL` | None |
| **P3** | Advanced Differentiators | **P3-4** | Additional SCM/Chat adapters (GitLab, Bitbucket, ADO, Slack, Jira, Linear) | `L` | Self-hosted/free dev instances |
| **P3** | Advanced Differentiators | **P3-5** | One-click approval-gated fix PR/branch commit + scheduled reports + SOC 2/ISO 27001 packs | `M` | Free GitHub App + Mailpit |
| **P3** | Advanced Differentiators | **P3-6** | Sub-teams & per-repository ACLs + Playwright E2E suite + `pytest-cov` CI coverage gate | `L` | Playwright + `pytest-cov` (OSS) |
| **P3** | Advanced Differentiators | **P3-7** | Self-serve payment processor integration (Stripe / Razorpay) *(when revenue begins)* | `M` | Free test mode only |

*(Complexity scale: **S** = small, focused single-module change; **M** = multi-file feature across API + UI + migration; **L** = cross-cutting subsystem with security/concurrency/external protocol work; **XL** = major new engine/language subsystem.)*

---

## PHASE 4: Development Roadmap

### Target Technical Architecture (₹0 Self-Hosted Commercial Stack)

```mermaid
flowchart TD
    User["Browser / CI Client / GitHub"] --> Nginx["Nginx Reverse Proxy (TLS)"]
    Nginx --> FE["Next.js 16 Frontend"]
    Nginx --> API["FastAPI API (Security Headers + RBAC + Entitlements)"]

    subgraph CoreData["Data & Queue Layer (Self-Hosted Rs.0)"]
        PG[("PostgreSQL 16 + pgvector + FORCE RLS + Immutable audit_logs")]
        RD[("Redis 7 (JWT Revocation, Rate Limit, Cache, Replay Guard)")]
    end

    API --> PG
    API --> RD
    API --> CW["Celery Worker + Celery Beat (Retention & Outbound Webhooks)"]
    CW --> PG
    CW --> RD

    subgraph Analysis["Deterministic & AI Pipeline"]
        ENG["AST / Ruff / Bandit / Semgrep / pip-audit / Tree-sitter"]
        MR["ModelRouter (LLM_BASE_URL + allow_external_llm policy)"]
        OLL["Ollama / vLLM (Rs.0 Local) or Gemini Free Tier"]
        SBX["Docker Sandbox + mTLS Policy Proxy"]
    end

    CW --> ENG
    CW --> MR
    MR --> OLL
    CW --> SBX

    subgraph Integrations["Free / Self-Hosted Integrations"]
        GH["GitHub Free App (OAuth, Install Tokens, Check Runs)"]
        SMTP["Mailpit / Free SMTP Relay"]
        MON["Prometheus + Alertmanager + Grafana"]
        KC["Keycloak (Optional OIDC/SAML)"]
    end

    API --> GH
    API --> SMTP
    API --> KC
    MON --> API
```

### Dependency Graph & Implementation Sequence

```mermaid
flowchart LR
    P01["P0-1: VIEWER RBAC Fix"] --> P17["P1-7: UI Role Gating"]
    P01 --> P12["P1-2: Review History UX"]
    P02["P0-2: LLM_BASE_URL & Live AI"] --> P16["P1-6: Fix Gen & Templates"]
    P03["P0-3: Plans & Usage Quotas"] --> P11["P1-1: Team Invites & Seats"]
    P03 --> P13["P1-3: Usage Analytics"]
    P03 --> P18["P1-8: Support Tickets"]
    P04["P0-4: Multi-Tenant GitHub App"] --> P24["P2-4: Check Runs CI Gate"]
    P04 --> P35["P3-5: PR Patch Commit"]
    P05["P0-5: Security Headers & /ready"] --> P27["P2-7: Private Deploy Drill"]
    P15["P1-5: pip-audit SCA & Security UI"] --> P14["P1-4: Centralized Reports"]
    P14 --> P26["P2-6: Onboarding Wizard"]
    P11 --> P26
    P21["P2-1: Immutable Audit Logs"] --> P22["P2-2: Org PATCH/DELETE & Purge"]
    P22 --> P23["P2-3: MFA, IP Allowlist, LLM Lock"]
    P23 --> P28["P2-8: OIDC/SAML SSO"]
    P25["P2-5: API Keys & Outbound Webhooks"] --> P34["P3-4: GitLab/Slack/Jira"]
```

### Wave-by-Wave Implementation Order

#### Wave 0 — Launch Blockers & Core Integrity (**P0**)
1. **`P0-1`** Fix `VIEWER` RBAC bug across all 14 read-only `GET` endpoints + add `tests/integration/test_rbac_matrix.py`.
2. **`P0-5`** Add HTTP security headers middleware in `backend/main.py` and `GET /api/v1/health/ready`.
3. **`P0-2`** Add `llm_base_url` to `Settings` & `ModelRouter`; verify real live AI code reviews, assistant chat, and fix synthesis against local Ollama or free-tier Gemini.
4. **`P0-3`** Alembic migration `0003`: align `plan_tier` (`starter | professional | business | enterprise`), create `plan_definitions` + `organization_usage_periods` (with `FORCE RLS`), atomic quota enforcement on `POST /reviews`, `POST /webhooks/github`, `POST /repositories/connect`, `POST /members`, plus `/usage` API and UI meter.
5. **`P0-4`** Multi-tenant GitHub App installation flow (`github_installations` table + short-lived RS256 installation token minting), GitHub OAuth login (PKCE + Redis `state`), repo picker UI, and live webhook + PR comment smoke test using a free GitHub App + Cloudflare Tunnel.

#### Wave 1 — Professional & Business Readiness (**P1**)
6. **`P1-2`** Fix N+1 query in `GET /reviews`, add status/source/date/user filters, wire pagination & filters into `frontend/services/api.ts` and `/reviews`.
7. **`P1-7`** Add `useActiveOrgRole()` frontend helper and gate mutating controls by role.
8. **`P1-1`** Create `organization_invitations` table, token-accept route + `/invites/accept`, **Copy Invite Link** + Mailpit SMTP, `PATCH`/`DELETE` member endpoints, last-owner protection, and UI controls in `/settings`.
9. **`P1-3`** Build `GET /api/v1/analytics/usage` + CSV export + Usage & Metering dashboard section on `/analytics`.
10. **`P1-5`** Create `engines/security_analysis/sca_runner.py` (`pip-audit`), wire into `orchestrator.py`, expose `scanners_executed`, upgrade `/security` with filters/search/triage.
11. **`P1-6`** Expand AST fix templates, add `Generate Fix` button and `.patch` download/bundle endpoints, verify LLM synthesis live.
12. **`P1-4`** Add `generated_reports` table, org-wide CSV/SARIF 2.1.0/Markdown/PDF (`ReportLab`) export endpoints, and `/reports` page.
13. **`P1-8`** Build internal `support_tickets` + comments tables, tier-based SLA auto-tagging, `/support` UI, and Mailpit notification hook.

#### Wave 2 — Enterprise Governance, Security & Integrations (**P2**)
14. **`P2-1`** Alembic migration adding PostgreSQL append-only trigger & `REVOKE UPDATE, DELETE` on `audit_logs`; log missing events (`rules`/`learnings` toggle, failed logins, refresh); add filters + CSV/NDJSON SIEM export UI/API + immutability/RBAC tests.
15. **`P2-2`** Add `PATCH`/`DELETE /organizations/current`, org profile settings form, and Celery Beat `retention_days` purge task (preserving `audit_logs`).
16. **`P2-3`** Add `organization_security_policies` table & `users.mfa_*` columns: TOTP MFA enrollment/challenge, CIDR IP allowlist with self-lockout guard, session TTL, password policy, and `allow_external_llm` local-only enforcement.
17. **`P2-4`** Wire `QUALITY_GATE` report (`rules_engine.py`) into GitHub Check Runs API for real merge-blocking PR checks.
18. **`P2-5`** Build org-scoped API keys/PATs (`api_keys`), outbound HMAC-signed webhooks (`outbound_webhooks`, `webhook_deliveries`) with SSRF guard & Celery retry queue, and `/integrations` UI.
19. **`P2-6`** Build `organization_onboarding_state`, `/onboarding` guided wizard, real sample Python repo seeder, and `scripts/provision_enterprise_org.py`.
20. **`P2-7`** Create Helm chart templates, prod cert-gen script, live backup/restore drill, and Prometheus/Alertmanager verification on self-hosted Docker Compose prod profile.
21. **`P2-8`** Build generic OIDC/SAML 2.0 SSO adapter and verify against self-hosted Keycloak container.

#### Wave 3 — Differentiation & Scale (**P3**)
22. **`P3-1`** Multi-language AST/SAST (JS/TS, Go, Java, Dockerfile/IaC).
23. **`P3-2`** `pgvector` semantic retrieval for `Learning.embedding` (Ollama/free local embeddings).
24. **`P3-3`** Cross-file inter-procedural taint analysis + token-based duplicate-code detection.
25. **`P3-4`** GitLab, Bitbucket, Azure DevOps, Slack, Teams, Jira, Linear adapters.
26. **`P3-5`** Approval-gated GitHub PR branch/commit patch apply + scheduled reports + SOC 2/ISO 27001 executive packs.
27. **`P3-6`** Sub-teams & per-repo ACLs + Playwright E2E suite + `pytest-cov` CI coverage gates.
28. **`P3-7`** Optional live billing processor (Stripe / Razorpay) once commercial revenue justifies merchant fees.

---

### Detailed Acceptance Criteria (Per Wave)

| Task | Measurable Acceptance Criteria |
| :--- | :--- |
| **P0-1 (`VIEWER` RBAC)** | `viewer` receives HTTP `200` on all 14 read endpoints and `403` on every mutating endpoint & `/audit-logs`. 5-role × endpoint matrix passes in CI. |
| **P0-2 (Live ₹0 LLM)** | Setting `LLM_BASE_URL` (Ollama) or `LLM_PROVIDER=gemini` yields `token_usage.mode != "deterministic_fallback"`, `total_tokens > 0`, grounded findings with valid line numbers, and graceful fallback when endpoint stops. |
| **P0-3 (Usage Quotas)** | Legacy `free`/`pro` rows migrate cleanly to `starter`/`professional`. Concurrent `POST /reviews` requests at `limit - 1` allow exactly 1 and return `429 quota_exceeded` for extras. `GET /organizations/current/usage` matches DB counts. |
| **P0-4 (GitHub Multi-Tenant)** | Org A and Org B connect separate GitHub installations without sharing a global token. OAuth PKCE login rejects invalid/replayed `state`. Real webhook + inline PR comment succeeds on a test GitHub repo via `cloudflared`. |
| **P0-5 (Headers & `/ready`)** | All API responses include `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`. `/health/ready` returns `503` if DB migration lags or Redis is down. |
| **P1-1 (Team Mgmt)** | Unregistered email invite generates hashed token + copyable link, accepts into active org, rejects reuse/expiry, blocks `admin` assigning `owner` (`403`), blocks last-owner removal (`409`), enforces seat limit (`429`). |
| **P1-2 (Review History)** | UI navigates pages >20 reviews, filters by repo/status/source/date, and backend executes constant SQL query count (no N+1 per review). |
| **P1-3 (Usage Analytics)** | Dashboard displays monthly quota bar, prompt/completion tokens, fallback ratio, per-repo/user rollups, seat/repo counts, and valid CSV download with zero formula injection. |
| **P1-4 (Reports)** | Org-wide export produces valid Markdown, JSON, CSV (formula-safe), SARIF 2.1.0 (passes JSON schema check), and non-empty PDF (`%PDF-`). Cross-org requests return `403`. |
| **P1-5 (SCA & Security UI)** | Review containing vulnerable `requirements.txt` persists `dependency_vulnerability` findings with `EvidenceSourceType.DEPENDENCY` and CVE/CWE info. `/security` filters & triages findings. |
| **P1-6 (Fix UX)** | 100% of new AST fix templates pass `ast.parse` and idempotency tests. UI triggers `POST /findings/{id}/fixes` and downloads redacted `.patch` / bundle. |
| **P1-8 (Support)** | Tickets auto-assign priority/SLA by `plan_tier`; cross-org access returns `403`; diagnostics strip secrets. |
| **P2-1 (Audit Immutability)** | PostgreSQL rejects `UPDATE` and `DELETE` on `audit_logs` for `sentinel_app`. Failed login, rule toggle, and learning toggle emit entries. NDJSON/CSV export streams cleanly. |
| **P2-2 (Org & Retention)** | `PATCH`/`DELETE` respect RBAC & slug confirmation; retention purge deletes expired reviews/files while leaving `audit_logs` untouched. |
| **P2-3 (Security Policies)** | MFA-enforced org blocks password-only login until valid TOTP/recovery code. IP allowlist rejects non-matching CIDRs and blocks saving a list that excludes caller's IP. `allow_external_llm=False` guarantees zero outbound HTTP to external LLM hosts. |
| **P2-4 (Check Runs)** | `QUALITY_GATE` failure posts `conclusion="failure"` GitHub Check Run; pass posts `conclusion="success"`. |
| **P2-5 (Integrations)** | Raw API key shown once, hashed in DB, enforces scopes & revocation. Outbound webhooks reject private/metadata IPs (`169.254.169.254`), sign payloads with HMAC-SHA256, and record retry attempts. |
| **P2-6 (Onboarding)** | Wizard tracks real org milestones; sample seed runs real review pipeline idempotently; enterprise CLI creates non-default-secret org cleanly. |
| **P2-7 (Private Deploy)** | Full Docker Compose prod profile boots cleanly, completes `backup_postgres.sh` → `restore_postgres.sh` drill with matching row counts, fires test Alertmanager alert, and `helm template` renders cleanly. |
| **P2-8 (OIDC/SAML)** | User authenticates via self-hosted Keycloak OIDC flow, auto-provisions/links membership in target org, and maps group claims to `OrgRole`. |

---

### Comprehensive Testing Strategy

1. **Backend Unit Tests (`pytest tests/unit/`):**
   - Entitlement resolver, atomic quota logic, `llm_base_url` routing, SSRF validators (webhook & BYOK URLs), CIDR matcher, TOTP/recovery codes, CSV formula escaper, SARIF 2.1.0 schema validator, new AST fix templates, RS256 GitHub App JWT signer, and `pip-audit` JSON parser.
2. **Backend Integration & RBAC Tests (`pytest tests/integration/`):**
   - Dedicated `test_rbac_matrix.py`: all **5 roles × every endpoint** across all routers.
   - Cross-organization isolation tests on **every new RLS table** (`plan_definitions`, `organization_usage_periods`, `github_installations`, `generated_reports`, `organization_invitations`, `support_tickets`, `api_keys`, `outbound_webhooks`, `webhook_deliveries`, `organization_security_policies`, `organization_onboarding_state`).
   - Concurrency test for atomic quota enforcement (parallel reviews at `limit - 1`).
   - PostgreSQL-specific tests verifying `FORCE RLS` (non-superuser `sentinel_app`) and `audit_logs` append-only trigger rejection of `UPDATE`/`DELETE`.
   - Upgrade/downgrade Alembic migration tests from `0002_harden_rls_policies` → new revisions → downgrade.
3. **AI & Benchmark Regression Tests (`pytest tests/benchmarks/`):**
   - Run existing deterministic benchmark baseline **and** live ₹0 LLM benchmark (Ollama / Gemini Free) measuring precision, recall, F1, hallucination/ungrounded rejection rate, latency p50/p95, and token spend per 1,000 LOC.
4. **Security Verification:**
   - Run `ruff`, `bandit`, `semgrep`, and `pip-audit` on Sentinel AI's own repository (dogfooding).
   - Verify no secrets in logs, audit `details_json`, exported Markdown/CSV/JSON/SARIF/PDF, or patch downloads.
   - Verify SSRF blocks on outbound webhooks and `allow_external_llm=False` zero-egress guarantee.
5. **Frontend Quality & E2E Tests (₹0 OSS):**
   - Keep `tsc --noEmit` and `eslint .` passing.
   - P3-6: Add **Playwright** E2E suite covering register → onboarding → upload/review → security triage → fix download → invite member → `viewer` read-only UX → reports export → org switch.
6. **Coverage Gate:**
   - Install `pytest-cov` (OSS) to replace the currently unmeasured coverage gap (`--cov=backend --cov=ai --cov=engines --cov=integrations --cov-report=term-missing`).
7. **Live Infrastructure Smoke Tests (₹0):**
   - Local Docker Compose prod-profile boot, Mailpit SMTP receipt, `cloudflared` → GitHub Free App webhook + PR comment + Check Run round-trip, backup/restore drill, and Prometheus/Alertmanager scrape validation.

---

## Commercial Tier Launch Gates

| Tier | Minimum Tasks Required Before Charging | Expected Post-Completion Status |
| :--- | :--- | :--- |
| **STARTER** | `P0-1`, `P0-2`, `P0-3`, `P0-5` | `4 / 4` core features verified live (₹0 LLM verified + quotas enforced) |
| **PROFESSIONAL** | Starter + `P0-4`, `P1-5`, `P1-6`, `P2-4` *(optional P3-1 for multi-lang)* | `5 / 5` core features verified live (Python; multi-lang added in Wave 3) |
| **BUSINESS** | Professional + `P1-1`, `P1-2`, `P1-3`, `P1-4`, `P1-7`, `P1-8` | `5 / 5` core features + Priority Support verified |
| **ENTERPRISE** | Business + `P2-1`, `P2-2`, `P2-3`, `P2-5`, `P2-6`, `P2-7`, `P2-8` | `7 / 7` core features verified (private/air-gapped ready) |

---

## Explicit Constraints Verification Checklist

- [x] Audited the actual repository directly (no assumptions, no invented capabilities).
- [x] Mock/deterministic-fallback features explicitly marked `E`/`C`, **not** counted as completed AI features.
- [x] Zero source code, config, migration, or `.env` files modified.
- [x] Zero credentials printed or exposed.
- [x] Zero external paid services purchased or required.
- [x] **₹0 infrastructure budget** maintained across every wave via open-source / self-hosted / free-tier paths.
- [x] Deliverable saved to [SENTINEL_AI_COMMERCIAL_ROADMAP.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/SENTINEL_AI_COMMERCIAL_ROADMAP.md).

---

## Next Step — Awaiting Approval

Please review and approve:
1. Whether to start with **Wave 0 (P0-1 through P0-5)** in the exact order listed (`P0-1` → `P0-5` → `P0-2` → `P0-3` → `P0-4`).
2. Which **₹0 LLM option** you want to use for `P0-2` live verification: local **Ollama** or **Gemini API free tier** (both work with zero code lock-in once `LLM_BASE_URL` is added).
3. Whether **multi-language support (`P3-1`)** should stay in Wave 3 (Python-first launch) or be pulled earlier into Wave 1/2.
