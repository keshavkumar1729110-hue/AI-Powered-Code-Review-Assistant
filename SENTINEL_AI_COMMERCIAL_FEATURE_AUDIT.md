# Sentinel AI — Commercial Feature Audit (`SENTINEL_AI_COMMERCIAL_FEATURE_AUDIT.md`)

**Audit Date:** 2026-12-19  
**Application Version:** `0.1.0`  
**Alembic Schema Head:** `0002_harden_rls_policies`  
**Audit Mode:** Read-only code & test verification (no source files modified, no deployments executed, no secrets exposed)

---

## Executive Summary

An end-to-end audit of the Sentinel AI codebase (`backend/`, `ai/`, `engines/`, `integrations/`, `frontend/`, `infrastructure/`, `tests/`) was conducted against all **20 proposed commercial features** across the four pricing tiers (**Starter**, **Professional**, **Business**, **Enterprise**).

### Classification Key
- **A** — Fully implemented and verified.
- **B** — Implemented but not fully tested.
- **C** — Partially implemented.
- **D** — Not implemented.
- **E** — Requires external service or infrastructure.

### Overall Feature Distribution (20 Total Features)

| Classification | Count | % | Features |
| :--- | :---: | :---: | :--- |
| **A — Fully implemented & verified** | **4** | 20% | Bug detection *(Python-only)*, Code quality analysis *(Python-only)*, Multi-file analysis *(Python-only)*, Team dashboard |
| **B — Implemented, not fully tested** | **3** | 15% | Review history, Audit logs, Role-based access control *(note `VIEWER` bug below)* |
| **C — Partially implemented** | **5** | 25% | Security vulnerability analysis, Fix recommendations, Centralized reports, Team management, Organization-level controls |
| **D — Not implemented** | **4** | 20% | Monthly review limits & usage tracking, Priority support infrastructure, Custom integrations, Dedicated onboarding capabilities |
| **E — Requires external service / infra** | **4** | 20% | Basic AI code reviews, Advanced AI code reviews, GitHub repository integration, Private deployment |

### Critical Commercial Findings
1. **Zero live AI/LLM or GitHub credentials are configured** in the current environment (`LLM_API_KEY`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_APP_ID`, `GITHUB_WEBHOOK_SECRET`, and `GITHUB_TOKEN` are all `EMPTY`; `LLM_PROVIDER=openai`, `ENVIRONMENT=staging`). All AI and GitHub tests currently rely on deterministic fallbacks or mocked HTTP transports. Per audit rules, **mocked LLM responses are NOT counted as working AI features**.
2. **No billing, subscription, or monthly quota system exists.** `Organization.plan_tier` only accepts `free | pro | enterprise` (`backend/api/organizations.py:22`)—it does not even align with `starter | professional | business | enterprise`—and is never enforced anywhere in the backend.
3. **RBAC `VIEWER` role bug confirmed:** Every single `GET` endpoint in `backend/` requires `require_org_role(OrgRole.MEMBER)` (rank `2`), blocking `OrgRole.VIEWER` (rank `1`) with HTTP `403` on all read endpoints.
4. **Python-only analysis:** Non-Python languages (JS/TS/Java/Go/etc.) are not scanned by AST, Ruff, Bandit, complexity, performance, or GitHub PR ingestion.
5. **Production infrastructure exists only as blueprints:** Docker production files, Terraform definitions, Nginx configs, mTLS sandbox proxy, and backup scripts exist in `infrastructure/`, but **zero production services are provisioned or deployed** (per [PRODUCTION_DEPLOYMENT_REPORT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/PRODUCTION_DEPLOYMENT_REPORT.md)).

### Live Verification Summary (Executed During This Audit)

| Check | Command | Result |
| :--- | :--- | :--- |
| **Backend Test Suite** | `.\.venv\Scripts\python.exe -m pytest -q` | **66 passed, 0 failed, 2 warnings** (`138.40s`) |
| **Backend Linting** | `.\.venv\Scripts\python.exe -m ruff check backend engines ai integrations tests` | **Passed** (`All checks passed!`) |
| **Frontend TypeScript** | `npm.cmd --prefix frontend run typecheck` | **Passed** (`0` errors) |
| **Frontend ESLint** | `npm.cmd --prefix frontend run lint` | **Passed** (`0` errors/warnings) |
| **Frontend Automated Tests** | N/A | **None configured** (`frontend/package.json` has no Jest/Vitest/Playwright) |
| **Line/Branch Coverage %** | N/A | **Not measured** (`pytest-cov` not installed) |
| **External Credential Check** | `get_settings()` boolean key check (no values printed) | All 6 LLM/GitHub keys `EMPTY`; `environment=staging`, `llm_provider=openai` |

*(Benign pytest warnings: `StarletteDeprecationWarning` for `httpx` in `TestClient`, and `PytestCollectionWarning` on `TestRunType` enum in `backend/db/models.py:114`.)*

---

## 1. Master Feature-by-Feature Matrix

| Tier | # | Feature | Status | Frontend | Backend API | DB Models | Test Coverage |
| :--- | :---: | :--- | :---: | :--- | :--- | :--- | :--- |
| **Starter** | 1 | Basic AI code reviews | **E** | `reviews/page.tsx`, `reviews/[id]/page.tsx` | `POST /reviews`, `GET /reviews/{id}` | `Review`, `ChangedFile`, `Finding`, `Evidence` | Deterministic/mock only |
| **Starter** | 2 | Bug detection | **A** | `reviews/page.tsx`, `reviews/[id]/page.tsx` | `POST /reviews`, `GET /findings` | `Review`, `Finding`, `Evidence` | Unit + Integration + Benchmark |
| **Starter** | 3 | Code quality analysis | **A** | `reviews/[id]/page.tsx`, `analytics/page.tsx` | `POST /reviews`, `GET /reviews/{id}` | `Review`, `Finding`, `Evidence` | Unit + Integration |
| **Starter** | 4 | Monthly review limits & usage tracking | **D** | None | None *(only auth/chat rate limits)* | None *(inert `plan_tier` string)* | None |
| **Pro** | 5 | Advanced AI code reviews | **E** | `reviews/[id]/page.tsx`, `assistant/page.tsx`, `rules/page.tsx` | `POST /reviews`, `POST /assistant/chat`, `/rules`, `/learnings` | `Review`, `Finding`, `Evidence`, `ReviewRule`, `Learning`, `Feedback` | Deterministic/mock only |
| **Pro** | 6 | Security vulnerability analysis | **C** | `security/page.tsx`, `reviews/[id]/page.tsx` | `POST /reviews`, `GET /findings?category=...` | `Finding`, `Evidence` | Unit + Integration *(no SCA/multi-lang)* |
| **Pro** | 7 | Multi-file analysis | **A** | `reviews/page.tsx`, `visualizer/page.tsx` | `POST /reviews`, `GET /reviews/{id}/visualizer`, `GET /reviews/{id}/files` | `ChangedFile`, `Review`, `Finding` | Unit + Integration + Benchmark |
| **Pro** | 8 | Fix recommendations | **C** | `verification/page.tsx`, `reviews/[id]/page.tsx`, `diff-viewer.tsx` | `GET /fixes`, `POST /findings/{id}/fixes`, `/fixes/{id}/{approve,reject,verify,verification-status}` | `SuggestedFix`, `TestRun`, `Feedback` | Unit + Integration *(mocked Docker)* |
| **Pro** | 9 | GitHub repository integration | **E** | `repositories/page.tsx`, `reviews/[id]/page.tsx` | `POST /webhooks/github`, `POST /reviews/{id}/publish-github`, `POST /repositories/connect` | `Repository`, `PullRequest`, `Commit`, `ChangedFile`, `Review` | Mock transport only |
| **Business** | 10 | Team dashboard | **A** | `dashboard/overview-view.tsx`, `analytics/page.tsx` | `GET /analytics/overview`, `GET /repositories`, `GET /reviews` | `Repository`, `Review`, `Finding`, `SuggestedFix` | Integration *(no E2E)* |
| **Business** | 11 | Centralized reports | **C** | `reviews/[id]/page.tsx` *(per-review only)* | `GET /reviews/{id}/export?format=markdown\|json` | `Review`, `Finding`, `Evidence` | Integration *(single-review only)* |
| **Business** | 12 | Team management | **C** | `settings/page.tsx` | `GET/POST /organizations/current/members` | `User`, `Organization`, `Membership` | Integration *(add/list only)* |
| **Business** | 13 | Review history | **B** | `reviews/page.tsx`, `analytics/page.tsx`, `overview-view.tsx` | `GET /reviews`, `GET /analytics/overview` | `Review`, `Repository`, `Finding` | Partial *(no pagination/filter tests)* |
| **Business** | 14 | Priority support infrastructure | **D** | None | None | None | None |
| **Enterprise** | 15 | Private deployment | **E** | Containerized (`Dockerfile.frontend.prod`) | Containerized (`Dockerfile.api.prod`, `Dockerfile.worker.prod`) | PostgreSQL 16 + pgvector + RLS | Static config tests only |
| **Enterprise** | 16 | Custom integrations | **D** | None *(GitHub only in UI)* | None *(GitHub only)* | Enum placeholders only (`RepoProvider`) | None |
| **Enterprise** | 17 | Organization-level controls | **C** | `settings/page.tsx`, `app-shell.tsx`, `rules/page.tsx` | `GET/POST /organizations`, `/rules`, `/learnings` | `Organization`, `Membership`, `ReviewRule`, `Learning` | Partial *(no update/delete org)* |
| **Enterprise** | 18 | Audit logs | **B** | `settings/page.tsx` | `GET /organizations/current/audit-logs` | `AuditLog` | Partial *(no 403/pagination/immutability test)* |
| **Enterprise** | 19 | Role-based access control | **B** | `settings/page.tsx` *(no UI gating)* | `require_org_role()` across all routers | `Membership`, `OrgRole` | Partial *(missing role matrix; `VIEWER` bug)* |
| **Enterprise** | 20 | Dedicated onboarding capabilities | **D** | Basic `/register` only | `POST /auth/register` only | `User`, `Organization`, `Membership` | None |

---

## 2. Detailed Feature-by-Feature Audit

### Database Schema Inventory (16 SQLAlchemy ORM Entities)
Defined in [models.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/models.py) across migrations [0001_initial_schema.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/migrations/versions/0001_initial_schema.py) and [0002_harden_rls_policies.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/migrations/versions/0002_harden_rls_policies.py):  
`User`, `Organization`, `Membership`, `Repository`, `PullRequest`, `Commit`, `ChangedFile`, `Review`, `Finding`, `Evidence`, `SuggestedFix`, `TestRun`, `ReviewRule`, `Learning`, `Feedback`, `AuditLog`.  
*(Note: There are no tables for subscriptions, billing invoices, monthly usage quotas, support tickets, invitations, teams/groups, API keys, webhooks/integrations, SSO configs, or onboarding checklists.)*

---

### STARTER TIER

#### 1. Basic AI Code Reviews — **E (Requires external service or infrastructure)**
- **Implementation:**
  - Orchestrator: [orchestrator.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/orchestrator.py) (`execute_python_review`)
  - Async dispatch: [tasks.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/tasks.py) (Celery when Redis reachable, else FastAPI `BackgroundTasks`)
  - AI Router: [provider.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/model_router/provider.py) (`OpenAICompatibleProvider`, `AnthropicProvider`, `GeminiProvider`, `DisabledLLMProvider`)
  - Summary agent: [report_agent.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/report_agent.py)
- **Frontend:** [reviews/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/page.tsx), [reviews/[id]/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/%5Bid%5D/page.tsx)
- **Backend API:** `POST /api/v1/reviews`, `GET /api/v1/reviews/{review_id}` ([router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py))
- **Database Models:** `Review`, `ChangedFile`, `Finding`, `Evidence`
- **Tests Verified:** `test_stage2_reviews_api.py`, `test_stage3_agents.py::test_model_router_handles_llm_payload_and_outage_fallback`, `test_task1_remediation.py::test_gemini_provider_sends_api_key_in_header_not_query_param` — **all mock LLM calls or use `DisabledLLMProvider`**.
- **Dependencies:** External LLM API (`LLM_API_KEY` + `LLM_PROVIDER`: `openai` / `anthropic` / `gemini`), Redis + Celery worker for async scaling.
- **Limitations / Missing:**
  - `LLM_API_KEY` is currently `EMPTY`; runtime executes in `deterministic_fallback` mode (0 LLM tokens, empty `{}` LLM response).
  - Live AI prompt/response quality, rate limits, latency, and cost have never been verified against a real provider in this audit.
  - Python-only (`.py` / `.zip` containing `.py`).
- **Required Tasks:** Provision live LLM API key in staging/prod; execute end-to-end live LLM smoke test verifying real findings, citations, quality, and token tracking; add multi-language support if advertised for Starter.

#### 2. Bug Detection — **A (Fully implemented and verified — Python only)**
- **Implementation:**
  - [python_ast.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/code_parser/python_ast.py) (syntax errors, bare `except:`, duplicate dict keys, mutable defaults)
  - [ruff_runner.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/bug_detection/ruff_runner.py) (`RUFF` rule codes `E,W,F,B,BLE,S,SIM,UP`)
  - [bug_analyst.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/bug_analyst.py) (deterministic signal conversion + optional LLM pass)
  - [verification_agent.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/verification_agent.py) (line-bound grounding + deduplication)
- **Frontend:** [reviews/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/page.tsx), [reviews/[id]/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/%5Bid%5D/page.tsx) (category filters `syntax_error`, `logic_error`, `bug_risk`, `error_handling`)
- **Backend API:** `POST /api/v1/reviews`, `GET /api/v1/reviews/{review_id}`, `GET /api/v1/findings` ([router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/findings/router.py))
- **Database Models:** `Review`, `Finding`, `Evidence`
- **Tests Verified:** `test_stage2_engines.py`, `test_stage2_reviews_api.py`, `test_python_benchmark.py`, `test_task7_benchmark.py` — **passed**.
- **Dependencies:** Local `ruff` binary in Python environment.
- **Limitations:** Python-only. Semantic logic bug discovery beyond AST/Ruff rules requires live `LLM_API_KEY`. Benchmark recall/precision reported in [RELEASE_READINESS_REPORT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/RELEASE_READINESS_REPORT.md) (`F1 ≈ 0.71` Python-only in deterministic mode).

#### 3. Code Quality Analysis — **A (Fully implemented and verified — Python only)**
- **Implementation:**
  - [complexity.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/code_quality/complexity.py) (McCabe cyclomatic complexity, threshold `10`)
  - [static_perf.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/performance/static_perf.py) (nested loops, N+1 query heuristics, blocking calls in `async def`)
  - [ruff_runner.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/bug_detection/ruff_runner.py) (`F`, `B`, `SIM` quality/lint rules)
  - [code_quality_analyst.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/code_quality_analyst.py)
  - [test_analyst.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/test_analyst.py) (untested function heuristics via call matching)
  - Quality scoring in [rules_engine.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/rules_engine.py) and `backend/findings/service.py`
- **Frontend:** [reviews/[id]/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/%5Bid%5D/page.tsx) (score card, test gaps, `code_quality`/`performance` filter), [analytics/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/analytics/page.tsx)
- **Backend API:** `POST /api/v1/reviews`, `GET /api/v1/reviews/{review_id}`, `GET /api/v1/analytics/overview`
- **Database Models:** `Review` (`quality_score`, `token_usage.quality_metrics`), `Finding`, `Evidence`
- **Tests Verified:** `test_stage3_agents.py::test_static_performance_and_complexity_analyzers`, `test_stage3_pipeline_api.py`, `test_stage2_reviews_api.py` — **passed**.
- **Dependencies:** Local Python `ast` + `ruff`.
- **Limitations:** Python-only. No token-based duplicate-code detector (`0.0` recall on duplication suite per [RELEASE_READINESS_REPORT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/RELEASE_READINESS_REPORT.md)). `TestAnalystAgent` uses heuristic AST call matching, not runtime coverage.

#### 4. Monthly Review Limits and Usage Tracking — **D (Not implemented)**
- **Implementation:** None.
  - Related (non-commercial) utilities that **do not** implement monthly quotas:
    - [rate_limit.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/core/rate_limit.py): Fixed-window per-IP/user rate limiter for **auth** (`10/60s`) and **assistant chat** (`20/60s`) only—not applied to `POST /api/v1/reviews` or monthly billing periods.
    - `Review.token_usage`: Stores per-review LLM token counts, not aggregated into monthly org quotas.
    - `Organization.plan_tier`: Inert string restricted to `free | pro | enterprise` (`backend/api/organizations.py:22`); never checked by any review/feature guard.
- **Frontend:** None (no usage meter, quota warning, upgrade prompt, or billing page).
- **Backend API:** None.
- **Database Models:** None (missing `usage_periods` / `subscription_plans` / `plan_entitlements` / `billing_events` tables).
- **Tests Verified:** None.
- **Required Tasks:**
  1. Align `Organization.plan_tier` enum to `starter | professional | business | enterprise`.
  2. Define plan entitlements (monthly review cap, seat limit, repo limit, feature flags).
  3. Add atomic monthly usage counter table (or Redis+DB reconciled counter) scoped by `(organization_id, YYYY-MM)`.
  4. Enforce quota check in `POST /api/v1/reviews` and `POST /api/v1/webhooks/github` (return HTTP `402`/`429` with clear error code).
  5. Expose `GET /api/v1/organizations/current/usage` and render usage meter + limit warnings in UI.
  6. Integrate payment/billing provider (e.g., Stripe webhooks) if self-serve subscriptions are planned.

---

### PROFESSIONAL TIER

#### 5. Advanced AI Code Reviews — **E (Requires external service or infrastructure)**
- **Implementation:**
  - 8-agent pipeline in [pipeline.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/pipeline.py) (`coordinator`, `bug_analyst`, `security_analyst`, `performance_analyst`, `code_quality_analyst`, `architecture_analyst`, `verification_agent`, `test_analyst`, `report_agent`)
  - Tiered model routing (`fast` vs `reasoning`, 40,000-token budget cap) in [provider.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/model_router/provider.py)
  - Prompt-injection nonce hardening in [security.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/prompts/security.py)
  - Analysis caching in [cache.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/cache.py)
  - Custom rules & learning prompt injection in [rules_engine.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/rules_engine.py)
  - Contextual AI Developer Assistant in [router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/assistant/router.py)
- **Frontend:** [reviews/[id]/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/%5Bid%5D/page.tsx), [assistant/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/assistant/page.tsx), [rules/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/rules/page.tsx)
- **Backend API:** `POST /api/v1/reviews`, `POST /api/v1/assistant/chat`, `GET/POST/PATCH /api/v1/rules`, `GET/PATCH /api/v1/learnings`, `POST /api/v1/findings/{id}/feedback`
- **Database Models:** `Review`, `Finding`, `Evidence`, `ReviewRule`, `Learning`, `Feedback`
- **Tests Verified:** `test_stage3_agents.py`, `test_stage3_pipeline_api.py`, `test_stage5_api.py`, `test_task1_remediation.py::test_pipeline_applies_review_rules_learnings_and_analysis_cache` — **mocked/deterministic only**.
- **Dependencies:** Live `LLM_API_KEY`, Redis (for `AnalysisCache` persistence).
- **Limitations / Missing:**
  - `LLM_API_KEY` is `EMPTY`; live multi-agent AI reasoning and live assistant chat are unverified.
  - `Learning.embedding` (`EmbeddingVector(1536)` in `models.py:527`) is **never generated, stored, or queried** via `pgvector` similarity search.
  - `CoordinatorAgent` caps LLM file prioritization at 20 files (`coordinator.py:57`).
  - Plan-based gating (locking advanced features behind Professional+) is not implemented.
- **Required Tasks:** Configure live LLM API key and benchmark quality/latency/cost across multi-agent runs; implement `pgvector` embedding generation & semantic retrieval for `Learning` (or remove unused column/flag); gate tier access via plan entitlements.

#### 6. Security Vulnerability Analysis — **C (Partially implemented)**
- **Implementation:**
  - Bandit SAST with CWE/OWASP mapping: [bandit_runner.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/security_analysis/bandit_runner.py)
  - Hardcoded secret scanner (regex + Shannon entropy + automatic redaction): [secret_scanner.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/security_analysis/secret_scanner.py), [redaction.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/redaction.py)
  - Semgrep SAST runner with offline cached-rule support and writable `HOME` fallback: [semgrep_runner.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/security_analysis/semgrep_runner.py)
  - Ruff `S*` security checks: [ruff_runner.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/bug_detection/ruff_runner.py)
  - Security analyst agent: [security_analyst.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/security_analyst.py)
- **Frontend:** [security/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/security/page.tsx) (lists `security` and `secret_exposure` findings with CWE/OWASP badges), [reviews/[id]/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/%5Bid%5D/page.tsx)
- **Backend API:** `POST /api/v1/reviews`, `GET /api/v1/findings?category=security|secret_exposure`
- **Database Models:** `Finding` (`cwe_id`, `owasp_category`), `Evidence`
- **Tests Verified:** `test_stage2_engines.py`, `test_stage4_fixes_and_sandbox.py::test_semgrep_runner_*` (mocked subprocess), `test_stage2_reviews_api.py`. *(Per [FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md), offline Semgrep `1.189.0` also passed in `sentinel-worker:0.1.0` container.)*
- **Dependencies:** `bandit`, `ruff`, optional `semgrep` CLI + pre-cached rules, live `LLM_API_KEY` for AI security reasoning.
- **Limitations / Missing:**
  - **No SCA / dependency vulnerability scanning** (e.g., `pip-audit` / `safety` / lockfile CVE scan) in the review pipeline.
  - **Python-only** (no JS/TS/Java/Go/IaC/Dockerfile SAST).
  - **No inter-procedural taint analysis** (only intra-procedural AST data-flow in `graph_builder.py`).
  - `semgrep` CLI is optional and silently skipped if absent locally.
  - `SecurityAnalystAgent` LLM pass unverified (`LLM_API_KEY` empty).
  - Security Center UI lacks severity filtering, search, bulk dismiss/triage, or suppression workflow.
- **Required Tasks:** Integrate SCA (`pip-audit`/OSV) into `orchestrator.py`; add multi-language SAST rule packs if needed; add filtering/triage controls on `security/page.tsx`; verify LLM security pass with live credentials.

#### 7. Multi-File Analysis — **A (Fully implemented and verified — Python only)**
- **Implementation:**
  - Multi-file `.zip` / `.py` ingestion with zip-slip/symlink/size guards: [ingestion.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/repositories/ingestion.py)
  - Cross-file import dependency graph + DFS cycle detection + fan-in metrics: [dependency_graph.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/code_parser/dependency_graph.py)
  - Architecture analyst agent: [architecture_analyst.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/ai/agents/architecture_analyst.py)
  - Execution graph builder (call graph, dependency graph, CFG, intra-procedural data-flow): [graph_builder.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/code_visualization/graph_builder.py)
  - Tree-sitter parsing: [treesitter_parser.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/code_parser/treesitter_parser.py)
- **Frontend:** [reviews/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/page.tsx), [visualizer/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/visualizer/page.tsx) (React Flow interactive viewer)
- **Backend API:** `POST /api/v1/reviews`, `GET /api/v1/reviews/{review_id}/visualizer`, `GET /api/v1/reviews/{review_id}/files` ([router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/visualizer/router.py))
- **Database Models:** `ChangedFile`, `Review`, `Finding`
- **Tests Verified:** `test_stage3_agents.py::test_treesitter_and_dependency_graph_detect_cycles`, `test_stage3_pipeline_api.py`, `test_stage5_assistant_and_visualizer.py`, `test_stage5_api.py` — **passed**.
- **Dependencies:** `tree-sitter`, `@xyflow/react` (frontend).
- **Limitations:** Python-only; `CoordinatorAgent` limits LLM pass to top 20 prioritized files (`coordinator.py:57`); data-flow trace is intra-procedural only (cross-file taint propagation not implemented).

#### 8. Fix Recommendations — **C (Partially implemented)**
- **Implementation:**
  - Deterministic AST-safe patch generator for **6 Python patterns**: bare `except:`, single-line mutable defaults (`[]`/`{}`), `subprocess` `shell=True`, `eval(`, hardcoded secret assignment, blocking `time.sleep(` in `async def` ([fix_generator.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/testing/fix_generator.py))
  - Optional LLM synthesis fallback (`_try_llm_fix_synthesis`, unverified live)
  - Diff patch applier with traversal & syntax safety checks ([patch_applier.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/testing/patch_applier.py))
  - Fail-closed Docker sandbox runner ([sandbox_runner.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/engines/verification/sandbox_runner.py)) + mTLS policy proxy ([proxy.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/sandbox-proxy/proxy.py))
  - Celery task & polling state endpoint ([tasks.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/fixes/tasks.py))
- **Frontend:** [verification/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/verification/page.tsx), [reviews/[id]/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/%5Bid%5D/page.tsx) (both now include async Celery polling), [diff-viewer.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/components/diff-viewer.tsx)
- **Backend API:** `GET /api/v1/fixes`, `POST /api/v1/findings/{id}/fixes`, `POST /api/v1/fixes/{id}/approve`, `POST /api/v1/fixes/{id}/reject`, `POST /api/v1/fixes/{id}/verify`, `GET /api/v1/fixes/{id}/verification-status` ([router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/fixes/router.py))
- **Database Models:** `SuggestedFix`, `TestRun`, `Feedback`
- **Tests Verified:** `test_stage4_fixes_and_sandbox.py`, `test_stage4_fix_workflow_api.py`, `test_task1_remediation_api.py::test_fix_verification_dispatches_via_celery_with_org_rls_context` — **passed** (with mocked Docker CLI in unit tests; real container isolation verified earlier in Task 11C per [FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md)).
- **Dependencies:** Live `LLM_API_KEY` (for findings outside the 6 deterministic templates); Docker + `sentinel-sandbox` + `sentinel-sandbox-proxy` mTLS infrastructure (for `container_isolated=True` verification).
- **Limitations / Missing:**
  - Only 6 hardcoded fix templates work without an LLM.
  - LLM fix synthesis (`_try_llm_fix_synthesis`) is unverified live.
  - No one-click apply to repository branch / GitHub PR commit / downloadable patch bundle.
  - `POST /findings/{id}/fixes` exists on backend but has no UI button to regenerate fixes on demand.
  - Sandbox verification fails closed (`container_isolated=False`) in bare environments without Docker + proxy.
- **Required Tasks:** Verify LLM fix synthesis against live provider; expand deterministic/LLM fix coverage; add PR branch/commit patch application (approval-gated) or patch download button; expose `Generate Fix` button in UI; provision sandbox-proxy runtime in target host.

#### 9. GitHub Repository Integration — **E (Requires external service or infrastructure)**
- **Implementation:**
  - Paginated GitHub REST v3 client: [client.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/integrations/github/client.py)
  - Constant-time HMAC-SHA256 signature verification & 24h Redis replay guard: [webhook.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/integrations/github/webhook.py)
  - Idempotent PR summary & inline review comment publisher: [publisher.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/integrations/github/publisher.py)
  - Webhook receiver (`pull_request` opened/synchronize/reopened, `issue_comment` `@sentinel-ai review` / `/sentinel review`) & approval-gated publish endpoint: [webhooks.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/webhooks.py)
- **Frontend:** [repositories/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/repositories/page.tsx) (manual `owner/repo` entry with setup instructions), [reviews/[id]/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/%5Bid%5D/page.tsx) ("Approve & Publish to GitHub" button)
- **Backend API:** `POST /api/v1/webhooks/github`, `POST /api/v1/reviews/{review_id}/publish-github`, `POST /api/v1/repositories/connect`
- **Database Models:** `Repository`, `PullRequest`, `Commit`, `ChangedFile`, `Review`, `AuditLog`
- **Tests Verified:** `test_stage6_github.py`, `test_stage6_github_and_rules_api.py`, `test_task1_remediation_api.py::test_github_issue_comment_webhook_*` — **all use `httpx.MockTransport`**.
- **Dependencies:** GitHub App or Personal Access Token (`GITHUB_TOKEN`), `GITHUB_WEBHOOK_SECRET`, public HTTPS webhook URL, Redis (for replay protection across replicas).
- **Limitations / Missing:**
  - All 5 GitHub env vars (`GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`, `GITHUB_APP_ID`, `GITHUB_WEBHOOK_SECRET`, `GITHUB_TOKEN`) are currently **`EMPTY`**.
  - **GitHub OAuth SSO login is NOT implemented** (`backend/authentication/router.py:151-157` returns `503` or `400`).
  - No GitHub App installation callback, automatic webhook registration, per-org installation token exchange/rotation, or repository picker UI.
  - Only a single global server-wide `GITHUB_TOKEN` is supported (major multi-tenant limitation for SaaS!).
  - Analyzes `.py` files only from PR diffs.
  - No full-repo clone/baseline indexing (only changed `.py` files fetched via REST `/contents`).
  - No GitHub Check Runs / commit status checks (merge-blocking CI gate).
- **Required Tasks:** Register GitHub App; implement per-org GitHub App installation + short-lived installation token minting; implement GitHub OAuth login flow; add repository browser/picker UI; add GitHub Check Runs API for quality gates; verify live webhook + comment publish end-to-end against a real test repo.

---

### BUSINESS TIER

#### 10. Team Dashboard — **A (Fully implemented and verified)**
- **Implementation:**
  - Org-scoped analytics aggregation (KPIs, severity/category/verification breakdowns, CWE counts, fix acceptance & verification rates, latency min/max/p50/p95, daily time-series trends): [router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/analytics/router.py)
- **Frontend:** [overview-view.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/dashboard/overview-view.tsx), [analytics/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/analytics/page.tsx) (window & repo filters, live KPI strip, trend bars, recent reviews)
- **Backend API:** `GET /api/v1/analytics/overview`, `GET /api/v1/repositories`, `GET /api/v1/reviews`
- **Database Models:** `Repository`, `Review`, `Finding`, `SuggestedFix`
- **Tests Verified:** `test_foundation_api.py::test_organization_isolation_rbac_repositories_and_analytics`, `test_stage7_analytics_api.py`, plus frontend `typecheck`/`lint`.
- **Dependencies:** PostgreSQL/SQLite; org context via `X-Organization-ID`.
- **Limitations:** No per-team/sub-group or per-developer metrics inside an org (org- and repo-level only); no automated Playwright/Cypress E2E browser tests; `VIEWER` role is blocked (`require_org_role(OrgRole.MEMBER)`).

#### 11. Centralized Reports — **C (Partially implemented)**
- **Implementation:**
  - Single-review Markdown and JSON report renderer: [exporter.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/exporter.py)
- **Frontend:** [reviews/[id]/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/%5Bid%5D/page.tsx) (`Markdown` and `JSON` download buttons for an individual review)
- **Backend API:** `GET /api/v1/reviews/{review_id}/export?format=markdown|json` ([router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py))
- **Database Models:** `Review`, `Finding`, `Evidence` (no saved `reports` archive table)
- **Tests Verified:** `test_stage2_reviews_api.py` (tests per-review Markdown/JSON export).
- **Dependencies:** None beyond DB.
- **Limitations / Missing:**
  - **No organization-wide / cross-repository centralized report export** (e.g., export all open vulnerabilities across all repos).
  - **No PDF, CSV, or SARIF export formats** (only Markdown and JSON per review).
  - **No scheduled/recurring report delivery** (email/Slack).
  - **No compliance report templates** (SOC 2, ISO 27001, OWASP executive summary).
  - **No centralized Reports page** or persisted report archive.
- **Required Tasks:** Add `GET /api/v1/reports/export` (org/repo/date-range/severity filtered CSV, JSON, Markdown, SARIF, PDF); build `/reports` UI page; add optional scheduled report jobs + email delivery.

#### 12. Team Management — **C (Partially implemented)**
- **Implementation:**
  - Organization & membership endpoints: [organizations.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/organizations.py) (`GET/POST /organizations`, `GET/POST /organizations/current/members`)
- **Frontend:** [settings/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/settings/page.tsx) (add registered user by email + role, list members, create org)
- **Backend API:** `GET /api/v1/organizations/current/members`, `POST /api/v1/organizations/current/members`
- **Database Models:** `User`, `Organization`, `Membership`
- **Tests Verified:** `test_foundation_api.py::test_organization_isolation_rbac_repositories_and_analytics` (verifies adding an already-registered user).
- **Dependencies:** None currently (missing email/SMTP provider for invites).
- **Limitations / Missing:**
  - **Cannot invite unregistered users:** `POST /organizations/current/members` returns `404 No user registered with email` (`organizations.py:149-150`). No email invite tokens, acceptance flow, or SMTP/SES/Resend integration.
  - **No member role update endpoint (`PATCH /members/{id}`)** or UI.
  - **No member removal endpoint (`DELETE /members/{id}`)** or UI.
  - **No ownership transfer** or last-owner removal protection.
  - **No sub-teams / departments / repo-level team assignments.**
  - **No seat-count limit enforcement** or pending invitations list.
- **Required Tasks:** Add `organization_invitations` table + email sending service + invite accept route; implement `PATCH` (update role) and `DELETE` (remove member) with owner protection and audit logging; add optional sub-teams model; update `settings/page.tsx` with role-change, remove, and pending-invite UI.

#### 13. Review History — **B (Implemented but not fully tested)**
- **Implementation:**
  - Paginated list endpoint (`page`, `limit`, `repository_id` query params): `GET /api/v1/reviews` ([router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py))
  - Recent 15 reviews embedded in `GET /api/v1/analytics/overview` ([router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/analytics/router.py))
- **Frontend:** [reviews/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/reviews/page.tsx), [analytics/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/analytics/page.tsx), [overview-view.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/dashboard/overview-view.tsx)
- **Backend API:** `GET /api/v1/reviews`, `GET /api/v1/analytics/overview`
- **Database Models:** `Review`, `Repository`, `Finding`
- **Tests Verified:** `test_foundation_api.py` (empty list), `test_stage2_reviews_api.py`, `test_stage7_analytics_api.py`.
- **Limitations / Test Gaps:**
  - `sentinelApi.listReviews()` ([api.ts](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/services/api.ts)) accepts **zero pagination or filter arguments**—UI only displays the first 20 reviews.
  - No filter by status, source type (`upload` vs `pr`), repository, date range, or triggering user on `/reviews`.
  - No automated test covering multi-page pagination or `repository_id` filtering on `GET /api/v1/reviews`.
  - `Organization.retention_days` column is never enforced by any archival/purge job.
- **Required Tasks:** Expose pagination and filters (`repository_id`, `status`, `source_type`, date range) in `api.ts` and `reviews/page.tsx`; add integration tests for pagination/filtering; implement retention cleanup job if advertised as tier-differentiated history.

#### 14. Priority Support Infrastructure — **D (Not implemented)**
- **Implementation:** None. No support ticket endpoints, SLA tracking, escalation routing, email/Slack/Zendesk/Intercom integration, status page, or in-app help/support UI exist anywhere in the codebase.
- **Frontend:** None.
- **Backend API:** None.
- **Database Models:** None.
- **Tests Verified:** None.
- **Required Tasks:** Select support backend (Zendesk/Intercom/Linear/internal tickets); add support widget or `/support` page sending org/tier/priority metadata; add SLA routing/escalation rules for Business/Enterprise tiers; integrate transactional email notifications.

---

### ENTERPRISE TIER

#### 15. Private Deployment — **E (Requires external service or infrastructure)**
- **Implementation (Preparation Artifacts Only):**
  - Production Compose: [docker-compose.prod.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docker-compose.prod.yml), [docker-compose.prod.cloud.yml](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/docker/docker-compose.prod.cloud.yml)
  - Hardened Dockerfiles: `infrastructure/docker/Dockerfile.{api,worker,frontend,sandbox,sandbox-proxy}.prod`
  - Terraform blueprint (AWS VPC, RDS PG16, ElastiCache Redis 7, EFS, KMS, Secrets Manager, ALB, ASG): [infrastructure/terraform/README.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/infrastructure/terraform/README.md)
  - DB bootstrap (`sentinel_migrator` / `sentinel_app` non-superuser RLS): `infrastructure/database/prod-bootstrap.sql`
  - Reverse proxy, mTLS sandbox proxy, backups, Prometheus/Alertmanager configs: `infrastructure/nginx/`, `infrastructure/sandbox-proxy/`, `infrastructure/backup/`, `infrastructure/monitoring/`
- **Frontend / Backend API:** Containerized with healthchecks (`GET /api/v1/health`, `GET /api/v1/health/sandbox`).
- **Database Models:** PostgreSQL 16 + `pgvector` + `FORCE ROW LEVEL SECURITY`.
- **Tests Verified:** `test_task2_frontend_and_docker.py`, `test_security_and_config.py` (static config validation & Redis mTLS tests). Prior local Docker build/mTLS checks recorded in [FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/docs/FINAL_DOCKER_SANDBOX_REMEDIATION_REPORT.md).
- **Dependencies:** Customer cloud/VPC/bare-metal host, CA-signed TLS/mTLS certificates, Secrets Manager/Vault, container registry, optional gVisor runtime (`runsc`), LLM endpoint (or self-hosted vLLM via `OpenAICompatibleProvider`—note: `OPENAI_BASE_URL` env setting is **not** exposed in `Settings`!).
- **Limitations / Missing:**
  - **Zero cloud/production environments are provisioned or deployed.**
  - **No Helm chart / Kubernetes manifests** for enterprise K8s clusters.
  - **No self-hosted `LLM_BASE_URL` setting** in [config.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/core/config.py) (even though `OpenAICompatibleProvider` accepts `base_url`, `_build_provider_from_settings()` doesn't pass it!).
  - No customer license key/air-gapped packaging workflow or automated upgrade tooling.
  - Automated backups & Prometheus/Alertmanager stacks are prepared as files only, not deployed or live-tested on target infra.
- **Required Tasks:** Expose `LLM_BASE_URL` in `Settings` for private vLLM/Azure OpenAI endpoints; create Helm charts if K8s is targeted; provision CA certs/cloud infra/Secrets Manager; execute full backup/restore drill & monitoring smoke test on target private environment.

#### 16. Custom Integrations — **D (Not implemented)**
- **Implementation:** None beyond GitHub PR webhooks (covered under Professional #9).
  - Note: `RepoProvider` enum in [models.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/models.py) lists `gitlab`, `bitbucket`, `ado`, **but zero clients, webhook handlers, or UI options exist for them** (`repositories/page.tsx:107-113` only offers `upload` and `github`). Enum placeholders are **not** counted as implemented.
  - Custom review rules (`/api/v1/rules`) exist for code policies, not external system integrations.
- **Frontend:** None.
- **Backend API:** None (no outbound webhooks, no API key / PAT management, no GitLab/Bitbucket/ADO/Jira/Slack/Linear/CI plugin endpoints).
- **Database Models:** None (missing `api_keys`, `outbound_webhooks`, `webhook_deliveries`, `integration_connections`).
- **Tests Verified:** None.
- **Required Tasks:** Build org-scoped API keys / PATs (hashed, scoped, revocable) for customer CI/CD automation; add outbound generic webhook subscriptions with HMAC signing & retries; implement GitLab/Bitbucket/Azure DevOps adapters if marketed; add Jira/Slack/Linear/Teams notification integrations; build Integrations management UI.

#### 17. Organization-Level Controls — **C (Partially implemented)**
- **Implementation:**
  - Multi-tenant `Organization` model (`name`, `slug`, `plan_tier`, `retention_days`, `vector_indexing_enabled`) in [models.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/models.py)
  - Create/list organizations: [organizations.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/organizations.py)
  - PostgreSQL RLS context isolation: [session.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/session.py), [0002_harden_rls_policies.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/migrations/versions/0002_harden_rls_policies.py)
  - Org-scoped review rules & quality gates: [router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/rules/router.py)
- **Frontend:** [settings/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/settings/page.tsx), [app-shell.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/components/app-shell.tsx) (org switcher), [rules/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/rules/page.tsx)
- **Backend API:** `GET /api/v1/organizations`, `POST /api/v1/organizations`, `GET/POST/PATCH /api/v1/rules`
- **Database Models:** `Organization`, `Membership`, `ReviewRule`, `Learning`
- **Tests Verified:** `test_foundation_api.py`, `test_migration_consistency.py`, `test_task1_remediation.py::test_rls_migration_is_fail_closed_and_session_reapplies_context`.
- **Limitations / Missing:**
  - **No `PATCH /api/v1/organizations/current` or `DELETE /api/v1/organizations/current` endpoint or UI** to rename, update settings, or delete an org.
  - `retention_days` and `vector_indexing_enabled` are **stored/returned only—never editable or enforced** by runtime logic.
  - **No enterprise controls:** SAML/OIDC SSO, SCIM provisioning, IP allowlisting, BYOK LLM keys/provider selection, domain verification, enforced MFA, or data-residency controls.
- **Required Tasks:** Implement `PATCH`/`DELETE` org endpoints + settings form; wire `retention_days` to a scheduled purge job; implement SAML/OIDC SSO & SCIM; add IP allowlist, MFA, and org-level BYOK LLM configuration.

#### 18. Audit Logs — **B (Implemented but not fully tested)**
- **Implementation:**
  - Helper: [audit.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/core/audit.py) (`record_audit_log`)
  - Events recorded across auth (`user.registered`, `user.login`, `user.logout`), org (`organization.created`, `organization.member_added`), repos (`repository.connected`), reviews (`review.submitted`), GitHub (`webhook.github_pr`, `github.review_published`), fixes (`fix.generated`, `fix.approved`, `fix.rejected`, `fix.verified`), rules (`rule.created`), and feedback (`finding.feedback_submitted`).
- **Frontend:** [settings/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/settings/page.tsx) (displays action, resource type/ID, timestamp; shows notice on `403`)
- **Backend API:** `GET /api/v1/organizations/current/audit-logs` (`Admin+`, paginated `page`/`limit`) ([organizations.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/organizations.py))
- **Database Models:** `AuditLog` (`organization_id`, `actor_user_id`, `action`, `resource_type`, `resource_id`, `ip_address`, `user_agent`, `details_json`, `created_at`)
- **Tests Verified:** `test_foundation_api.py` (verifies `user.registered`, `organization.member_added`, `repository.connected`).
- **Limitations / Test Gaps:**
  - **Immutability is convention only** — no PostgreSQL trigger or `REVOKE UPDATE, DELETE` prevents altering/deleting `audit_logs` rows.
  - Missing audit events for `PATCH /rules/{id}`, `PATCH /learnings/{id}`, failed login attempts, and token refresh events.
  - No automated tests asserting `403` for `member`/`reviewer`/`viewer` on `/audit-logs` or verifying pagination boundaries.
  - UI lacks pagination, action/actor/date filtering, detail/IP display, and CSV/JSON/SIEM export.
- **Required Tasks:** Add DB-level append-only trigger / revoke `UPDATE`/`DELETE` on `audit_logs`; log rule/learning toggles and failed logins; add filtering + pagination + CSV/JSON/SIEM export API & UI; expand audit-log RBAC test coverage.

#### 19. Role-Based Access Control (RBAC) — **B (Implemented but not fully tested)**
- **Implementation:**
  - 5-tier hierarchy (`viewer < member < reviewer < admin < owner`) in [models.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/db/models.py) and [dependencies.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/authentication/dependencies.py) (`require_org_role`)
  - Enforced across all org-scoped FastAPI routers and reinforced by PostgreSQL RLS (`0002_harden_rls_policies.py`).
- **Frontend:** [settings/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/settings/page.tsx) (role selector when adding a member), [app-shell.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/components/app-shell.tsx) (displays active role in org dropdown)
- **Backend API:** `require_org_role(...)` applied to 27 route handlers across 9 routers.
- **Database Models:** `Membership`, `OrgRole`
- **Tests Verified:** `test_foundation_api.py` (cross-org `403`, viewer cannot connect repo), `test_stage4_fix_workflow_api.py`, `test_stage6_github_and_rules_api.py`.
- **Verified Bug & Limitations:**
  - **Confirmed Bug (`VIEWER` role unusable):** Every single `GET` endpoint in `backend/` requires `require_org_role(OrgRole.MEMBER)` (rank `2`). Zero endpoints use `OrgRole.VIEWER` (rank `1`). A user added as `viewer` gets HTTP `403` on Overview, Repositories, Reviews, Findings, Fixes, Rules, Learnings, Visualizer, Assistant, Analytics, and Members.
  - Missing role-matrix integration test covering all 5 roles across all endpoints (e.g., `admin` attempting to assign `owner`, `member` hitting `reviewer`/`admin` routes).
  - No role update/revoke API (`PATCH`/`DELETE` member).
  - Frontend does not hide/disable unauthorized buttons/forms based on the user's role.
  - No custom enterprise roles, per-repository ACLs, or SSO/SCIM group-to-role mapping.
- **Required Tasks:** Fix read endpoints to `require_org_role(OrgRole.VIEWER)` where read-only access is intended; add comprehensive 5-role × endpoint RBAC test matrix; implement member role-change/removal APIs; gate UI controls by role; add per-repo/custom roles & SSO group mapping for Enterprise.

#### 20. Dedicated Onboarding Capabilities — **D (Not implemented)**
- **Implementation:** None beyond self-serve `POST /api/v1/auth/register` (creates user + personal org as `owner`).
- **Frontend:** Basic [register/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/register/page.tsx) form only (note: `frontend/app/roadmap/page.tsx` is a static module directory card pointing to active pages, not an onboarding wizard).
- **Backend API:** None (no onboarding state, provisioning automation, checklist API, or sample repo seeder).
- **Database Models:** None.
- **Tests Verified:** None.
- **Required Tasks:** Add onboarding workflow state/checklist API & guided UI (connect GitHub → configure rules → run first review → invite team); build enterprise tenant provisioning CLI/API; document/automate SSO/SCIM onboarding playbooks.

---

## 3. API & Database Dependency Summary

- **External Runtime Dependencies:**
  - **PostgreSQL 16 + `pgvector` + `pgcrypto`** (`DATABASE_URL` non-superuser `sentinel_app` role; separate `MIGRATION_DATABASE_URL` `sentinel_migrator` role in prod).
  - **Redis 7** (`REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`; mTLS supported in prod) for Celery queue, JWT revocation (`revocation.py`), rate limits (`rate_limit.py`), `AnalysisCache` (`ai/cache.py`), and GitHub webhook replay guard (`webhook.py`).
  - **LLM Provider API** (`LLM_API_KEY` + `LLM_PROVIDER`: `openai` | `anthropic` | `gemini`) — currently **unconfigured (`EMPTY`)**.
  - **GitHub API / App / Webhooks** (`GITHUB_TOKEN`, `GITHUB_WEBHOOK_SECRET`, `GITHUB_APP_ID`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET`) — currently **unconfigured (`EMPTY`)**.
  - **Container Sandbox Runtime** (Docker + `sentinel-sandbox` + `sentinel-sandbox-proxy` mTLS; optional gVisor `runsc`) — required for `container_isolated=True` fix verification.
  - **Semgrep CLI + Cached Rules** (`/home/sentinel/.semgrep/rules/p-python.yml` or `SEMGREP_RULES_PATH`) — optional locally, bundled in `Dockerfile.worker.prod`.
  - **Missing Infrastructure Dependencies (needed for commercial tiers):** Billing provider (e.g., Stripe), Transactional Email (SES/Resend/SMTP for invites & reports), Support/Ticketing platform (Zendesk/Intercom/Linear), Enterprise IdP (SAML 2.0 / OIDC / SCIM), Cloud Secrets Manager / KMS / monitoring deployment.

---

## 4. Commercial Readiness Assessment by Pricing Tier

| Pricing Tier | Feature Breakdown | Readiness Verdict | Rationale & Launch Blockers |
| :--- | :--- | :---: | :--- |
| **STARTER** | `1 × E`, `2 × A`, `1 × D` | **NOT READY** *(25% ready for commercial billing; 50% core static works)* | Deterministic Python bug detection & code quality analysis are solid and tested (`A`), **but** live AI reviews require `LLM_API_KEY` + live validation (`E`) and **monthly review limits & usage tracking are completely missing (`D`)**. Cannot sell metered Starter plans without quota enforcement and live LLM verification. |
| **PROFESSIONAL** | `2 × E`, `1 × A`, `2 × C` | **NOT READY** *(20% fully verified; rest partial or unconfigured)* | Multi-file Python analysis works well (`A`). Security analysis lacks SCA/dependency scanning and non-Python SAST (`C`); fix recommendations only cover 6 deterministic templates without live LLM or PR-apply (`C`); advanced AI reviews & GitHub integration are unconfigured (`E`, all keys `EMPTY`, single global `GITHUB_TOKEN`, no OAuth/App install flow). |
| **BUSINESS** | `1 × A`, `1 × B`, `2 × C`, `1 × D` | **NOT READY** *(Core dashboard works, collaboration & support missing)* | Team dashboard (`A`) is genuinely strong. Review history (`B`) lacks UI pagination/filters; centralized reports (`C`) lack org-wide/PDF/CSV/SARIF/scheduled exports; team management (`C`) cannot invite unregistered users, change roles, or remove members; **priority support infrastructure is missing (`D`)**. |
| **ENTERPRISE** | `1 × E`, `2 × B`, `1 × C`, `2 × D` | **NOT READY** *(Blueprints prepared; governance & enterprise features incomplete)* | Production Docker/Terraform blueprints exist (`E`, not deployed). RBAC (`B`) has a confirmed `VIEWER` read-endpoint bug and no role-change/removal API; audit logs (`B`) lack DB-enforced immutability, filtering, & SIEM export; org controls (`C`) lack `PATCH`/`DELETE`, SSO/SAML/OIDC, & BYOK; **custom integrations (`D`)** and **dedicated onboarding (`D`)** do not exist. |

---

## 5. Prioritized Development Roadmap (Pending Approval)

> **Status:** No code has been modified. Wait for explicit approval before implementing any task below.

### P0 — Minimum Viable Commercial Launch Blockers
1. **Fix `VIEWER` RBAC bug & complete role-matrix tests** (change read-only `GET` routes from `OrgRole.MEMBER` to `OrgRole.VIEWER`; add 5-role × endpoint test matrix).
2. **Enable & verify live external integrations in staging** (`LLM_API_KEY` + live AI review/assistant/fix-synthesis benchmarks; `LLM_BASE_URL` setting in `config.py`).
3. **Align `plan_tier` & implement monthly review limits / usage tracking** (`starter | professional | business | enterprise`, entitlement flags, atomic monthly counters, enforcement on `POST /reviews` & `POST /webhooks/github`, UI usage meter, Stripe/billing integration).
4. **Upgrade GitHub integration for multi-tenant SaaS** (GitHub App installation flow, per-org token exchange, repo picker UI, live webhook + publish smoke test, GitHub OAuth login).

### P1 — Professional & Business Completeness
5. **Complete Team Management** (`PATCH`/`DELETE` member, owner protection, email invitation table + SMTP/Resend delivery, pending invites UI).
6. **Complete Centralized Reports & Review History** (org-wide CSV/JSON/Markdown/SARIF/PDF exports, pagination + filters in `reviews/page.tsx` and `api.ts`).
7. **Expand Security & Fix Capabilities** (integrate `pip-audit`/OSV dependency scanning into `orchestrator.py`; add Security Center filtering/triage; add UI `Generate Fix` button & patch download/PR-suggestion export).
8. **Build Priority Support Infrastructure** (helpdesk integration/ticketing API, SLA priority tagging, in-app support widget).

### P2 — Enterprise Readiness & Deployment
9. **Harden Audit Logs & Org Controls** (PostgreSQL append-only trigger / revoke `UPDATE`/`DELETE`, audit toggle/failed-login events, UI filters + SIEM/CSV export, `PATCH`/`DELETE` org endpoints, enforce `retention_days` purge job).
10. **Enterprise Auth & Governance** (SAML/OIDC SSO, SCIM provisioning, IP allowlisting, org-level BYOK LLM keys, custom/per-repo roles).
11. **Custom Integrations & Onboarding** (org API keys/PATs, outbound signed webhooks, GitLab/Bitbucket/ADO adapters, Slack/Jira/Linear alerts, guided onboarding wizard & tenant provisioning CLI).
12. **Deploy & Verify Production/Private Infrastructure** (Helm charts if K8s needed, provision TLS/Secrets/DB/Redis/sandbox-proxy, backup/restore drill, Prometheus/Alertmanager live validation).
13. **Add Frontend E2E & Coverage Gates** (Playwright E2E tests for core user journeys; install `pytest-cov` in CI).
