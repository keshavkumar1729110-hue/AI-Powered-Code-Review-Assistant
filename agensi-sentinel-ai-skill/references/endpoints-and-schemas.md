# Verified Sentinel AI Endpoints & Schemas

Generated from and verified 1:1 against both `backend.main:app.openapi()` and live `https://sentinel-ai-api-fkwf.onrender.com/openapi.json` (**39 paths, 43 operations, zero drift**).

> **Note on OpenAPI response schemas:** Currently all 43 operations return an untyped `{}` schema for `2xx` responses in `/openapi.json` because route handlers return `success_response(...)` dicts directly without `response_model`. The response shapes below are taken directly from the backend Python source code.

## 1. Public / Non-Bearer Endpoints (10 operations)

| Method | Path | Auth | Notes |
|---|---|---|---|
| `GET` | `/health` | None | Liveness probe; returns `status`, `service`, `environment`, `database`, `redis`, `sandbox`. |
| `GET` | `/health/ready` | None | Readiness probe requiring DB + Alembic head + Redis (**returns `503` on Render free tier** because Redis is omitted). |
| `GET` | `/health/sandbox` | None | Read-only sandbox probe (**`available: false`, `fail-closed` on Render free tier**). |
| `GET` | `/api/v1/health` | None | Same as `/health` (used by Render `healthCheckPath`). |
| `GET` | `/api/v1/health/ready` | None | Same as `/health/ready`. |
| `GET` | `/api/v1/health/sandbox` | None | Same as `/health/sandbox`. |
| `POST` | `/api/v1/auth/register` | None | Rate-limited (10/60s/IP). Body: `{email, full_name, password (>=8), organization_name?}`. Returns `201` with `AuthTokenPayload`. |
| `POST` | `/api/v1/auth/login` | None | Rate-limited (10/60s/IP). Body: `{email, password}` (GitHub OAuth returns `503` unless configured). Returns `200` with `AuthTokenPayload`. |
| `POST` | `/api/v1/auth/refresh` | None | Rate-limited (10/60s/IP). Body: `{refresh_token}`. Single-use rotation; returns `200` with new `AuthTokenPayload`. |
| `POST` | `/api/v1/webhooks/github` | HMAC-SHA256 | Requires `X-Hub-Signature-256`, `X-GitHub-Event`, `X-GitHub-Delivery`; replay-protected. Not for general AI agent code review. |

*(Count: 6 health aliases + 3 public auth endpoints + 1 HMAC-authenticated webhook = 10 non-Bearer operations; 33 Bearer-authenticated operations. Total = 43 operations.)*

Documentation endpoints (public HTML/JSON, excluded from API operations):
- `GET /docs` (`200 OK`) — Swagger UI
- `GET /redoc` (`200 OK`) — ReDoc UI
- `GET /openapi.json` (`200 OK`) — OpenAPI 3.1.0 JSON

## 2. Bearer-Authenticated Endpoints (33 operations)

All require `Authorization: Bearer <access_token>`. Org-scoped routes also accept optional `X-Organization-ID: <uuid>` header or `?org_id=<uuid>` query parameter.

### Authentication & Organizations
| Method | Path | Min Role | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/auth/logout` | Any org member | Revokes access token (and optional `refresh_token`; expired/invalid/mismatched refresh tokens handled gracefully in local hardening). |
| `GET` | `/api/v1/auth/me` | Authenticated user | Returns `{user, organizations}`. |
| `GET` | `/api/v1/organizations` | Authenticated user | Lists caller's organizations and roles. |
| `POST` | `/api/v1/organizations` | Authenticated user | Creates org (`201`); body `{name, plan_tier: free\|pro\|enterprise}`. |
| `GET` | `/api/v1/organizations/current/members` | `viewer` | Lists org members. |
| `POST` | `/api/v1/organizations/current/members` | `admin` | Adds existing user (`201`); body `{email, role}`. |
| `GET` | `/api/v1/organizations/current/audit-logs` | `admin` | Paginated audit logs (`page`, `limit <= 100`). |

### Repositories
| Method | Path | Min Role | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/repositories` | `viewer` | Paginated repo list (`page`, `limit <= 100`, `search?`). |
| `POST` | `/api/v1/repositories/connect` | `admin` | Registers repo (`201`); body `{provider, full_name, default_branch, primary_language, external_id?, installation_id?}`. |

### Reviews (Core Code Review Workflow)
| Method | Path | Min Role | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/reviews` | `member` | **Submit Python review** (`202`; rate-limited 10/60s per org+user+IP in local hardening, pending Render deploy). `multipart/form-data`: `files` (`.py`/`.zip`, ≥1 `.py`), optional `repository_id`, optional `project_name`. |
| `GET` | `/api/v1/reviews` | `viewer` | Paginated review history (`page`, `limit <= 100`, `repository_id?`). |
| `GET` | `/api/v1/reviews/{review_id}` | `viewer` | **Poll & fetch review** (`include_findings=true`, `severity?`, `category?`, `verification_status?`). |
| `GET` | `/api/v1/reviews/{review_id}/export` | `viewer` | Export report (`format=markdown\|json`, default `markdown`). |
| `GET` | `/api/v1/reviews/{review_id}/visualizer` | `viewer` | Dependency/execution graph (`file_path?`, `function_name?`, `finding_id?`). Needs stored snapshot. |
| `GET` | `/api/v1/reviews/{review_id}/files` | `viewer` | Read redacted source file from snapshot (`path` required). Needs stored snapshot. |
| `POST` | `/api/v1/reviews/{review_id}/publish-github` | `reviewer` | Approval-gated GitHub PR review publisher (`{approved_by_reviewer: true}`). Requires `GITHUB_TOKEN` on server. |

### Findings
| Method | Path | Min Role | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/findings` | `viewer` | Paginated findings (`page`, `limit <= 200`, `category?`, `severity?`, `verification_status?`, `finding_status?`). |
| `GET` | `/api/v1/findings/{finding_id}` | `viewer` | Full forensic finding detail with `evidence`, `suggested_fixes`, and `test_runs`. |
| `POST` | `/api/v1/findings/{finding_id}/feedback` | `member` | Submit feedback (`201`): `{action, comment?, create_learning}`. |

### Suggested Fixes & Sandbox Verification
| Method | Path | Min Role | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/fixes` | `viewer` | List fixes (`review_id?`, `finding_id?`, `verification_status?`). |
| `POST` | `/api/v1/fixes/generate` | `reviewer` | Batch-synthesize missing fixes (`{review_id?}`). Needs stored snapshot. |
| `POST` | `/api/v1/findings/{finding_id}/fixes` | `reviewer` | Synthesize fix for one finding (`201`). Needs stored snapshot. |
| `POST` | `/api/v1/fixes/{fix_id}/approve` | `reviewer` | Approve fix (sets finding status to `accepted`; does not mutate source). |
| `POST` | `/api/v1/fixes/{fix_id}/reject` | `reviewer` | Reject fix (`{reason?}`; sets fix status to `skipped`). |
| `POST` | `/api/v1/fixes/{fix_id}/verify` | `reviewer` | Verify approved fix in Docker sandbox (`{run_regression_suite}`). **Fail-closed on Render free tier** (`actually_verified: false`). |
| `GET` | `/api/v1/fixes/{fix_id}/verification-status` | `viewer` | Poll fix verification lifecycle (`task_id?`). |

### AI Assistant, Rules, Learnings & Analytics
| Method | Path | Min Role | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/assistant/chat` | `member` | Grounded Q&A (20/60s rate limit). Body: `{repository_id?, review_id?, finding_id?, message, history[]}`. Needs stored snapshot. |
| `GET` | `/api/v1/rules` | `viewer` | List custom review rules (`repository_id?`). |
| `POST` | `/api/v1/rules` | `admin` | Create rule (`201`): `{repository_id?, name, description, rule_type, rule_payload, severity_override?}`. |
| `PATCH` | `/api/v1/rules/{rule_id}` | `admin` | Toggle rule `{is_enabled}`. |
| `GET` | `/api/v1/learnings` | `viewer` | List repository/org learnings (`repository_id?`). |
| `PATCH` | `/api/v1/learnings/{learning_id}` | `admin` | Toggle learning `{is_active}`. |
| `GET` | `/api/v1/analytics/overview` | `viewer` | Analytics dashboard metrics (`repo_id?`, `window_days: 1..365`, default `30`). |

## 3. Core Response Shapes

### `GET /api/v1/reviews/{review_id}` (`data`)

```json
{
  "id": "uuid",
  "repository_id": "uuid",
  "repository_name": "string",
  "source_type": "upload | pr | manual",
  "status": "queued | parsing | scanning | investigating | verifying | completed | failed",
  "quality_score": 85.0,
  "latency_ms": 1420,
  "token_usage": {
    "mode": "deterministic_fallback | llm:gemini | llm:openai | llm:anthropic",
    "budget_tokens": 40000,
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0,
    "calls": 0,
    "models_used": [],
    "agents_executed": ["coordinator", "bug_analyst", "..."],
    "rejected_ungrounded_count": 0,
    "quality_metrics": {
      "functions_analyzed": 0.0,
      "avg_complexity": 0.0,
      "max_complexity": 0.0
    },
    "quality_gate": {},
    "cache_hit": false
  },
  "ai_report": { "executive_summary": "..." },
  "architecture_impact": { "modules_count": 1, "edges_count": 0, "summary": "..." },
  "test_gaps": [],
  "agents_executed": [],
  "started_at": "iso8601",
  "completed_at": "iso8601 | null",
  "changed_files": [
    {
      "id": "uuid",
      "file_path": "app.py",
      "language": "python",
      "additions": 42,
      "patch_hash": "sha256"
    }
  ],
  "findings": [
    {
      "id": "uuid",
      "review_id": "uuid",
      "repository_id": "uuid",
      "code": "FIND-001",
      "engine": "bandit",
      "category": "security",
      "title": "[B602] subprocess call with shell=True",
      "severity": "high",
      "confidence": 0.9,
      "verification_status": "evidence_supported",
      "file": "app.py",
      "start_line": 12,
      "end_line": 12,
      "description": "...",
      "impact": "...",
      "cwe_id": "CWE-78",
      "owasp_category": "A03:2021-Injection",
      "fingerprint_hash": "sha256",
      "status": "open",
      "created_at": "iso8601",
      "evidence": [
        {
          "id": "uuid",
          "source": "bandit",
          "summary": "Bandit B602 matched at app.py:12",
          "code_snippet": "...",
          "metadata": {}
        }
      ],
      "suggested_fixes": [
        {
          "id": "uuid",
          "diff_patch": "...",
          "explanation": "...",
          "generated_test_code": "...",
          "verification_status": "pending",
          "is_approved": false,
          "approved_at": null
        }
      ]
    }
  ]
}
```

### `POST /api/v1/assistant/chat` (`data`)

```json
{
  "review_id": "uuid",
  "repository_name": "string",
  "mode": "deterministic_grounded | llm:gemini | llm:openai | llm:anthropic",
  "answer": "Markdown answer with exact file:line citations",
  "citations": [
    {
      "file": "app.py",
      "start_line": 12,
      "end_line": 12,
      "symbol": "FIND-001",
      "reason": "..."
    }
  ],
  "truncated": false,
  "truncated_files": [],
  "symbols_count": 5
}
```

## 4. Verified Enums

- **`OrgRole`:** `owner`, `admin`, `reviewer`, `member`, `viewer`
- **`RepoProvider`:** `upload`, `github`, `gitlab`, `bitbucket`, `ado`
- **`ReviewSourceType`:** `upload`, `pr`, `manual`
- **`ReviewStatus`:** `queued`, `parsing`, `scanning`, `investigating`, `verifying`, `completed`, `failed`
- **`Severity`:** `critical`, `high`, `medium`, `low`, `info`
- **`VerificationStatus`:** `detected`, `evidence_supported`, `reproduced`, `fix_verified`
- **`FindingStatus`:** `open`, `accepted`, `dismissed`, `fixed`
- **`EvidenceSourceType`:** `ast`, `ruff`, `bandit`, `semgrep`, `dependency`, `dataflow`, `test_output`, `llm_trace`
- **`FixVerificationStatus`:** `pending`, `passed`, `failed`, `skipped`
- **`RuleType`:** `semgrep_yaml`, `ast_policy`, `natural_language_guideline`, `quality_gate`
- **`FeedbackAction`:** `helpful`, `false_positive`, `wont_fix`, `fix_accepted`, `fix_rejected`
