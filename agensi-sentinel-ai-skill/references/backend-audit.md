# Phase 1 Backend Audit Summary

Date: 2026-12-24  
Target Backend: `https://sentinel-ai-api-fkwf.onrender.com`  
Source Inspected: `backend/`, `engines/`, `ai/`, `render.yaml`, `.env.example`, `pyproject.toml`

## 1. Live Verification Results

| Check | Result |
|---|---|
| Local vs. Live `/openapi.json` drift | **0 differences** (39 paths, 43 operations match 100%) |
| `GET /api/v1/health` | `200 OK` (`status: "ok"`, `environment: "production"`, `database: "connected"`, `redis: "unavailable"`) |
| `GET /api/v1/health/ready` | `503 Service Unavailable` (expected on Render free tier: Redis is omitted in `render.yaml`) |
| `GET /api/v1/health/sandbox` | `200 OK` (`available: false`, `isolation_mode: "fail-closed"`, reason: `docker CLI not found in worker PATH`) |
| `GET /docs`, `/redoc`, `/openapi.json` | `200 OK` (publicly accessible) |
| Unauthenticated `GET /api/v1/reviews` | `401 Unauthorized` (`error.code = "authentication_failed"`) |
| Unauthenticated `GET /api/v1/findings` | `401 Unauthorized` (`error.code = "authentication_failed"`) |
| Unauthenticated `GET /api/v1/auth/me` | `401 Unauthorized` (`error.code = "authentication_failed"`) |

## 2. Core Code Review Endpoint Findings

- **Endpoint:** `POST /api/v1/reviews` (`multipart/form-data`)
- **Required role:** `member` or higher (`Authorization: Bearer <JWT>`)
- **Input restriction:** Must include at least one `.py` file (raw `.py` or inside `.zip`). No raw JSON inline-code endpoint exists.
- **Size limits:** `10 MB` on Render free tier (`render.yaml` overrides default `50 MB`); max `2,000` files in ZIP; max `4x` extracted size.
- **Execution model:** Asynchronous (`202 Accepted` with `status: "queued"` and `execution_mode: "background"` on Render free tier). Clients must poll `GET /api/v1/reviews/{review_id}` until `completed` or `failed`.
- **Pipeline engines active in source:**
  - `engines/code_parser/python_ast.py` (`PY-SYNTAX`, `PY-BARE-EXCEPT`, `PY-DUPLICATE-DICT-KEY`, `PY-MUTABLE-DEFAULT`)
  - `engines/code_parser/treesitter_parser.py` & `dependency_graph.py`
  - `engines/bug_detection/ruff_runner.py` (installed in `backend/requirements.txt`)
  - `engines/security_analysis/bandit_runner.py` (installed in `backend/requirements.txt`, CWE/OWASP mapping)
  - `engines/security_analysis/semgrep_runner.py` (optional; skips cleanly if `semgrep` binary not present — not in `backend/requirements.txt`)
  - `engines/security_analysis/secret_scanner.py` (regex + Shannon entropy, CWE-798, auto-redacted evidence)
  - `engines/code_quality/complexity.py` (`QUAL-HIGH-COMPLEXITY`, threshold `10`)
  - `engines/performance/static_perf.py` (`PERF-NESTED-LOOP`, `PERF-BLOCKING-ASYNC`, `PERF-N-PLUS-ONE`)
  - `ai/agents/` (9 modules: `coordinator`, `bug_analyst`, `security_analyst`, `performance_analyst`, `code_quality_analyst`, `architecture_analyst`, `verification_agent`, `test_analyst`, `report_agent`)

## 3. Authentication & External Agent Readiness

| Question | Finding |
|---|---|
| Auth scheme | HS256 JWT Bearer (`HTTPBearer`). Access token 30m TTL; single-use rotating refresh token 7d TTL. |
| Static API keys / PATs | **Not implemented.** External agents must authenticate with a user account JWT. |
| GitHub OAuth | Code path exists in `/auth/login`, but returns `503` unless `GITHUB_CLIENT_ID`/`GITHUB_CLIENT_SECRET` are set. |
| Rate limiting | Auth: `10 req / 60s` per IP per scope; Review submit (`POST /api/v1/reviews`): `10 req / 60s` per org+user+IP (local hardening — pending Render deploy); Assistant chat: `20 req / 60s` per user+IP. In-memory fallback on Render free tier. |
| Token revocation | In-memory fallback on Render free tier (cleared on worker restart). |
| Multi-tenant isolation | Organization-scoped RBAC (`viewer` → `owner`) + PostgreSQL RLS context per request. |

## 4. Gaps & Optional Non-Breaking Backend Recommendations

Optional non-breaking local hardening (graceful logout for invalid/expired/mismatched refresh tokens, `user.token_refreshed` audit logging, and `POST /api/v1/reviews` rate limiting) was applied locally and is pending Render deployment; the OpenAPI contract remains unchanged. Before scaling Agensi.io adoption publicly, consider these optional backend improvements:

1. **API Keys / Personal Access Tokens (PATs) for agents (High value):** Add hashed, revocable, org-scoped `sentinel_...` API keys accepted via `X-API-Key` or `Authorization: Bearer` with explicit scopes (`reviews:write`, `reviews:read`). Avoids requiring agents to store user passwords or rotate 30-minute JWTs.
2. **Typed OpenAPI response models (High value):** All 43 operations currently expose `{}` for `2xx` response schemas in `/openapi.json`. Adding `response_model=ApiResponse[...]` enables automatic validation and client SDK generation.
3. **Inline code review endpoint (Medium value):** Adding an optional `POST /api/v1/reviews/snippet` JSON endpoint (`{filename, code, project_name?}`) would let MCP/agent callers review small snippets without constructing `multipart/form-data` payloads.
4. **Rate limiting on `POST /api/v1/reviews` (Security hardening):** Implemented locally (`10 req / 60s` per org+user+IP via `RATE_LIMIT_REVIEWS_REQUESTS` / `RATE_LIMIT_REVIEWS_WINDOW_SECONDS`); pending Render deployment.
5. **Persistent storage & Redis (Production reliability):** Render free tier uses ephemeral `/tmp/sentinel-storage`, sleeps after 15m idle, omits Redis (so `/health/ready` returns `503` and JWT revocation/rate limits are in-memory), and expires Postgres after 30 days.
6. **Public `LICENSE` file:** Resolved — `Apache-2.0` `LICENSE` added at the repository root and bundled in the skill package.
7. **Semgrep installation check:** `semgrep` is not in `backend/requirements.txt`, so it only runs when installed in the runtime image (e.g., Docker worker).
