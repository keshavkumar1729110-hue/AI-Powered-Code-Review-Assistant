---
name: agensi-sentinel-ai-skill
description: Submit Python source files or ZIP archives to the Sentinel AI FastAPI backend for asynchronous, evidence-based code review (AST/Ruff bug detection, Bandit/Semgrep/secret-scanner security vulnerabilities, cyclomatic complexity, static performance checks, architecture dependency impact, test gaps, and structured JSON/Markdown findings). Use when the user asks to review Python code, detect bugs or security vulnerabilities, check code quality, explain findings, or export a review report using Sentinel AI.
compatibility: Requires HTTPS network access to a Sentinel AI backend (default https://sentinel-ai-api-fkwf.onrender.com) and Python 3.10+ (stdlib only) to run scripts/sentinel_client.py, or curl/PowerShell HTTP tooling. Target source code must contain at least one Python (.py) file.
license: Apache-2.0
metadata:
  author: keshavkumar1729110-hue
  version: "1.0.0"
  project: Sentinel AI
  repository: https://github.com/keshavkumar1729110-hue/AI-Powered-Code-Review-Assistant
  frontend_url: https://sentinel-ai-web-2z8x.onrender.com
  default_api_url: https://sentinel-ai-api-fkwf.onrender.com
---

# Sentinel AI Code Review Skill

Run evidence-based static, security, quality, performance, and multi-agent code reviews on **Python (`.py`)** files or ZIP archives through the existing Sentinel AI FastAPI backend.

## Scope and Verified Capabilities

Only rely on capabilities verified in the Sentinel AI backend:

- **Supported source language:** Python (`.py`). Uploaded `.zip` archives may also contain `.txt`, `.toml`, `.cfg`, `.ini`, `.yaml`, `.yml`, `.json`, and `.md` files, but **at least one `.py` file is required**.
- **Bug detection & structural checks:** Python AST (`PY-SYNTAX`, `PY-BARE-EXCEPT`, `PY-DUPLICATE-DICT-KEY`, `PY-MUTABLE-DEFAULT`), Tree-sitter CST, and Ruff (`--select E,W,F,B,BLE,S,SIM,UP`).
- **Security vulnerability detection:** Bandit SAST (mapped to CWE and OWASP Top 10 2021), deterministic secret scanner (regex + Shannon entropy, CWE-798, automatic evidence redaction), Ruff `S*` rules, and optional Semgrep (runs only if the `semgrep` CLI is installed on the backend).
- **Code quality & complexity:** AST cyclomatic complexity (`QUAL-HIGH-COMPLEXITY`, threshold `10`) plus quality scoring and optional organization quality gates.
- **Static performance estimates:** Nested loops (`PERF-NESTED-LOOP`), blocking calls inside `async` functions (`PERF-BLOCKING-ASYNC`), and potential N+1 query patterns inside loops (`PERF-N-PLUS-ONE`).
- **Multi-agent investigation & evidence gating:** Coordinates `bug_analyst`, `security_analyst`, `performance_analyst`, `code_quality_analyst`, `architecture_analyst`, `verification_agent`, `test_analyst`, and `report_agent`.
  - When no `LLM_API_KEY` is configured on the server (or when an LLM call fails), the pipeline falls back gracefully to deterministic analysis (`token_usage.mode = "deterministic_fallback"`).
  - `verification_agent` rejects candidate findings whose file does not exist, whose line number is out of bounds, or whose AI-only claim lacks a concrete code snippet and grounded evidence summary.
- **Structured outputs & explanations:** JSON review payloads (`GET /api/v1/reviews/{review_id}`), Markdown/JSON exports (`GET /api/v1/reviews/{review_id}/export?format=markdown|json`), finding forensic details (`GET /api/v1/findings/{finding_id}`), grounded Q&A (`POST /api/v1/assistant/chat`), dependency visualization (`GET /api/v1/reviews/{review_id}/visualizer`), and suggested fix diffs (generated automatically when supported).
- **Known hosted limitations (Render free tier):**
  - **No static API key auth:** Only HS256 Bearer JWT authentication (`access_token` 30m TTL, rotating single-use `refresh_token` 7d TTL).
  - **No raw JSON code-submission endpoint:** Inline code must be uploaded as a `.py` file or `.zip` archive via `multipart/form-data`.
  - **Upload size limit:** 10 MB max on the hosted Render free tier (`MAX_UPLOAD_MB=10`; default in source config is 50 MB). Max 2,000 files per ZIP; max 4x extracted size.
  - **Cold starts & ephemeral storage:** The Render free tier sleeps after 15 minutes of inactivity (first request may take 30–60s) and stores uploaded snapshots in `/tmp/sentinel-storage` (ephemeral across restarts/redeploys).
  - **Redis/Celery omitted on free tier:** `GET /api/v1/health/ready` returns `503` (use `GET /api/v1/health` for liveness). Reviews execute via FastAPI `BackgroundTasks` (`execution_mode: "background"`).
  - **Sandbox execution disabled on Render:** `GET /api/v1/health/sandbox` reports `available: false` (`isolation_mode: "fail-closed"`). Never promise live container test execution on the hosted Render endpoint.

## Security Rules (Mandatory)

1. **Never hardcode credentials, passwords, or JWT tokens** in prompts, code, commits, or output summaries.
2. **Never echo, log, or print environment variable values** such as `SENTINEL_ACCESS_TOKEN`, `SENTINEL_REFRESH_TOKEN`, or `SENTINEL_PASSWORD`.
3. Read runtime configuration solely from environment variables:
   - `SENTINEL_BASE_URL` (optional; defaults to `https://sentinel-ai-api-fkwf.onrender.com`)
   - `SENTINEL_ACCESS_TOKEN` (preferred short-lived Bearer JWT)
   - `SENTINEL_REFRESH_TOKEN` (optional, single-use rotation on refresh)
   - `SENTINEL_EMAIL` and `SENTINEL_PASSWORD` (optional, only if the user explicitly configures credentials for login)
   - `SENTINEL_ORGANIZATION_ID` (optional; sent as `X-Organization-ID` header)
4. **Confirm user intent before registering new accounts or uploading private source code** to the hosted Render backend. Warn the user if source files appear to contain secrets (the backend redacts detected secrets in evidence, but transmitting live secrets externally should still be avoided).
5. **Never claim a review succeeded** when receiving `202 Accepted`. You MUST poll `GET /api/v1/reviews/{review_id}` until `status == "completed"` and confirm `error == null` in the JSON envelope.
6. **Never fabricate findings, line numbers, CWE/OWASP tags, or verification statuses.** Report exact values returned by the backend, and explicitly note `verification_status` (`detected`, `evidence_supported`, `reproduced`, or `fix_verified`) and `token_usage.mode`.

## Workflow

Execute these steps in order. See [references/api-integration.md](references/api-integration.md) for authentication details, error handling, and response envelopes, and [references/endpoints-and-schemas.md](references/endpoints-and-schemas.md) for the complete endpoint catalog.

### Step 1: Check Backend Liveness

Run a read-only check before submitting work:

```bash
python scripts/sentinel_client.py health
```

- Expect HTTP `200` with `data.status == "ok"` and `data.database == "connected"`.
- If the request times out once on Render free tier, retry once after the instance wakes up (allow up to 60s timeout).
- Do **not** use `/api/v1/health/ready` as a blocker on Render free tier because it intentionally returns `503` when Redis is absent.

### Step 2: Obtain Authentication

The review, findings, assistant, fix, and export endpoints require `Authorization: Bearer <access_token>`.

- Prefer an already-exported `SENTINEL_ACCESS_TOKEN`.
- If expired (`401` with `"Token has expired."`), refresh using `POST /api/v1/auth/refresh` (note: refresh tokens are **single-use** — replace stored token with the new one returned).
- Only call `POST /api/v1/auth/login` when `SENTINEL_EMAIL` and `SENTINEL_PASSWORD` are provided by the user.
- Only call `POST /api/v1/auth/register` if the user explicitly requests creating a new account.
- Minimum RBAC roles:
  - `member`+ to submit reviews (`POST /api/v1/reviews`) or chat with the assistant (`POST /api/v1/assistant/chat`).
  - `viewer`+ to read reviews, findings, exports, visualizer, or analytics.
  - `reviewer`+ to generate/approve/reject/verify fixes or publish to GitHub.

### Step 3: Validate Local Source Input

Before uploading:

1. Confirm target is one or more `.py` files or a `.zip` archive containing at least one `.py` file.
2. Confirm total upload size is **≤ 10 MB** for the hosted Render backend (≤ server `MAX_UPLOAD_MB` for self-hosted).
3. Exclude `.git/`, `.venv/`, `venv/`, `__pycache__/`, `node_modules/`, and `.env` files when zipping.
4. Refuse to upload non-Python-only projects; explain that the current Sentinel AI backend rejects uploads with no `.py` files (`400 Bad Request`).

### Step 4: Submit Source Code for Review

Use the bundled helper (recommended):

```bash
python scripts/sentinel_client.py review path/to/target.py --project-name my-project
```

Or pass a directory/ZIP archive (directories are zipped in memory safely, excluding `.env`, `.git`, `.venv`, `__pycache__`, `node_modules`):

```bash
python scripts/sentinel_client.py review path/to/python_project/ --project-name my-project --format json
```

Behind the scenes, this performs:
1. `POST /api/v1/reviews` as `multipart/form-data` with field `files` (and optional `project_name` or `repository_id`).
2. Checks HTTP `202` and extracts `data.review_id` and `data.poll_url`.
3. Polls `GET /api/v1/reviews/{review_id}` with exponential backoff (`2s` → `5s`, capped at timeout) until `data.status` is `"completed"` or `"failed"`.

### Step 5: Retrieve Detailed Evidence, Explanations, or Exports

When `status == "completed"`:

- **Full review payload (findings + evidence + suggested fixes):** Already returned by `GET /api/v1/reviews/{review_id}`. Optional query filters: `include_findings=true|false`, `severity=critical|high|medium|low|info`, `category=...`, `verification_status=detected|evidence_supported|reproduced|fix_verified`.
- **Single finding forensic detail:** `GET /api/v1/findings/{finding_id}` (includes `evidence`, `suggested_fixes`, and `test_runs`).
- **Markdown report export:** `python scripts/sentinel_client.py export <review_id> --format markdown` (calls `GET /api/v1/reviews/{review_id}/export?format=markdown`).
- **Explain a finding or ask follow-up questions:** `python scripts/sentinel_client.py ask <review_id> "Explain the highest-severity issue and how to fix it" [--finding-id <uuid>]` (calls `POST /api/v1/assistant/chat`, rate-limited at 20 req/60s per user+IP; returns grounded `answer` + `citations`).

### Step 6: Return Structured Review Results

Present the confirmed backend result clearly using this structure:

1. **Review Confirmation**
   - `review_id`, `repository_name`, `status` (must be `"completed"`), `quality_score` (`/100`), `latency_ms`, `files analyzed` (`len(changed_files)`), `agents_executed`, `analysis mode` (`token_usage.mode`), and `quality_gate` (if present).
2. **Executive Summary**
   - Summarize `ai_report.executive_summary` (if present) and `architecture_impact.summary`.
3. **Prioritized Findings** (ordered by severity: `critical` → `high` → `medium` → `low` → `info`)
   - For each finding, include:
     - `code` and `title`
     - `severity`, `confidence` (as `%`), and `verification_status`
     - `category`, `engine`, and `file:start_line–end_line`
     - `cwe_id` / `owasp_category` (when non-null)
     - `description` (explanation) and `impact`
     - `evidence[]` (`source`, `summary`, redacted `code_snippet`)
     - `suggested_fixes[]` (`diff_patch`, `explanation`, `verification_status`, `is_approved`) if present
4. **Test Gaps** (`test_gaps[]`), if reported.
5. **Caveats**
   - Explicitly mention if `token_usage.mode == "deterministic_fallback"` (static/heuristic pipeline ran without LLM enrichment).
   - Explicitly note that suggested fixes are **not** automatically applied and sandbox verification is unavailable on Render free tier unless `health/sandbox` reports `available: true`.

## Error Handling Summary

| HTTP Status | `error.code` | Action |
|---|---|---|
| `400` | `bad_request` | Fix invalid upload (missing `.py`, bad ZIP, > size limit, path traversal). Do not retry unchanged. |
| `401` | `authentication_failed` | Refresh token once if refresh token available; otherwise ask user for fresh JWT/credentials. Never loop. |
| `403` | `forbidden` | Check `X-Organization-ID` and user RBAC role (`member`+ required to submit reviews). |
| `404` | `not_found` | Review/finding/snapshot missing (note ephemeral `/tmp` storage on Render restarts). |
| `409` | `conflict` | Duplicate resource (e.g. email already registered or repo already connected). |
| `422` | `validation_error` | Inspect `error.details` and fix request fields/types. |
| `429` | `rate_limit_exceeded` | Wait for `Retry-After` header seconds before retrying. |
| `500` / `503` | `internal_server_error` / `service_unavailable` | Report failure honestly with `meta.request_id`. Never fabricate review output. |

## Supporting Files

- [references/api-integration.md](references/api-integration.md) — Authentication lifecycle, envelope validation, error handling, polling, and security controls.
- [references/endpoints-and-schemas.md](references/endpoints-and-schemas.md) — Complete verified list of all 43 FastAPI operations, enums, and JSON response shapes.
- [references/backend-audit.md](references/backend-audit.md) — Phase 1 audit report covering live health, OpenAPI parity, gaps, and recommended non-breaking enhancements.
- [examples/usage-examples.md](examples/usage-examples.md) — Concrete CLI, `curl`, PowerShell, and AI-agent invocation examples.
- [scripts/sentinel_client.py](scripts/sentinel_client.py) — Stdlib-only Python helper script implementing the full validated workflow.
