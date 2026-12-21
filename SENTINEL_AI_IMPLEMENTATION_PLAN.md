# Sentinel AI — Actionable Implementation Plan (Milestone 1)

**Document ID:** `TASK-16-IMPLEMENTATION-PLAN`  
**Date:** 2026-12-19  
**Baseline Version:** `0.1.0` | **Alembic Head:** `0002_harden_rls_policies`  
**Source Roadmap:** [SENTINEL_AI_COMMERCIAL_ROADMAP.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/SENTINEL_AI_COMMERCIAL_ROADMAP.md)  
**Budget Constraint:** **₹0 monthly infrastructure budget** (no paid APIs, SaaS tools, or cloud services)  
**Phase Status:** Planning only — **no application code modified, no secrets exposed, no deployments executed. Awaiting explicit approval before implementation.**

> [!IMPORTANT]
> **Approval Gate:** Per Task 16 strict rules, zero source, config, test, or migration files have been altered. Implementation of Milestone 1 starts only after explicit user approval.

---

## 1. Highest-Priority P0 Features (Wave 0 Summary)

All five **P0** launch-blocker items from Wave 0 of [SENTINEL_AI_COMMERCIAL_ROADMAP.md](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/SENTINEL_AI_COMMERCIAL_ROADMAP.md#L379-L383), verified directly against current repository source files:

| Task ID | Feature | Complexity | DB Migration? | External Deps (₹0) | Verified Codebase Gap | Selected in M1? |
| :--- | :--- | :---: | :---: | :--- | :--- | :---: |
| **`P0-1`** | Fix `VIEWER` RBAC bug on all 14 read-only `GET` endpoints + 5-role matrix test | `S` | No | None | Zero of 28 `require_org_role(...)` handlers use `OrgRole.VIEWER`; all 14 non-admin `GET` endpoints reject `viewer` with `403`. | **YES (Milestone 1)** |
| **`P0-5`** | Baseline HTTP security headers middleware + `GET /api/v1/health/ready` readiness probe | `S` | No | None | `backend/main.py` sets only `X-Request-ID` (no `nosniff`, `DENY`, `Referrer-Policy`, `Permissions-Policy`, `HSTS`, `CSP`). `backend/api/health.py` has `/health` and `/health/sandbox` only (no `/health/ready` migration/Redis gate). | **YES (Milestone 1)** |
| **`P0-2`** | Add `LLM_BASE_URL` & enable/verify live ₹0 LLM (Ollama / Gemini Free) | `S` | No | Local Ollama or Gemini Free | `Settings` (`backend/core/config.py:56-60`) has no `llm_base_url`; `_build_provider_from_settings()` (`ai/model_router/provider.py:299-309`) does not pass `base_url` to `OpenAICompatibleProvider` and returns `DisabledLLMProvider` when `llm_api_key` is empty. | Deferred to M2 |
| **`P0-3`** | Align `plan_tier`, plan entitlements, atomic monthly usage quotas & UI meter | `L` | Yes (`0003_*`) | PG16 + Redis | `Organization.plan_tier` permits only `free \| pro \| enterprise` (`backend/api/organizations.py:22`); no entitlement tables or monthly quota enforcement. | Deferred to M3 |
| **`P0-4`** | Multi-tenant GitHub App installation tokens, OAuth login (PKCE + Redis `state`), repo picker & live smoke test | `L` | Yes | Free GitHub App + `cloudflared` | `get_github_client()` (`backend/api/webhooks.py:47-49`) uses a single global `github_token`; no GitHub App installation table/minting or OAuth callback flow. | Deferred to M4 |

---

## 2. Selected First Milestone — Milestone 1 (Wave 0A)

**Scope:** **`P0-1` + `P0-5`** — *Access Control Integrity (`VIEWER` RBAC Fix) & Baseline API Security Headers / Readiness Probe*

### Why This Is the Ideal First Milestone
1. **Matches the roadmap's recommended kickoff order:** `P0-1` → `P0-5` → `P0-2` → `P0-3` → `P0-4`.
2. **Small, surgical, and zero-blast-radius:** Both items are complexity **`S`**, require **zero database migrations**, **zero external services**, **zero credentials**, and **zero paid dependencies** (₹0/month).
3. **100% independently testable offline:** Every change is verifiable via `pytest` (SQLite + mocked Redis/Alembic checks) and `ruff` — without needing Docker, Ollama, Gemini API keys, GitHub App setup, or Cloudflare Tunnel.
4. **Fixes a verified production defect immediately:** Eliminates the confirmed `VIEWER` HTTP `403` lockout across all 14 read-only endpoints while keeping all 14 mutating/`ADMIN`-only handlers strictly protected.
5. **Preserves all existing working functionality:** Keeps `0002_harden_rls_policies` untouched, preserves `/health` and `/health/sandbox` response envelopes, and preserves all `MEMBER`/`REVIEWER`/`ADMIN`/`OWNER` permissions.

### Explicitly Out of Scope for Milestone 1
- `P0-2` (LLM `base_url` / Ollama / Gemini live calls) — **not claimed or implemented here**
- `P0-3` (plan tiers, entitlements, monthly quotas, Alembic `0003_*`)
- `P0-4` (GitHub App multi-tenant tokens, OAuth, repo picker)
- `P1-7` (frontend `useActiveOrgRole()` button/form gating) — read endpoints unblock first; UI gating follows in Wave 1
- `P1-2` (N+1 query fix & pagination filters on `GET /reviews`)
- `P2-1` (PostgreSQL append-only trigger & export audit logging on `audit_logs`)
- `P2-3` (tenant TOTP MFA, CIDR IP allowlist, `allow_external_llm` policy)
- Playwright E2E installation (not currently in `frontend/package.json`; scheduled for `P3-6`)

---

## 3. Feature-by-Feature Implementation Specification

### Feature 1: `P0-1` — Fix `VIEWER` RBAC Bug Across All 14 Read-Only Endpoints

#### 3.1.1 Frontend Changes
- **None required in Milestone 1.**
  - `frontend/services/api.ts:5` already defines `export type OrgRole = "owner" | "admin" | "reviewer" | "member" | "viewer"`.
  - Read views (`/`, `/analytics`, `/reviews`, `/reviews/[id]`, `/security`, `/visualizer`, `/rules`, `/repositories`, `/settings`, `/verification`) already consume the 14 `GET` endpoints and will stop receiving `403` for `viewer` users automatically once the backend changes land.
  - [frontend/app/settings/page.tsx](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/app/settings/page.tsx#L37-L49) already catches `403` on `/organizations/current/audit-logs` and shows an informational notice while still rendering the member list.
  - *Known UX limitation deferred to `P1-7`:* Mutating buttons/forms remain visible to `viewer` accounts until `useActiveOrgRole()` is added; clicking them continues to be safely rejected with HTTP `403` by the backend.

#### 3.1.2 Backend and API Changes
Change `require_org_role(OrgRole.MEMBER)` → `require_org_role(OrgRole.VIEWER)` on **exactly these 14 read-only `GET` handlers** across **8 router files**:

| # | Router File (Exact Line) | Method & Full Route | Handler | Current Role | New Role |
| :---: | :--- | :--- | :--- | :---: | :---: |
| 1 | [backend/analytics/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/analytics/router.py#L49) | `GET /api/v1/analytics/overview` | `analytics_overview` | `MEMBER` | **`VIEWER`** |
| 2 | [backend/api/organizations.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/organizations.py#L113) | `GET /api/v1/organizations/current/members` | `list_members` | `MEMBER` | **`VIEWER`** |
| 3 | [backend/findings/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/findings/router.py#L101) | `GET /api/v1/findings` | `list_findings` | `MEMBER` | **`VIEWER`** |
| 4 | [backend/findings/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/findings/router.py#L147) | `GET /api/v1/findings/{finding_id}` | `get_finding` | `MEMBER` | **`VIEWER`** |
| 5 | [backend/fixes/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/fixes/router.py#L97) | `GET /api/v1/fixes` | `list_fixes` | `MEMBER` | **`VIEWER`** |
| 6 | [backend/fixes/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/fixes/router.py#L334) | `GET /api/v1/fixes/{fix_id}/verification-status` | `get_fix_verification_status` | `MEMBER` | **`VIEWER`** |
| 7 | [backend/repositories/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/repositories/router.py#L39) | `GET /api/v1/repositories` | `list_repositories` | `MEMBER` | **`VIEWER`** |
| 8 | [backend/reviews/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py#L285) | `GET /api/v1/reviews` | `list_reviews` | `MEMBER` | **`VIEWER`** |
| 9 | [backend/reviews/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py#L341) | `GET /api/v1/reviews/{review_id}` | `get_review` | `MEMBER` | **`VIEWER`** |
| 10 | [backend/reviews/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py#L360) | `GET /api/v1/reviews/{review_id}/export` | `export_review_report` | `MEMBER` | **`VIEWER`** |
| 11 | [backend/rules/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/rules/router.py#L57) | `GET /api/v1/rules` | `list_rules` | `MEMBER` | **`VIEWER`** |
| 12 | [backend/rules/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/rules/router.py#L235) | `GET /api/v1/learnings` | `list_learnings` | `MEMBER` | **`VIEWER`** |
| 13 | [backend/visualizer/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/visualizer/router.py#L26) | `GET /api/v1/reviews/{review_id}/visualizer` | `get_review_visualizer` | `MEMBER` | **`VIEWER`** |
| 14 | [backend/visualizer/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/visualizer/router.py#L73) | `GET /api/v1/reviews/{review_id}/files` | `get_review_source_file` | `MEMBER` | **`VIEWER`** |

**Explicitly UNCHANGED (all remaining 14 `require_org_role(...)` handlers):**

| Router File (Exact Line) | Method & Full Route | Minimum Role (Unchanged) | Rationale |
| :--- | :--- | :---: | :--- |
| `backend/reviews/router.py:203` | `POST /api/v1/reviews` | `MEMBER` | Creates review, stores snapshot, runs compute |
| `backend/assistant/router.py:92` | `POST /api/v1/assistant/chat` | `MEMBER` | Consumes rate limit & LLM tokens |
| `backend/rules/router.py:152` | `POST /api/v1/findings/{finding_id}/feedback` | `MEMBER` | Mutates finding status & creates learnings |
| `backend/fixes/router.py:135` | `POST /api/v1/findings/{finding_id}/fixes` | `REVIEWER` | Generates/persists fix patch |
| `backend/fixes/router.py:186` | `POST /api/v1/fixes/{fix_id}/approve` | `REVIEWER` | Approval gate |
| `backend/fixes/router.py:234` | `POST /api/v1/fixes/{fix_id}/reject` | `REVIEWER` | Approval gate |
| `backend/fixes/router.py:282` | `POST /api/v1/fixes/{fix_id}/verify` | `REVIEWER` | Triggers sandbox execution |
| `backend/api/webhooks.py:318` | `POST /api/v1/reviews/{review_id}/publish-github` | `REVIEWER` | External GitHub mutation |
| `backend/repositories/router.py:109` | `POST /api/v1/repositories/connect` | `ADMIN` | Org repo config mutation |
| `backend/rules/router.py:86` | `POST /api/v1/rules` | `ADMIN` | Org policy mutation |
| `backend/rules/router.py:131` | `PATCH /api/v1/rules/{rule_id}` | `ADMIN` | Org policy mutation |
| `backend/rules/router.py:262` | `PATCH /api/v1/learnings/{learning_id}` | `ADMIN` | Org learning mutation |
| `backend/api/organizations.py:141` | `POST /api/v1/organizations/current/members` | `ADMIN` | Membership mutation |
| `backend/api/organizations.py:196` | `GET /api/v1/organizations/current/audit-logs` | `ADMIN` | Sensitive security audit log |

*(Also unchanged: `GET/POST /api/v1/organizations` using `get_current_user`, `auth/*`, `health/*`, and signature-verified `POST /api/v1/webhooks/github`.)*

- **No request/response schema changes.** `OrgRole` and `ROLE_RANK` (`backend/authentication/dependencies.py:18-24`) remain identical (`VIEWER=1 < MEMBER=2 < REVIEWER=3 < ADMIN=4 < OWNER=5`).

#### 3.1.3 Database Changes
- **None required.** No Alembic migration; stays at head `0002_harden_rls_policies`.

#### 3.1.4 AI/LLM Changes
- **None required.** `POST /api/v1/assistant/chat` remains `MEMBER+` and unchanged.

#### 3.1.5 Security Considerations
- **Backend remains sole authorization authority:** `require_org_role()` enforces `ROLE_RANK[ctx.role] >= ROLE_RANK[min_role]`; lowering only read-only `GET` handlers strictly obeys least privilege while fixing broken read-only seats.
- **No privilege escalation:** All 13 mutating endpoints and `GET /organizations/current/audit-logs` remain at `MEMBER+` / `REVIEWER+` / `ADMIN+`.
- **Cross-organization isolation preserved:** `resolve_org_context()` still verifies active membership in the requested `X-Organization-ID` / `org_id` and binds PostgreSQL RLS (`set_rls_org_context`) on every request.
- **Source file & export redaction:** `GET /reviews/{id}/files` calls `read_redacted_source_file()` and `GET /reviews/{id}/export` calls `_load_review_payload()` — both stay strictly tenant-scoped and secret-redacted for `viewer`.
- **Information disclosure check (`GET /organizations/current/members`):** Returns org member names, emails, roles, and timestamps to fellow org members (intentional for team visibility, matching existing `MEMBER` behavior). Audit logs remain `ADMIN+` only.

#### 3.1.6 Tests Required
- **Unit tests** (`tests/unit/test_security_and_config.py` or new `tests/unit/test_rbac_rank.py`):
  - Verify `ROLE_RANK` strict monotonic ordering: `VIEWER < MEMBER < REVIEWER < ADMIN < OWNER`.
  - Verify `require_org_role(OrgRole.VIEWER)` allows all 5 roles and rejects unauthenticated/invalid-org calls.
  - Static router guard test (optional, high value): introspect FastAPI `app.routes` to assert no non-admin `GET` handler accidentally regresses above `VIEWER` (explicit allowlist for `/organizations/current/audit-logs`).
- **Integration tests** (new file: `tests/integration/test_rbac_matrix.py`):
  - Seed Org A with one user for **each of the 5 roles** (`viewer`, `member`, `reviewer`, `admin`, `owner`), plus a connected repo, completed review (with source snapshot on disk), finding, suggested fix, rule, and learning. Also seed Org B with an outsider user.
  - Assert the full **5-role × 28-endpoint matrix** (140+ role/endpoint assertions + cross-org outsider `403` spot checks):
    - `viewer`: **`200`** on all 14 read `GET` endpoints (including `/reviews/{id}/export?format=markdown`, `/visualizer`, `/files`), **`403`** on all 13 mutating endpoints and **`403`** on `GET /organizations/current/audit-logs`.
    - `member`: `200`/`201`/`202` on all 14 reads + `POST /reviews`, `POST /assistant/chat`, `POST /findings/{id}/feedback`; **`403`** on all `REVIEWER+` and `ADMIN+` endpoints.
    - `reviewer`: inherits `member` + allowed on fix generate/approve/reject/verify & publish-github (mocked GitHub/sandbox); **`403`** on all `ADMIN+` endpoints including `/audit-logs`.
    - `admin` & `owner`: allowed on all 28 endpoints including `GET /organizations/current/audit-logs` (`200`).
    - Cross-org Org B user passing `X-Organization-ID: <org_a_id>`: **`403`** on read and write endpoints.
  - Note: Keep `tests/integration/test_foundation_api.py` passing untouched (its existing Bob-as-`viewer` `403` check on `POST /repositories/connect` remains valid).
- **End-to-end (manual/smoke checklist for M1; automated Playwright deferred to `P3-6`):**
  - Since Playwright is not installed in `frontend/package.json`, run a documented manual verification against local stack (or via `TestClient` API smoke) confirming a `viewer` user can sign in and load Dashboard, Reviews, Review Detail, Security, Visualizer, Rules, Repositories, and Settings member list without `403` banners, while `/settings` displays the Audit Logs `Admin or Owner` notice.

---

### Feature 2: `P0-5` — Baseline HTTP Security Headers Middleware & `GET /api/v1/health/ready`

#### 3.2.1 Frontend Changes
- **None required in Milestone 1.**
  - [frontend/next.config.ts](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/frontend/next.config.ts#L7-L19) already sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, and `Permissions-Policy: camera=(), microphone=(), geolocation=()`, and disables `X-Powered-By`.
  - `frontend/services/api.ts:505-506` calls `/health`, whose payload format is unchanged.

#### 3.2.2 Backend and API Changes

**A. Security Headers Middleware in [backend/main.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/main.py#L62-L84)**
- Add security headers on every HTTP response emitted by FastAPI (either inside a dedicated `security_headers_middleware` or as a helper called before returning from `request_context_middleware`, so headers apply to `2xx`, `3xx`, `4xx`, `5xx`, and `OPTIONS` preflight responses):
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: strict-origin-when-cross-origin`
  - `Permissions-Policy: camera=(), microphone=(), geolocation=()`
  - `Strict-Transport-Security: max-age=31536000; includeSubDomains` — **only** when `settings.environment in {"staging", "production"}` (never emitted on local HTTP `development`/`test` to avoid pinning localhost to HTTPS in browsers).
  - `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` — applied to all API paths **excluding** OpenAPI docs UI routes (`/docs`, `/docs/oauth2-redirect`, `/redoc`, `/openapi.json`) so interactive Swagger UI/ReDoc continue rendering cleanly during development.
- Use `response.headers.setdefault(...)` so route-specific headers (if ever set intentionally later) are not silently clobbered.
- Verify middleware ordering with `CORSMiddleware` so CORS `Access-Control-*` headers are preserved on both simple requests and `OPTIONS` preflight requests.

**B. Readiness Probe Endpoint `GET /api/v1/health/ready` (and `GET /health/ready`) in [backend/api/health.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/health.py)**
- **Keep existing `GET /health` and `GET /health/sandbox` 100% unchanged** for backward compatibility with `Dockerfile.api.prod`, `docker-compose.staging.yml`, `infrastructure/monitoring/prometheus.yml`, and `test_foundation_api.py`.
- Add cached helper `_get_expected_alembic_head() -> str` (using `@lru_cache` + `alembic.config.Config("alembic.ini")` + `ScriptDirectory.from_config(...)`, locating `alembic.ini` relative to repository root `Path(__file__).resolve().parents[2] / "alembic.ini"` so it works regardless of CWD). Return error status if `len(heads) != 1`.
- Add helper `_check_migrations(db: Session) -> dict[str, str | bool]`:
  - Queries `SELECT version_num FROM alembic_version`.
  - Handles SQLAlchemy errors (e.g., missing `alembic_version` table, DB down) cleanly without leaking stack traces or connection strings.
  - Compares current revision set (`len == 1` and value `== expected_head`).
  - Returns status `"at_head"` or `"out_of_date"` / `"unavailable"` (plus boolean `ready` and non-secret `current` / `expected` revision identifiers — note: verify whether exposing revision IDs is acceptable; it reveals schema version only, no secrets, OR only include revision IDs when `environment != "production"`).
- Add `@router.get("/health/ready")` (automatically mounted at both `/health/ready` and `/api/v1/health/ready` via `backend/main.py:88,101`):
  - Runs 3 **required** readiness checks:
    1. `database`: `SELECT 1` → `"connected"` | `"unavailable"`
    2. `migrations`: `_check_migrations(db)` → `"at_head"` | `"out_of_date"` | `"unavailable"`
    3. `redis`: existing `_check_redis(settings.redis_url)` → `"connected"` | `"unavailable"`
  - Runs 1 **informational (non-blocking)** check:
    - `sandbox`: existing `check_sandbox_health()` (included in payload, does **not** flip `/ready` to `503` on non-Docker hosts).
  - **Response contract:**
    - When all 3 required checks pass: HTTP **`200`** using `success_response({"status": "ready", "service": settings.app_name, "environment": settings.environment, "database": "connected", "migrations": "at_head", "redis": "connected", "sandbox": sandbox_status})`.
    - When any required check fails: HTTP **`503`** using `error_response("service_unavailable", "Service is not ready.", 503, details={"status": "not_ready", "database": db_status, "migrations": migration_status, "redis": redis_status, "sandbox": sandbox_status})`.
  - *Note on error sanitization:* Never return raw database URIs, Redis URLs, exception tracebacks, or credentials in the `503` payload.

#### 3.2.3 Database Changes
- **None required.** Reads existing `alembic_version` table (read-only). Works identically on SQLite (tests/local) and PostgreSQL 16 (staging/prod).

#### 3.2.4 AI/LLM Changes
- **None required.** (LLM provider health reporting is scoped to `P0-2` once `LLM_BASE_URL` is added.)

#### 3.2.5 Security Considerations
- **No HSTS on localhost HTTP:** Gating `Strict-Transport-Security` to `staging`/`production` prevents developers from locking local browsers out of `http://127.0.0.1`.
- **Clickjacking & MIME-sniffing mitigation:** `X-Frame-Options: DENY`, `frame-ancestors 'none'`, and `X-Content-Type-Options: nosniff` harden API responses against framing/sniffing attacks.
- **Swagger UI safety:** Excluding `/docs`, `/redoc`, `/openapi.json`, and `/docs/oauth2-redirect` from `default-src 'none'` preserves developer tooling without relaxing CSP on JSON endpoints.
- **Zero secret/topology leakage in `/health/ready`:** Public unauthenticated probe exposes only coarse status strings (`connected`/`unavailable`/`at_head`/`out_of_date`). In `production`, omit detailed Alembic revision names if desired and keep only coarse status string `"at_head"` / `"out_of_date"`.
- **DoS hygiene:** `_get_expected_alembic_head()` is `@lru_cache`-memoized (no filesystem walk per request); `_check_redis()` already enforces `0.3s` connect/read timeouts; `SELECT 1` and `alembic_version` lookup are trivial O(1) queries.
- **Error-response coverage:** Setting headers in middleware ensures `401`, `403`, `404`, `422`, `429`, `500`, and `503` responses all carry security headers.

#### 3.2.6 Tests Required
- **Unit tests** (extend `tests/unit/test_security_and_config.py` or new `tests/unit/test_health_and_headers.py`):
  - `_get_expected_alembic_head()` returns `"0002_harden_rls_policies"` (matches `ScriptDirectory` single head).
  - `_check_migrations()` returns `"at_head"` on migrated SQLite DB, `"out_of_date"` when `alembic_version` contains a stale string (e.g. `"0001_initial_schema"`), and `"unavailable"` on missing table or mocked `SQLAlchemyError`.
  - `_check_migrations()` never leaks exception messages containing fake credentials (`postgresql://user:secret@host/db`).
- **Integration tests** (new `tests/integration/test_security_headers_and_readiness.py`):
  - Security headers present on `200` (`GET /api/v1/health`), `404` (missing review), `401` (unauthenticated protected route), and `OPTIONS` CORS preflight (with `Access-Control-Allow-Origin` intact).
  - `Strict-Transport-Security` **absent** in `environment="test"` / `"development"` and **present** when `environment="production"` or `"staging"` (using `monkeypatch` + `get_settings.cache_clear()`).
  - `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` present on `/api/v1/health` and `/api/v1/reviews` errors, and **not** breaking `/docs` (`200`) or `/openapi.json` (`200`).
  - `GET /api/v1/health/ready` and `GET /health/ready`:
    - Returns **`200`** with `data.status == "ready"` when DB is migrated at head and `_check_redis` is monkeypatched to `"connected"`.
    - Returns **`503`** with `error.code == "service_unavailable"` and `details.redis == "unavailable"` when Redis is down.
    - Returns **`503`** with `details.migrations == "out_of_date"` when `alembic_version` lags behind head.
    - Returns **`503`** with `details.database == "unavailable"` when DB `SELECT 1` raises `SQLAlchemyError`.
    - Returns **`200`** even when `check_sandbox_health()` reports `{"available": False, "container_isolated": False}` (sandbox is informational, not a readiness blocker).
- **Regression check:**
  - `GET /api/v1/health` still returns `200` with exact legacy payload keys (`status`, `service`, `environment`, `database`, `redis`, `sandbox`).
  - All existing `pytest tests/unit tests/integration` pass without regression.
- **End-to-end (manual/smoke check for M1):**
  - Hit `/api/v1/health`, `/api/v1/health/ready`, and `/docs` against a running Uvicorn dev server (with and without local Redis) verifying status codes and response headers via browser DevTools or `curl -i`.

---

## 4. Affected Files Summary (Milestone 1)

### Existing Files to Modify (10 files — small, surgical edits)
| File | Feature | Planned Change |
| :--- | :---: | :--- |
| [backend/analytics/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/analytics/router.py#L49) | `P0-1` | Change `OrgRole.MEMBER` → `OrgRole.VIEWER` (line 49) |
| [backend/api/organizations.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/organizations.py#L113) | `P0-1` | Change `OrgRole.MEMBER` → `OrgRole.VIEWER` (line 113 only; keep lines 141 & 196 `ADMIN`) |
| [backend/findings/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/findings/router.py#L101) | `P0-1` | Change `OrgRole.MEMBER` → `OrgRole.VIEWER` (lines 101, 147) |
| [backend/fixes/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/fixes/router.py#L97) | `P0-1` | Change `OrgRole.MEMBER` → `OrgRole.VIEWER` (lines 97, 334 only; keep lines 135, 186, 234, 282 `REVIEWER`) |
| [backend/repositories/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/repositories/router.py#L39) | `P0-1` | Change `OrgRole.MEMBER` → `OrgRole.VIEWER` (line 39 only; keep line 109 `ADMIN`) |
| [backend/reviews/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/reviews/router.py#L285) | `P0-1` | Change `OrgRole.MEMBER` → `OrgRole.VIEWER` (lines 285, 341, 360 only; keep line 203 `MEMBER`) |
| [backend/rules/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/rules/router.py#L57) | `P0-1` | Change `OrgRole.MEMBER` → `OrgRole.VIEWER` (lines 57, 235 only; keep lines 86, 131, 262 `ADMIN` and line 152 `MEMBER`) |
| [backend/visualizer/router.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/visualizer/router.py#L26) | `P0-1` | Change `OrgRole.MEMBER` → `OrgRole.VIEWER` (lines 26, 73) |
| [backend/main.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/main.py#L62-L84) | `P0-5` | Add HTTP security headers middleware (conditional HSTS, docs-safe CSP) |
| [backend/api/health.py](file:///c:/Users/Asus/OneDrive/Documents/P-Alpha/Sentimental%20AI/backend/api/health.py) | `P0-5` | Add cached Alembic head check, `_check_migrations()`, and `GET /health/ready` |

### New Test Files to Create (2–3 files)
| File | Feature | Purpose |
| :--- | :---: | :--- |
| `tests/integration/test_rbac_matrix.py` | `P0-1` | Full 5-role × 28-endpoint RBAC matrix + cross-org isolation tests |
| `tests/integration/test_security_headers_and_readiness.py` | `P0-5` | Security headers (200/401/404/OPTIONS, env-gated HSTS, docs CSP) + `/health/ready` 200/503 tests |
| `tests/unit/test_health_and_headers.py` *(or added to `test_security_and_config.py`)* | `P0-5` | Unit tests for `_get_expected_alembic_head()` and `_check_migrations()` error/sanitization cases |

### Files Explicitly NOT Modified
- All database models and migrations (`backend/db/models.py`, `backend/db/migrations/versions/*`)
- All frontend files (`frontend/**`)
- All AI/engine/integration code (`ai/**`, `engines/**`, `integrations/**`)
- All secrets and environment files (`.env`, `.env.local`, `.env.example`)
- All Docker/Nginx/Prometheus configs (`docker-compose*.yml`, `infrastructure/**`)

---

## 5. Dependencies, Potential Breaking Changes & Risks

### Dependencies
- **Code/package dependencies:** **Zero new Python or npm packages.** Uses existing FastAPI, SQLAlchemy, Alembic (`ScriptDirectory`, already in repo), and `pytest`.
- **Internal prerequisites:** None. Milestone 1 is the root prerequisite for `P1-7` (frontend role gating), `P1-2` (review history UX), and `P2-7` (private deployment readiness drills).
- **External services:** **None.** ₹0/month budget preserved.

### Potential Breaking Changes
| Area | Breaking Change? | Detail / Mitigation |
| :--- | :---: | :--- |
| Existing `GET /health` & `GET /health/sandbox` | **No** | Untouched response bodies and HTTP `200` behavior; Docker/Prometheus probes continue working. |
| Existing `MEMBER`/`REVIEWER`/`ADMIN`/`OWNER` permissions | **No** | Strictly additive relaxation for `VIEWER` on 14 read-only `GET` endpoints only. |
| Existing tests (`test_foundation_api.py`, etc.) | **No** | `viewer` is still blocked (`403`) on `POST /repositories/connect` and all other mutating/`ADMIN` endpoints. |
| Swagger UI / ReDoc (`/docs`, `/redoc`) | **Prevented** | Strict `CSP: default-src 'none'` excludes docs routes so Swagger/ReDoc remain usable. |
| Local HTTP dev browsers | **Prevented** | `HSTS` is emitted only when `environment in {"staging", "production"}`. |
| Future `nginx`/reverse-proxy duplicate headers | **Low** | If Nginx later sets the same headers, configure `proxy_hide_header` or single source of truth in `P2-7`. |
| Any external script expecting `viewer` to get `403` on read `GET`s | **Intentional fix** | That `403` was the confirmed bug blocking read-only commercial seats. |

### Risks & Mitigations
| Risk | Likelihood | Impact | Mitigation |
| :--- | :---: | :---: | :--- |
| Accidentally lowering a mutating endpoint or `/audit-logs` to `VIEWER` | Low | High | Exact line-by-line table above + full 5-role × 28-endpoint `test_rbac_matrix.py` assertion. |
| `alembic.ini` path resolution fails when server runs from a different CWD | Medium | Medium | Resolve `Path(__file__).resolve().parents[2] / "alembic.ini"` explicitly inside `_get_expected_alembic_head()`. |
| `alembic_version` check fails in `production` due to missing `SELECT` grant for `sentinel_app` | Low | High | Verify `sentinel_app` has `SELECT` on `alembic_version` during `P2-7` PG16 prod drill; document check in plan notes. |
| `production` `validate_production_security()` triggered unexpectedly in tests | Low | Low | Follow existing `monkeypatch` + `get_settings.cache_clear()` pattern (in `try`/`finally`) with valid synthetic test secret matching `test_security_and_config.py`. |
| `CORSMiddleware` ordering strips headers on errors or breaks preflight `OPTIONS` | Low | Medium | Dedicated integration test verifying `OPTIONS` preflight includes both `Access-Control-*` and security headers. |

---

## 6. Measurable Acceptance Criteria

Milestone 1 is **complete and ready for sign-off** only when **every** criterion below passes:

1. **RBAC `VIEWER` Read Access (`P0-1`):**
   - `viewer` receives HTTP **`200`** on **14 / 14** listed read-only `GET` endpoints (including `/reviews/{id}/export?format=markdown`, `/visualizer`, and `/files`).
2. **RBAC Least-Privilege Integrity (`P0-1`):**
   - `viewer` receives HTTP **`403`** on **13 / 13** mutating endpoints and **`403`** on `GET /api/v1/organizations/current/audit-logs`.
   - `member` receives HTTP **`403`** on all `REVIEWER+` (5 endpoints) and `ADMIN+` (6 endpoints) handlers.
   - `reviewer` receives HTTP **`403`** on all `ADMIN+` (6 endpoints) handlers.
   - Cross-org user receives HTTP **`403`** when targeting another organization's `X-Organization-ID`.
3. **Baseline Security Headers (`P0-5`):**
   - `GET /api/v1/health`, `401` auth failure, `404` missing resource, and `OPTIONS` preflight responses all contain:
     - `X-Content-Type-Options: nosniff`
     - `X-Frame-Options: DENY`
     - `Referrer-Policy: strict-origin-when-cross-origin`
     - `Permissions-Policy: camera=(), microphone=(), geolocation=()`
     - `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` (on API routes; excluded on `/docs`, `/redoc`, `/openapi.json`)
   - `Strict-Transport-Security` is **absent** in `development`/`test` and **present** in `staging`/`production`.
   - `/docs` and `/openapi.json` return HTTP **`200`**.
4. **Readiness Probe (`P0-5`):**
   - `GET /api/v1/health/ready` and `GET /health/ready` return HTTP **`200`** (`status: "ready"`) when DB `SELECT 1`, Alembic `at_head`, and Redis `ping` succeed — even if Docker sandbox is unavailable.
   - `GET /api/v1/health/ready` returns HTTP **`503`** (`error.code: "service_unavailable"`) when **any** of DB, Alembic head check, or Redis fails — with zero leaked secrets or stack traces.
   - Legacy `GET /api/v1/health` response payload and HTTP `200` status are unchanged.
5. **Test & Lint Gates:**
   - `pytest tests/unit tests/integration` exits `0` (all existing + new M1 tests passing).
   - `ruff check backend tests` exits `0` (no new lint errors).
   - Zero database migrations added (`alembic heads` remains `0002_harden_rls_policies`).
   - Zero paid APIs/packages added (**₹0/month** budget preserved).

---

## 7. Next Milestones Preview (Post-M1 — Not Included in M1)

| Milestone | Roadmap Tasks | Summary | Gate |
| :--- | :--- | :--- | :--- |
| **M2** | `P0-2` | Add `llm_base_url` to `Settings` & `ModelRouter`; live verify ₹0 Ollama or Gemini Free | Confirm preferred ₹0 LLM option |
| **M3** | `P0-3` | Alembic `0003_*`: `plan_tier` alignment, `plan_definitions`, `organization_usage_periods` (RLS), atomic quota guards & UI meter | Approve plan tier limits |
| **M4** | `P0-4` | Multi-tenant GitHub App installation flow, OAuth login (PKCE), repo picker, `cloudflared` smoke test | Create free GitHub App |

---

## 8. Constraints Compliance Checklist

- [x] Complete `SENTINEL_AI_COMMERCIAL_ROADMAP.md` read and cross-checked against actual repository source files.
- [x] Highest-priority P0 features identified (`P0-1`, `P0-5`, `P0-2`, `P0-3`, `P0-4`).
- [x] Only the first small, independently testable milestone (`P0-1` + `P0-5`) selected for detailed execution planning.
- [x] Frontend, Backend/API, Database, AI/LLM, Security, and Unit/Integration/E2E tests specified for both features.
- [x] Dependencies, breaking changes, risks, and measurable acceptance criteria defined.
- [x] Zero application code, tests, configs, migrations, or `.env` files modified.
- [x] Zero unfinished features claimed as implemented.
- [x] Zero paid services or APIs introduced (**₹0 monthly budget** maintained).
- [x] Zero secrets read, exposed, or modified.
- [x] Awaiting explicit user approval before starting implementation.
