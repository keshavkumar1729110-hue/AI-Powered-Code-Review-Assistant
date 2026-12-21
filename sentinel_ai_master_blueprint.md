# Sentinel AI: Master Product & Technical Architecture Blueprint

**Version:** 1.0 (Pre-Implementation Design Freeze)  
**Date:** December 15, 2026  
**Scope:** Complete Product Requirements, System & Component Architecture, Database & API Specs, 12 Intelligence Engines, Multi-Agent Pipeline, Security Model, UI/UX Specs, Roadmap, Benchmarking, and Implementation Task Breakdown.

## 1. Product Requirements Document (PRD)

### 1.1 Executive Summary & Product Vision
Sentinel AI is an independent, evidence-based AI code review and software intelligence platform. Rather than operating as a generic LLM wrapper that posts unverified commentary on diffs, Sentinel AI anchors every finding in deterministic static analysis, AST/graph context, structured AI reasoning, and isolated test execution.

**Defining Operating Loop:**  
`Detect → Understand → Investigate → Explain → Suggest → Test → Verify → Report`

**Core Differentiation:**
- **Evidence-First Findings:** Every reported issue must include exact file/line references, deterministic or code-backed evidence, triggering conditions, and impact.
- **Three-Axis Classification:** Strict separation of **Severity** (business/technical risk), **Confidence** (analytical certainty), and **Verification Status** (`DETECTED`, `EVIDENCE-SUPPORTED`, `REPRODUCED`, `FIX-VERIFIED`).
- **Sandboxed Patch Verification:** Proposed fixes are tested in ephemeral, network-isolated containers before being presented as verified—and never applied without explicit human approval.

### 1.2 Target Users & Personas
| Persona | Primary Context | Core Pain Points | Key Sentinel AI Value |
| :--- | :--- | :--- | :--- |
| **Individual Developer / CS Student** | Solo projects, coursework, open-source contributions | Blind spots in edge cases, security basics, and test coverage | Clear explanations, execution visualizations, and automated `pytest` generation |
| **Startup Engineering Team** | Fast-moving PR velocity (5–50 engineers) | Senior reviewer bottlenecks, noisy linters, regressions slipping to production | Automated PR review with low false-positive noise and verified fix diffs |
| **AppSec / Security Engineer** | Vulnerability triage across dozens of repos | High SAST false positives, lack of exploitability/reachability context | Deterministic SAST + taint/reachability context + CWE/OWASP mapping |
| **VP of Engineering / Tech Lead** | Multi-repo org governance and quality tracking | No visibility into recurring defect patterns, review latency, or quality trends | Org-level quality trends, custom policy gates, and fix-acceptance analytics |

### 1.3 Competitive Reference Benchmark (Publicly Observable CodeAnt AI Capabilities)
To establish an industry baseline without speculating on or copying proprietary internals, the table below records only publicly documented capabilities from [CodeAnt AI Documentation](https://docs.codeant.ai/pull_request/features/code_review), [CodeAnt AI Integrations](https://codeant.ai/integrations), and [CodeAnt AI Quality Gates](https://codeant.ai/ai-code-review/quality-gates). Sentinel AI's architecture, prompts, models, schemas, and algorithms are designed independently.

| Capability Area | Publicly Documented Reference Baseline (CodeAnt AI) | Sentinel AI Independent Design Direction |
| :--- | :--- | :--- |
| **PR Review & Inline Comments** | Automatic line-level PR comments with issue description, severity, suggested fix, and numbered steps of reproduction; `@codeant-ai: review` re-trigger | Deterministic AST/SAST pre-pass + multi-agent investigation + structured JSON findings separating Severity, Confidence, and Verification Status |
| **Fix Workflows** | One-click commit suggestion, Copy Prompt for AI Agent (Cursor, Copilot, Claude Code), IDE side-panel diffs | Human-approved diff patches backed by isolated sandbox test execution (`FIX-VERIFIED`) that rejects patches causing regressions |
| **Quality Gates & Security** | PR pass/fail quality gates for security, secrets, SCA, duplication, and code coverage; SAST and CVE auto-fix | Transparent rule engine with org/repo custom policies, OWASP/CWE mapping, and reproducible security test harnesses |
| **Repo Learnings & Chat** | PR comment replies (`@codeant-ai ask:`) and dismissal-driven learnings stored in settings | Contextual repository assistant grounded in AST/call-graph retrieval + auditable, versioned repo convention rules |
| **Ecosystem Integrations** | GitHub, GitLab, Bitbucket, Azure DevOps; VS Code, Visual Studio, Cursor, Windsurf, JetBrains, CLI; GitHub Actions, Jenkins, CircleCI; Jira, Linear, Slack, Teams | Phased rollout: Local Python upload MVP first → GitHub App + GitHub Actions → GitLab/Bitbucket/Azure DevOps, IDEs, and issue trackers |
| **Differentiators** | Focus on PR automation, security/cloud posture, and IDE/agent workflows | Interactive **Code Execution Visualizer (Engine 11)**, **Sandboxed Patch Verification**, and **Probabilistic AI-Code Pattern Research (Engine 04)** |

### 1.4 Functional & Non-Functional Requirements
**Functional Requirements (FR):**
- **FR-01:** Ingest source code via archive/file upload (MVP) and Git provider webhooks/API (Phase 4).
- **FR-02:** Parse multi-file projects into ASTs and dependency graphs without relying solely on LLM tokenization.
- **FR-03:** Execute deterministic linters, SAST scanners, and dependency audits in parallel.
- **FR-04:** Orchestrate multi-agent LLM investigation over changed code and retrieved repository context.
- **FR-05:** Deduplicate overlapping findings across engines while merging supporting evidence.
- **FR-06:** Generate minimal unified diffs and unit/regression test candidates.
- **FR-07:** Execute tests against original and patched code inside isolated sandboxes.
- **FR-08:** Serve interactive web dashboards, execution visualizations, contextual AI chat, and exportable reports (JSON/Markdown/PDF).

**Non-Functional Requirements (NFR):**
- **Latency:** Static-only feedback < 15s for a typical PR (< 20 changed files); full AI + sandbox verification < 90s p95.
- **Reliability:** Idempotent review jobs with automatic retry on transient LLM/network failures; graceful degradation to deterministic-only findings if LLM provider is unavailable.
- **Security & Privacy:** Strict multi-tenant org isolation; zero default persistence of raw confidential source code in vector indexes without explicit opt-in; zero outbound network in code-execution sandboxes.
- **Scalability:** Horizontally scalable stateless API pods and separate worker pools for static analysis, AI orchestration, and sandbox execution.

## 2. System Architecture & Technology Stack Evaluation

### 2.1 Critical Evaluation of the Proposed Technology Stack
Rather than adopting the proposed stack uncritically, each layer is evaluated against realistic production alternatives.

| Layer | Proposed Choice | Viable Alternatives | Architectural Verdict & Justification |
| :--- | :--- | :--- | :--- |
| **Frontend** | Next.js (App Router), TypeScript, Tailwind CSS, shadcn/ui | Vite + React SPA, Remix, SvelteKit | **Adopt Proposed + Framer Motion + React Flow.** Next.js + TS + shadcn/ui provides rapid enterprise UI velocity, accessible primitives, and SSR/API proxying. Add React Flow/D3 for Engine 11 graphs and Framer Motion for restrained pipeline/diff motion. |
| **Backend API** | Python + FastAPI | Go (Gin/Fiber), Node.js (NestJS), Rust (Axum) | **Adopt Proposed.** Python is the native ecosystem for Tree-sitter bindings, Ruff/Bandit/Semgrep orchestration, `pytest`, and LLM SDKs. FastAPI offers async I/O, Pydantic v2 strict JSON validation, and auto-generated OpenAPI docs. |
| **Primary Database** | PostgreSQL | MySQL, CockroachDB, MongoDB | **Adopt Proposed.** Relational integrity across 16 linked entities, JSONB for flexible evidence payloads, Row-Level Security (RLS) for org isolation, and mature migrations via Alembic. |
| **Vector Search** | `pgvector` (inside PostgreSQL) | Qdrant, Pinecone, Weaviate | **Adopt `pgvector` (Scoped/Opt-In Only).** Eliminates operating a second database in Phases 1–3 and guarantees transactional consistency with Postgres RLS. Avoid indexing entire proprietary repos by default; embed only opted-in function/symbol summaries and repo learnings. |
| **Cache & Job Queue** | Redis + Celery | Temporal, BullMQ, RabbitMQ + Dramatiq | **Adopt Redis + Celery for Phases 1–3; evaluate Temporal for Phase 4+.** Celery is battle-tested in Python and fast to ship for MVP async pipelines. For complex multi-step PR DAGs with long-running sandbox retries at enterprise scale, Temporal's durable execution becomes superior—keep orchestration logic behind an internal `JobDispatcher` interface so migration is clean. |
| **Code Parsing** | Tree-sitter | Python `ast` module only, ANTLR, Joern (CPG) | **Adopt Hybrid: Python `ast` (Phase 1 MVP) + Tree-sitter (Phase 2+).** Python's built-in `ast` + `symtable` gives instant, zero-friction accuracy for the Python MVP. Tree-sitter provides uniform, incremental, error-tolerant CST parsing as we expand to C++, Java, JS, and TS. |
| **Static & Security Tools** | Ruff, Semgrep, Bandit, ESLint | SonarQube, CodeQL, Flake8 + Pylint | **Adopt Proposed + `pip-audit` / OSV-Scanner.** Ruff replaces Flake8/isort/pyupgrade at 10–100x speed. Bandit covers Python-specific security AST checks; Semgrep adds cross-language taint/custom rules; `pip-audit`/OSV-Scanner covers CVE dependency auditing. CodeQL is powerful but licensing/build-time constraints make Semgrep better for an independent SaaS. |
| **AI / LLM Layer** | Modular LLM Provider Abstraction | Hardcoded single vendor SDK, LangChain | **Adopt Thin Custom Provider Abstraction (e.g., LiteLLM or custom adapter + Pydantic structured outputs).** Avoid heavy framework lock-in (like full LangChain chains) that obscures prompts and inflates token usage. A thin router supports Gemini, OpenAI, Anthropic, or self-hosted vLLM with deterministic JSON schema enforcement. |
| **Sandbox Execution** | Docker (standard containers) | Firecracker microVMs, gVisor (`runsc`), Kata Containers | **Refine Proposal: Docker with `--network=none` + non-root + seccomp for local MVP; gVisor (`runsc`) or Firecracker microVMs for multi-tenant production.** Standard Docker shares the host kernel—acceptable for local single-user MVP, but insufficient isolation for running untrusted third-party PR code in multi-tenant cloud production. |

### 2.2 High-Level System Architecture Diagram
```mermaid
flowchart TB
    subgraph Clients["Client Layer"]
        Web["Web Dashboard (Next.js + TS)"]
        Git["Git Providers (GitHub / GitLab Webhooks)"]
        IDE["IDE / CLI / CI Integrations (Phase 4+)"]
    end

    subgraph Edge["API & Control Plane"]
        API["FastAPI Gateway (Auth, RBAC, Rate Limit, Webhooks)"]
        Orch["Review Orchestrator (Workflow State Machine)"]
    end

    subgraph Data["Data & State Layer"]
        PG[("PostgreSQL + pgvector + RLS")]
        Redis[("Redis (Cache, Broker, Rate Limits)")]
        Obj[("Encrypted Object Store (Archives, Diffs, Logs)")]
    end

    subgraph Workers["Isolated Worker Pools (Celery)"]
        WStatic["Static & AST Worker Pool (Tree-sitter, Ruff, Bandit, Semgrep)"]
        WAI["AI Reasoning Worker Pool (8-Agent Router + Prompt Guard)"]
        WSandbox["Ephemeral Sandbox Pool (Docker / gVisor, network=none)"]
    end

    Web --> API
    Git --> API
    IDE --> API
    API --> PG
    API --> Redis
    API --> Obj
    API --> Orch
    Orch --> Redis
    Redis --> WStatic
    Redis --> WAI
    Redis --> WSandbox
    WStatic --> PG
    WAI --> PG
    WSandbox --> PG
```

## 3. Component-Level Architecture

To prevent tight coupling and blast-radius overlap, Sentinel AI is divided into six independently deployable service domains:

1. **API & Auth Service (`backend/api`, `backend/authentication`):**
   - Handles OAuth 2.0/OIDC login, JWT issuance, API tokens, RBAC policy checks, organization scoping, webhook signature validation, and paginated REST responses.
   - Never runs code analysis or executes user code synchronously inside HTTP request handlers.
2. **Orchestration Layer (`backend/reviews/orchestrator.py`):**
   - Manages the deterministic review state machine (`QUEUED → INGESTING → PARSING → STATIC_SCAN → AI_INVESTIGATION → VERIFYING → COMPLETED / FAILED`).
   - Enforces per-review token budgets, timeouts, and partial-failure fallbacks (e.g., publishing static findings even if LLM APIs time out).
3. **Static & Structural Analysis Workers (`engines/code_parser`, `engines/security_analysis`, `engines/code_quality`):**
   - Stateless CPU-bound workers that mount a temporary read-only checkout of the target snapshot, build the AST/dependency graph, run Ruff, Bandit, Semgrep, and dependency audits, and normalize all tool outputs into the unified `RawSignal` schema.
4. **AI Reasoning Service (`ai/model_router`, `ai/agents`, `ai/retrieval`, `ai/prompts`):**
   - Handles secret redaction, prompt-injection delimiting, context-window budgeting, role-based agent prompts, structured JSON validation (Pydantic), and finding deduplication.
5. **Isolated Sandbox Execution Workers (`engines/verification`):**
   - Dedicated worker pool with strict kernel/container isolation, zero access to production DB/secrets, and no outbound internet. Receives a source snapshot, test script, and candidate patch; returns structured `TestRunResult` (`passed`, `failed`, `exit_code`, `stdout_tail`, `duration_ms`).
6. **Git & Notification Integration Workers (`integrations/github`, `integrations/cicd`):**
   - Handles GitHub App JWT/installation token rotation, PR diff fetching, idempotent inline review comment posting (preventing duplicate comments on re-runs), and CI commit status checks.

## 4. Database Schema

PostgreSQL 16+ serves as the system of record. Every tenant-owned table includes `organization_id` (enforced via application-layer query filters and PostgreSQL Row-Level Security).

### 4.1 Entity-Relationship Overview
```mermaid
erDiagram
    organizations ||--o{ memberships : has
    users ||--o{ memberships : joins
    organizations ||--o{ repositories : owns
    repositories ||--o{ pull_requests : tracks
    repositories ||--o{ commits : contains
    pull_requests ||--o{ commits : includes
    commits ||--o{ changed_files : modifies
    repositories ||--o{ reviews : undergoes
    pull_requests ||--o{ reviews : triggers
    reviews ||--o{ findings : produces
    findings ||--o{ evidence : supported_by
    findings ||--o{ suggested_fixes : proposes
    suggested_fixes ||--o{ test_runs : verified_by
    organizations ||--o{ review_rules : configures
    repositories ||--o{ learnings : accumulates
    findings ||--o{ feedback : receives
    organizations ||--o{ audit_logs : records
```

### 4.2 Core Table Definitions (16 Entities)

| Table | Primary Key | Key Foreign Keys | Core Columns & Constraints | Key Indexes |
| :--- | :--- | :--- | :--- | :--- |
| `users` | `id (UUID)` | — | `email (UNIQUE)`, `full_name`, `avatar_url`, `oauth_provider`, `oauth_sub`, `is_active`, `created_at`, `updated_at` | `idx_users_email` |
| `organizations` | `id (UUID)` | — | `name`, `slug (UNIQUE)`, `plan_tier`, `retention_days (INT DEFAULT 30)`, `vector_indexing_enabled (BOOL DEFAULT FALSE)`, `created_at` | `idx_orgs_slug` |
| `memberships` | `id (UUID)` | `user_id`, `organization_id` | `role (ENUM: owner, admin, reviewer, member, viewer)`, `created_at`, `UNIQUE(user_id, organization_id)` | `idx_memberships_org_user` |
| `repositories` | `id (UUID)` | `organization_id` | `provider (upload, github, gitlab, bitbucket, ado)`, `external_id`, `full_name`, `default_branch`, `primary_language`, `installation_id`, `is_active`, `created_at` | `idx_repos_org`, `UNIQUE(organization_id, provider, full_name)` |
| `pull_requests` | `id (UUID)` | `repository_id`, `organization_id` | `pr_number`, `title`, `author_handle`, `source_branch`, `target_branch`, `head_sha`, `status (open, merged, closed)`, `created_at`, `updated_at` | `UNIQUE(repository_id, pr_number)` |
| `commits` | `id (UUID)` | `repository_id`, `pull_request_id (NULLABLE)`, `organization_id` | `sha`, `message`, `author_name`, `author_email`, `committed_at` | `UNIQUE(repository_id, sha)` |
| `changed_files` | `id (UUID)` | `commit_id`, `review_id`, `organization_id` | `file_path`, `change_type (added, modified, deleted, renamed)`, `language`, `additions`, `deletions`, `patch_hash` | `idx_changed_files_review` |
| `reviews` | `id (UUID)` | `organization_id`, `repository_id`, `pull_request_id (NULLABLE)`, `triggered_by_user_id (NULLABLE)` | `source_type (upload, pr, manual)`, `status (queued, parsing, scanning, investigating, verifying, completed, failed)`, `quality_score (NUMERIC)`, `token_usage (JSONB)`, `latency_ms (INT)`, `started_at`, `completed_at` | `idx_reviews_org_status`, `idx_reviews_repo_created` |
| `findings` | `id (UUID)` | `review_id`, `organization_id`, `repository_id` | `code (e.g. FIND-001)`, `engine_name`, `category`, `title`, `description`, `impact`, `file_path`, `start_line`, `end_line`, `severity (critical, high, medium, low, info)`, `confidence (NUMERIC 0-1)`, `verification_status (detected, evidence_supported, reproduced, fix_verified)`, `cwe_id`, `owasp_category`, `fingerprint_hash`, `status (open, accepted, dismissed, fixed)`, `created_at` | `idx_findings_review_sev`, `idx_findings_fingerprint`, `idx_findings_org_status` |
| `evidence` | `id (UUID)` | `finding_id`, `organization_id` | `source_type (ast, ruff, bandit, semgrep, dependency, dataflow, test_output, llm_trace)`, `summary`, `code_snippet`, `metadata_json (JSONB)`, `created_at` | `idx_evidence_finding` |
| `suggested_fixes` | `id (UUID)` | `finding_id`, `organization_id` | `diff_patch (TEXT)`, `explanation`, `generated_test_code (TEXT)`, `verification_status (pending, passed, failed, skipped)`, `approved_by_user_id (NULLABLE)`, `approved_at`, `created_at` | `idx_fixes_finding` |
| `test_runs` | `id (UUID)` | `suggested_fix_id (NULLABLE)`, `review_id`, `organization_id` | `run_type (reproduction, patch_verification, regression)`, `runner_image`, `exit_code`, `passed_count`, `failed_count`, `duration_ms`, `stdout_excerpt`, `stderr_excerpt`, `created_at` | `idx_test_runs_fix`, `idx_test_runs_review` |
| `review_rules` | `id (UUID)` | `organization_id`, `repository_id (NULLABLE)` | `name`, `description`, `rule_type (semgrep_yaml, ast_policy, natural_language_guideline, quality_gate)`, `rule_payload (JSONB)`, `severity_override`, `is_enabled`, `created_at` | `idx_rules_org_repo` |
| `learnings` | `id (UUID)` | `organization_id`, `repository_id`, `source_feedback_id (NULLABLE)` | `pattern_summary`, `rule_guidance`, `scope (repo, org)`, `embedding (VECTOR(1536), NULLABLE)`, `is_active`, `created_at` | `idx_learnings_repo`, `HNSW(embedding)` |
| `feedback` | `id (UUID)` | `finding_id`, `user_id`, `organization_id` | `action (helpful, false_positive, wont_fix, fix_accepted, fix_rejected)`, `comment`, `created_at` | `idx_feedback_finding`, `idx_feedback_org` |
| `audit_logs` | `id (UUID)` | `organization_id`, `actor_user_id (NULLABLE)` | `action`, `resource_type`, `resource_id`, `ip_address`, `user_agent`, `details_json (JSONB)`, `created_at` | `idx_audit_org_created` |

### 4.3 `pgvector` Policy & Data Minimization
- `pgvector` is used **only** for `learnings.embedding` and an optional `symbol_summaries` table when `organizations.vector_indexing_enabled = true`.
- Raw confidential source files are **never** bulk-embedded by default; structural AST symbol lookup and targeted file slicing handle 85%+ of context retrieval deterministically without vector storage overhead or leakage risk.

## 5. API Specification

All endpoints are served under `/api/v1`, authenticated via `Authorization: Bearer <JWT>` (or scoped API tokens), and return a uniform JSON envelope (`data`, `meta`, `error`).

### 5.1 Core REST Endpoints

| Method & Path | Auth / RBAC | Request Payload / Query | Response Summary |
| :--- | :--- | :--- | :--- |
| `POST /api/v1/auth/login` | Public (OAuth callback / exchange) | `{ "provider": "github", "code": "...", "redirect_uri": "..." }` | `{ "access_token", "refresh_token", "user", "organizations" }` |
| `POST /api/v1/repositories/connect` | Admin+ | `{ "provider": "upload" \| "github", "full_name": "...", "installation_id": "..." }` | `201 Created` with repository record and webhook status |
| `GET /api/v1/repositories` | Member+ | `?org_id=&page=1&limit=20&search=` | Paginated list of repositories with last review score and open critical counts |
| `POST /api/v1/reviews` | Member+ | Multipart `.zip`/files (MVP) OR `{ "repository_id", "pull_request_id", "commit_sha", "engines": [...] }` | `202 Accepted` `{ "review_id", "status": "queued", "poll_url" }` |
| `GET /api/v1/reviews/{id}` | Member+ | `?include_findings=true&severity=&category=&verification_status=` | Review metadata, pipeline stage progress, quality score, and filtered findings |
| `GET /api/v1/findings/{id}` | Member+ | — | Full finding object: description, exact lines, merged `evidence[]`, `suggested_fixes[]`, and `test_runs[]` |
| `POST /api/v1/findings/{id}/feedback` | Member+ | `{ "action": "false_positive" \| "helpful" \| "wont_fix", "comment": "...", "create_learning": true }` | `201 Created` feedback record + optional draft learning |
| `POST /api/v1/fixes/{id}/verify` | Reviewer+ | `{ "run_regression_suite": true }` | `202 Accepted` triggers isolated sandbox execution; updates `verification_status` |
| `GET /api/v1/analytics/overview` | Member+ | `?org_id=&repo_id=&window_days=30` | Reviews completed, findings by severity, fix acceptance/verification rates, latency, quality trend series |
| `POST /api/v1/rules` | Admin+ | `{ "repository_id": null, "name": "...", "rule_type": "...", "rule_payload": {...} }` | `201 Created` custom rule or quality gate policy |
| `POST /api/v1/assistant/chat` | Member+ | `{ "repository_id", "review_id", "finding_id", "message": "...", "history": [...] }` | Streamed (SSE) or JSON response with mandatory file/line citations |
| `POST /api/v1/webhooks/github` | Signed HMAC-SHA256 | GitHub PR/comment event payload + `X-Hub-Signature-256` + `X-GitHub-Delivery` | `202 Accepted` after signature verification and replay-cache check |

### 5.2 Standard Finding JSON Contract
Every finding is validated against this Pydantic schema before persistence or UI rendering:
```json
{
  "id": "FIND-001",
  "engine": "bug_detection",
  "category": "logic_error",
  "title": "Incorrect upper-bound condition",
  "severity": "high",
  "confidence": 0.96,
  "file": "src/billing/tiers.py",
  "start_line": 24,
  "end_line": 27,
  "description": "Strict '<' excludes the exact tier threshold (100), misclassifying boundary accounts.",
  "evidence": [
    { "source": "ast", "summary": "Condition 'seats < PRO_MAX_SEATS' omits equality at 100" },
    { "source": "test_output", "summary": "calc_tier(100) returned 'enterprise', expected 'pro'" }
  ],
  "impact": "Accounts at exactly 100 seats are billed at the Enterprise rate.",
  "suggested_fix": {
    "diff": "- if seats < PRO_MAX_SEATS:\n+ if seats <= PRO_MAX_SEATS:",
    "requires_approval": true
  },
  "verification": {
    "status": "fix_verified",
    "test_case": "tests/test_tiers_gen.py::test_calc_tier_exact_limit",
    "sandbox_duration_ms": 190
  }
}
```

## 6. AI Engine Specifications (The 12 Core Engines)

| Engine | Deterministic Foundation | AI / Reasoning Layer | Primary Outputs | Key Technical Boundaries / Limits |
| :--- | :--- | :--- | :--- | :--- |
| **01. Intelligent Code Understanding** | Python `ast` (MVP) + Tree-sitter CST (Phase 2+: C++, Java, JS, TS); import resolver & symbol table | Summarizes unfamiliar modules and maps semantic intent across changed hunks | Symbol index, AST slices, cross-file context bundle | Dynamic metaprogramming (`eval`, reflection) cannot be resolved statically with 100% completeness |
| **02. Advanced Bug Detection** | Ruff, mypy/pyright type diagnostics, AST control-flow & null-check heuristics | Investigates subtle logic bugs, off-by-one bounds, state transitions, race conditions | Structured bug findings with triggering input conditions | Concurrency/race detection is best-effort statically; requires runtime reproduction to confirm |
| **03. Security Intelligence** | Bandit, Semgrep (OWASP/CWE rules), secret regex/entropy scanner, `pip-audit`/OSV CVE lookup | Evaluates reachability, authz/authn business logic flaws, and false-positive filtering | CWE/OWASP-tagged findings distinguishing confirmed vs. potential risks | Cannot replace full dynamic pentesting (DAST) for runtime infrastructure exploits |
| **04. AI-Generated Code Pattern Analysis** | AST structural repetition metrics, comment-to-code uniformity, repo style-drift delta | Evaluates stylistic anomalies and generates alternative non-AI explanations | Likelihood band (`Low`/`Moderate`/`High`/`Inconclusive`), observations, caveats | **Probabilistic & Experimental:** Never presented as proof of authorship or misconduct; high false-positive risk on boilerplate/standard library code |
| **05. Performance Intelligence** | AST nested-loop detector, ORM query-in-loop heuristics, blocking I/O in `async def` checks | Explains algorithmic complexity ($O(n^2)$) and proposes caching/batching refactors | Static complexity estimates + optimization suggestions | Explicitly labeled as **static estimates**, distinct from profiled runtime latency |
| **06. Automated Testing Intelligence** | Coverage parser (`coverage.py`), AST branch extractor, assertion strength checker | Generates targeted `pytest` unit, boundary, and regression test candidates | Runnable test files + untested branch map | Generated tests requiring complex external mocks/DB fixtures may fail setup and fall back to draft status |
| **07. Dependency & Impact Mapping** | Static import graph + function/class call graph + API route extractor | Explains downstream behavioral risk of signature or schema changes | Interactive dependency graph + impacted-module list | Indirect event-bus or dynamic HTTP calls across microservices require explicit manifest metadata |
| **08. Code Quality Intelligence** | Radon/AST cyclomatic complexity, token-based clone detector, dead-code heuristics | Suggests modular decomposition and naming/responsibility improvements | Transparent weighted quality score (0–100) with formula breakdown | Score weights must be configurable per org to avoid penalizing domain-specific patterns |
| **09. AI Developer Assistant** | AST symbol lookup + targeted file/line slicer + optional `pgvector` repo learnings | Grounded Q&A over bugs, functions, dependencies, and PR impact | Cited answers referencing exact files, symbols, and line numbers | Refuses to fabricate unseen file contents; flags when context was truncated |
| **10. Intelligent Fix Assistant** | Diff validator (`git apply --check`), AST syntax verifier, regression runner | Generates minimal, idiomatic patches and plain-English fix rationale | Unified before/after diff + approval workflow | Never commits or mutates production repos automatically; human approval is mandatory |
| **11. Code Execution Visualizer** | AST CFG (Control Flow Graph) + static call graph + taint/failure path tracer | Annotates execution steps in developer/student-friendly plain language | JSON graph payload rendered as animated call/sequence/branch diagrams | Static path projection (not a live step-debugger); clearly marks conditional vs. guaranteed branches |
| **12. Engineering Intelligence Dashboard** | PostgreSQL materialized aggregates over `reviews`, `findings`, `feedback`, `test_runs` | Optional executive digest summarizing recurring root causes | Repo/org KPIs: review turnaround, severity mix, fix acceptance & verification rates | Metrics must never be weaponized as individual developer surveillance scores |

## 7. Multi-Agent Workflow & Review Pipeline

### 7.1 Ten-Stage Review Pipeline
1. **Ingest:** Receive uploaded archive or signed Git PR webhook; persist snapshot to encrypted object storage.
2. **Context Retrieval:** Identify changed files, compute hunks, and retrieve surrounding callers/callees and active `review_rules` / `learnings`.
3. **Code Parsing:** Build AST/CST and module dependency map via Python `ast` / Tree-sitter.
4. **Deterministic Analysis:** Run Ruff, Bandit, Semgrep, dependency audit, and complexity checks in parallel; produce `RawSignal[]`.
5. **AI Investigation:** Coordinator dispatches specialist agents with redacted code hunks + deterministic signals.
6. **Deduplication & Evidence Validation:** Merge overlapping findings by `(file, line_range, root_cause_fingerprint)` and strip any finding lacking grounded evidence.
7. **Three-Axis Scoring:** Compute independent **Severity** (`CRITICAL..INFORMATIONAL`), **Confidence** (`0.00–1.00`), and initial **Verification Status** (`DETECTED` or `EVIDENCE-SUPPORTED`).
8. **Fix & Test Synthesis:** Generate minimal candidate patches and `pytest` reproduction/regression tests for `MEDIUM+` findings.
9. **Isolated Verification:** Run tests in ephemeral sandbox before and after applying patch; promote status to `REPRODUCED` and `FIX-VERIFIED` (or discard regressive patches).
10. **Report & Publish:** Persist validated JSON findings, update dashboard analytics, and (Phase 4+) publish inline PR comments and CI status checks.

### 7.2 Eight Logical Agent Roles (Single Routed LLM Architecture)
All eight roles are **logical prompt/schema specialists** sharing one underlying modular LLM router (using a fast/low-cost tier for triage/summarization and a stronger reasoning tier for deep bug/security/fix analysis) rather than eight separate models.

| Logical Agent | Task Ownership | Inputs | Output Contract | Failure Handling |
| :--- | :--- | :--- | :--- | :--- |
| **1. Coordinator** | Plans which specialist agents run based on language, file types, and diff size; enforces token budget | Diff metadata, file list, active rules | Execution plan DAG | Falls back to default static-only + Bug/Security subset |
| **2. Bug Analyst** | Logic errors, boundary conditions, null/exception handling, state transitions | AST slices, type errors, Ruff signals | `CandidateFinding[]` (JSON) | Retry once with schema repair; log & skip on timeout |
| **3. Security Analyst** | Injection, authz/authn, secrets, unsafe configs, taint reachability | Bandit/Semgrep signals, entry-point context | `SecurityFinding[]` with CWE/OWASP | Never suppress high-confidence deterministic SAST signals on LLM error |
| **4. Performance Analyst** | Algorithmic complexity, N+1 queries, blocking async calls, allocations | Loop/call-graph AST + ORM context | `PerfFinding[]` (static estimate) | Skipped automatically on non-runtime/docs-only diffs |
| **5. Test Analyst** | Identifies untested branches; writes minimal `pytest` reproduction & regression tests | Findings + target function + existing test style | `GeneratedTest[]` | If test fails syntax check, retry once; else mark `manual_test_needed` |
| **6. Architecture Analyst** | Cross-file breaking changes, circular imports, coupling, impact summary | Dependency graph + changed public interfaces | `ImpactReport` | Falls back to deterministic impacted-file list |
| **7. Verification Agent** | Adversarial gatekeeper: challenges every candidate finding against evidence, deduplicates, checks patch safety | All candidate findings + static evidence + sandbox logs | `VerifiedFinding[]` | Deterministic schema + evidence rule checker runs even if LLM verifier fails |
| **8. Report Agent** | Synthesizes PR summary, prioritized action list, and executive walkthrough | `VerifiedFinding[]` + `ImpactReport` | Structured Markdown + JSON report | Deterministic template fallback renders raw findings cleanly |

### 7.3 Cost Optimization Controls
- **Deterministic Pre-Filtering:** Skip LLM calls completely on lockfiles, generated assets, migrations, or formatting-only diffs.
- **Tiered Model Routing:** Route summarization/report formatting to a fast, low-cost model tier; reserve high-reasoning models for complex multi-file bug/security investigation and patch generation.
- **Hard Token Caps:** Enforce per-file and per-PR context budgets (e.g., max 40k input tokens per standard PR) with deterministic hunk prioritization.
- **Content-Hash Caching:** Cache static and AI analysis results by `(file_sha, rule_set_hash, prompt_version)` in Redis so unchanged files in follow-up commits are never re-billed.

## 8. Security Architecture

| Security Domain | Concrete Control & Implementation |
| :--- | :--- |
| **Authentication & RBAC** | OAuth 2.0 / OIDC (GitHub/Google/SSO), short-lived JWT access tokens + rotating HTTP-only refresh cookies, 5-tier RBAC (`owner`, `admin`, `reviewer`, `member`, `viewer`) enforced at every FastAPI dependency. |
| **Organization Isolation** | Mandatory `organization_id` on all tenant tables + PostgreSQL Row-Level Security (RLS) policies + per-org object-storage key prefixes. |
| **Encryption & Secrets** | TLS 1.3 in transit; AES-256 encryption at rest for DB volumes and object storage; KMS/Vault-backed secrets management; zero hardcoded keys. |
| **Pre-LLM Secret Redaction** | Deterministic scanner (regex + Shannon entropy) strips API keys, tokens, private keys, and connection strings from code snippets before they ever leave the backend to an LLM provider. |
| **Webhook Security** | Constant-time HMAC-SHA256 signature verification (`X-Hub-Signature-256`) + Redis delivery-ID replay cache (TTL 24h) + strict minimum GitHub App scopes. |
| **Prompt-Injection Defense** | All repository code, comments, READMEs, and PR descriptions are treated as **untrusted data**, wrapped in strict XML/nonce data delimiters, stripped of control instructions, and prevented from triggering any tool or repository mutation without deterministic validation. |
| **Isolated Code Execution** | Ephemeral containers (`--network=none`, `--read-only`, `--cap-drop=ALL`, non-root UID, `--cpus=1`, `--memory=256m`, `--pids-limit=64`, 15s hard timeout, tmpfs scratch space, zero production env vars/secrets, immediate destroy after run). Upgrade runtime to gVisor (`runsc`) or Firecracker microVMs before multi-tenant cloud launch. |
| **Human-in-the-Loop Governance** | Suggested patches are stored as proposals only; applying any fix requires explicit developer approval, logged in `audit_logs`. |

## 9. UI/UX Page Specifications

**Design Language:** Dark developer-first interface (`#080C14` canvas, `#0E1525` surfaces, `#1E2A45` subtle borders), restrained blue primary accent (`#3B82F6`), semantic severity badges (Critical: Rose, High: Coral/Red, Medium: Amber, Low: Slate-Blue, Info: Gray), distinct verification pills (`DETECTED` → `FIX-VERIFIED`), `Inter` UI typography + `JetBrains Mono` code typography, and subtle motion cues for pipeline progression and diff transitions.

| Page | Primary Purpose | Core UI Components & Interactions |
| :--- | :--- | :--- |
| **1. Overview Dashboard** | Instant engineering health pulse | KPI strip (Reviews Completed, Findings Detected, Verified Fixes, Open High-Risk Issues), recent reviews feed, severity distribution chart, quality trend line |
| **2. Repository Management** | Connect, upload, and configure projects | Python archive upload dropzone (MVP), GitHub repo connector (Phase 4), language badges, scan trigger, per-repo status |
| **3. Pull-Request Reviews** | Line-by-line code review workspace | Split/unified diff viewer, inline finding annotations, interactive filters (severity, category, verification state), PR summary drawer |
| **4. Detailed Findings** | Deep forensic view of a single issue | Three-axis header (Severity + Confidence + Verification State), evidence checklist, impact callout, before/after diff, feedback/dismissal actions |
| **5. Security Center** | AppSec triage and posture hub | OWASP Top 10 / CWE grouping, confirmed vs. potential filter, hardcoded secrets log, vulnerable dependency (CVE) table |
| **6. AI Developer Assistant** | Contextual code Q&A | Split chat + live file viewer; clickable file/line citations that jump directly to referenced code; quick prompts ("Explain bug", "Edge cases") |
| **7. Code Execution Visualizer** | Engine 11 interactive diagrams | Animated call graphs, control-flow/branch diagrams, Failure Path vs. Verified Path toggle, clickable node inspector with downstream impact |
| **8. Test & Fix Verification** | Patch validation workbench | Generated `pytest` editor/viewer, isolated sandbox execution console, before/after test comparison, explicit "Approve Patch" control |
| **9. Custom Review Rules** | Policy and quality-gate management | Rule builder (Semgrep YAML, natural-language repo guidelines, PR pass/fail thresholds), toggleable repo learnings list |
| **10. Analytics** | Org & repo engineering intelligence | Turnaround time, fix acceptance rate, fix verification rate, recurring issue categories, test coverage trend charts |
| **11. Organization Settings** | Multi-tenant governance | Member invites & RBAC roles, SSO/OAuth config, data retention & `pgvector` opt-in toggles, LLM provider routing, audit log viewer |
| **12. User Settings** | Personal developer preferences | Profile, personal API tokens, notification channels (email/Slack), theme/editor preferences |

## 10. Development Roadmap & Optimal MVP Scope

### 10.1 Best MVP Scope (Phase 1)
To prove real value fast without drowning in distributed systems complexity, the **Phase 1 MVP** is strictly scoped to:
- **Included:** Local Docker Compose stack (Next.js + FastAPI + PostgreSQL + Redis/Celery), user auth, Python `.zip`/file project upload, Python `ast` structural parsing, Ruff + Bandit static/security checks, single-LLM structured reasoning (Bug + Security + Explanations + Suggested Diff + basic `pytest` candidate), Finding JSON validation, interactive Findings Dashboard, and Markdown/JSON report export.
- **Explicitly Deferred from MVP:** Live GitHub/GitLab webhooks, C++/Java/JS/TS parsers, multi-tenant Firecracker sandboxes, `pgvector` semantic indexing, Engine 04 (AI-code pattern analysis), and enterprise SSO/org analytics.

### 10.2 Five-Phase Implementation Roadmap
| Phase | Milestone Goal | Core Deliverables | Exit Criteria |
| :--- | :--- | :--- | :--- |
| **Phase 1: Python MVP** | Working local end-to-end Python analyzer | FastAPI + Postgres + Next.js shell, Python upload, AST + Ruff + Bandit, single-model AI explainer, structured findings dashboard, report export | Upload a sample Python project and receive accurate, evidence-backed findings + exportable report in < 30s |
| **Phase 2: Intelligent Review** | Multi-file understanding & precision engine | Tree-sitter integration, cross-file dependency graph, Semgrep + `pip-audit`, 8-agent logical pipeline, deduplication, three-axis scoring | Precision ≥ 75% on curated Python bug/security benchmark with zero duplicate noise across engines |
| **Phase 3: Verification & Visuals** | Proof-driven fixes & visual execution | Isolated Docker sandbox runner (`network=none`), automated `pytest` reproduction & patch verification (`FIX-VERIFIED`), Engine 11 Execution Visualizer, AI Developer Assistant | Sandbox reliably reproduces seeded bugs, verifies valid patches, and rejects regressive patches |
| **Phase 4: GitHub & CI/CD** | Real-world developer workflow automation | GitHub App OAuth/webhooks, incremental PR diff reviews, inline comments, CI quality gates (GitHub Actions), custom rules, dismissal-driven repo learnings, C++ parser expansion | Automated PR review posts inline comments + status check on a live GitHub repo within 90s p95 |
| **Phase 5: Advanced Intelligence** | Enterprise scale & multi-language maturity | Java/JS/TS parsers, Performance & AI-Code Pattern (Engine 04) modules, GitLab/Bitbucket/ADO + Jira/Slack/IDE plugins, gVisor/Firecracker production sandboxes, Org Analytics | Multi-org RLS audit passes, benchmark suite green across 5 languages, production security sign-off |

## 11. Testing & Benchmarking Strategy

Sentinel AI will never claim accuracy metrics without reproducible benchmark evidence.

### 11.1 Core Evaluation Metrics
| Metric | Formula / Definition | Target Baseline (Phase 2→4) |
| :--- | :--- | :--- |
| **Precision** | $\text{TP} / (\text{TP} + \text{FP})$ — share of reported findings that are genuine | ≥ 75% (MVP), ≥ 85% (Production) |
| **Recall** | $\text{TP} / (\text{TP} + \text{FN})$ — share of seeded/known defects detected | ≥ 70% on curated Python suites |
| **F1 Score** | Harmonic mean of Precision and Recall | Tracked per engine and language |
| **False Positive Rate (FPR)** | Share of clean/benign code hunks flagged erroneously | < 15% (strictly minimized) |
| **Fix Acceptance Rate** | Share of suggested patches approved by developers | Tracked via `feedback` telemetry |
| **Fix Success Rate** | Share of generated patches passing sandbox + regression tests | ≥ 65% on reproducible bugs |
| **Review Latency (p50 / p95)** | End-to-end time from trigger to published report | < 30s p50 / < 90s p95 |
| **Cost Per Review** | Combined LLM token cost + worker compute per review | Target < \$0.08/PR (standard diff) |

### 11.2 Benchmark Suites & Engine 04 Separate Protocol
- **Deterministic & Bug/Security Suites:** Curated Python bug corpora (off-by-one, null deref, resource leaks), OWASP Benchmark / vulnerable test apps (e.g., intentionally vulnerable FastAPI/Flask fixtures), and real open-source PR regression snapshots.
- **Engine 04 (AI-Code Pattern Analysis) Protocol:** Evaluated separately on balanced human-written vs. LLM-generated code corpora across multiple style profiles, explicitly measuring both false positives (clean human boilerplate flagged as AI) and false negatives (edited AI code), and calibrating confidence thresholds so uncertain samples default to `Inconclusive`.

## 12. Project Folder Structure

```text
sentinel-ai/
├── frontend/
│   ├── app/                      # Next.js App Router pages (12 views)
│   ├── components/               # Reusable shadcn/ui, diff viewer, motion primitives
│   ├── dashboard/                # Analytics charts, KPI cards, severity filters
│   └── services/                 # Typed API client & SSE chat hooks
├── backend/
│   ├── api/                      # FastAPI routers, middleware, error handlers
│   ├── authentication/           # OAuth 2.0, JWT, RBAC dependencies
│   ├── repositories/             # Upload ingestion, repo metadata, Git sync
│   ├── reviews/                  # Orchestrator state machine & Celery tasks
│   ├── findings/                 # Finding schema, deduplication, evidence merge
│   ├── analytics/                # Org/repo aggregate queries
│   └── db/                       # SQLAlchemy models, Alembic migrations, RLS policies
├── engines/
│   ├── code_parser/              # Python AST & Tree-sitter wrappers
│   ├── bug_detection/            # Ruff runner + logic/edge-case analyzers
│   ├── security_analysis/        # Bandit, Semgrep, secret redactor, CVE audit
│   ├── performance/              # Complexity & N+1 static analyzers
│   ├── code_quality/             # Duplication, cyclomatic complexity, scoring
│   ├── ai_pattern_analysis/      # Experimental Engine 04 probabilistic analyzer
│   ├── testing/                  # Coverage parser & pytest generator
│   ├── verification/             # Isolated Docker/gVisor sandbox runner
│   └── code_visualization/       # Call graph, CFG, and failure-path serializer
├── ai/
│   ├── agents/                   # 8 logical agent definitions & schemas
│   ├── prompts/                  # Versioned, injection-hardened prompt templates
│   ├── retrieval/                # AST context slicer & opt-in pgvector client
│   └── model_router/             # Modular LLM provider abstraction & token tracker
├── integrations/
│   ├── github/                   # GitHub App auth, webhooks, PR comment publisher
│   ├── gitlab/                   # Phase 5 GitLab adapter
│   └── cicd/                     # GitHub Actions / CLI quality-gate runner
├── infrastructure/
│   ├── docker/                   # API, Worker, Frontend, and Sandbox Dockerfiles
│   └── database/                 # Init scripts & pgvector/RLS setup
├── tests/
│   ├── unit/                     # Per-module pytest & Jest suites
│   ├── integration/              # End-to-end API + Postgres + Celery tests
│   └── benchmarks/               # Curated bug/security evaluation fixtures
├── docs/                         # PRD, architecture, API & runbooks
├── docker-compose.yml
├── .env.example
└── README.md
```

## 13. Detailed Implementation Task Breakdown, Risks & Unknowns

### 13.1 Phased Engineering Task Breakdown
| ID | Phase | Module / Work Package | Key Deliverables | Depends On |
| :--- | :--- | :--- | :--- | :--- |
| **T-01** | P1 | Repo & Infrastructure Bootstrap | Monorepo layout, `docker-compose.yml` (Postgres, Redis, FastAPI, Next.js), `.env.example`, CI lint/test workflow | — |
| **T-02** | P1 | Database Schema & Auth Core | SQLAlchemy models for all 16 tables, Alembic initial migration, JWT/OAuth skeleton, org RBAC middleware | T-01 |
| **T-03** | P1 | Python Project Upload & Storage | Archive upload endpoint, zip-slip/size validation, isolated temp extraction, file manifest builder | T-02 |
| **T-04** | P1 | Python AST + Static Analysis Engine | Python `ast` symbol/line parser + Ruff & Bandit subprocess runners normalized to `RawSignal` | T-03 |
| **T-05** | P1 | LLM Router & MVP Reasoning Layer | Modular LLM adapter, secret redactor, Pydantic Finding JSON validator, Bug/Security explainer + patch/test generator | T-04 |
| **T-06** | P1 | Async Review Pipeline (Celery) | Celery worker task chaining `T-03 → T-04 → T-05`, review status polling API, JSON/Markdown exporter | T-02, T-05 |
| **T-07** | P1 | MVP Dark Dashboard (Next.js) | Upload UI, animated Review Pipeline status, Findings list/detail view with diff & evidence panel | T-06 |
| **T-08** | P2 | Multi-File Graph & Tree-sitter | Tree-sitter parser, cross-file import/call graph (Engine 07), targeted context slicer | T-04 |
| **T-09** | P2 | Semgrep, CVE Audit & Deduplication | Semgrep + `pip-audit` integration, fingerprint deduplicator, evidence merger, three-axis scorer | T-08 |
| **T-10** | P2 | 8-Agent Orchestrator & Cost Controls | Coordinator DAG, specialist role prompts, Verification Agent gatekeeper, Redis hash caching | T-05, T-09 |
| **T-11** | P3 | Isolated Sandbox Verification Runner | Hardened Docker runner (`network=none`, CPU/RAM/time caps), before/after `pytest` execution, `FIX-VERIFIED` promotion | T-10 |
| **T-12** | P3 | Execution Visualizer & AI Assistant | Engine 11 CFG/call-graph JSON API + animated React Flow UI; Engine 09 cited SSE chat | T-08, T-11 |
| **T-13** | P4 | GitHub App & CI Quality Gates | Signed webhooks, replay guard, incremental PR diff fetcher, idempotent inline comments, GitHub Action | T-11 |
| **T-14** | P4 | Custom Rules, Learnings & Analytics | Rule CRUD, dismissal-to-learning flow (`pgvector` opt-in), Engine 12 org/repo dashboard | T-13 |
| **T-15** | P5 | Multi-Language, Engine 04 & Enterprise | C++/Java/JS/TS analyzers, experimental Engine 04 with uncertainty UI, gVisor/Firecracker migration, benchmark audit | T-14 |

### 13.2 Key Technical Risks, Unknowns & Mitigations
| Risk / Unknown | Severity | Concrete Impact | Mitigation Strategy |
| :--- | :--- | :--- | :--- |
| **Untrusted Code Escape in Sandbox** | Critical | Malicious PR executes arbitrary code during `pytest` verification | Enforce `--network=none`, read-only FS, non-root, seccomp, strict CPU/RAM/PID/time caps locally; require gVisor or Firecracker microVMs before multi-tenant cloud deployment |
| **High False-Positive Noise** | High | Engineers ignore or uninstall Sentinel AI within a week | Ground findings in deterministic signals, run adversarial Verification Agent pass, deduplicate aggressively, and tune via Phase 2 benchmark suite |
| **Prompt Injection via Repo Content** | High | Malicious comments/READMEs hijack AI review to suppress vulnerabilities | Strict data/instruction delimiting, deterministic SAST findings protected from LLM suppression, zero autonomous repo mutations |
| **Sandbox Dependency Resolution** | Medium | Uploaded repos need third-party PyPI packages to run `pytest` inside a network-isolated container | Pre-warmed base Python images for common stacks + optional lockfile wheel-cache build step in a separate restricted build stage; gracefully fall back to `EVIDENCE-SUPPORTED` when deps are unavailable |
| **LLM Cost & Latency Spikes on Large PRs** | Medium | 100+ file PRs exceed token budgets or time out | Deterministic file prioritization, hunk-only context slicing, tiered model routing, content-hash caching, and hard per-PR token caps |
| **Engine 04 Misuse (AI Detection)** | Medium | Organizations wrongly accuse developers of misconduct using probabilistic scores | Mandatory uncertainty bands, alternative explanations, explicit non-proof UI disclaimer, and separate opt-in toggle |
