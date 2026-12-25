# Agensi.io Listing Metadata (Draft for Manual Submission)

Use this copy when uploading `agensi-sentinel-ai-skill.zip` at `https://agensi.io/dashboard/submit`.

- **Skill Identifier (`SKILL.md` `name`):** `agensi-sentinel-ai-skill`
- **Display Name:** Sentinel AI — Python Code Review Skill
- **One-Sentence Summary:** Submit Python code or ZIP archives to the Sentinel AI backend for asynchronous, evidence-backed bug, security, quality, and performance reviews.
- **Suggested Categories (choose up to 3 in Agensi UI):** Code Review, Security, Developer Tools
- **Logo:** Ready at `assets/sentinel-ai-logo-512.png` (**512×512 PNG** generated from `frontend/components/auth/sentinel-logo.tsx`).
- **License:** Apache-2.0 (see repository root `LICENSE` and `SKILL.md` frontmatter).
- **Source Repository:** https://github.com/keshavkumar1729110-hue/AI-Powered-Code-Review-Assistant
- **Live Web App:** https://sentinel-ai-web-2z8x.onrender.com
- **API Base URL:** https://sentinel-ai-api-fkwf.onrender.com

## What It Does (3–6 Action-Verb Bullets)

- Submits Python (`.py`) files, project directories, or `.zip` archives to the Sentinel AI FastAPI backend using secure Bearer JWT authentication.
- Runs AST, Tree-sitter, Ruff, Bandit SAST, secret-scanning (CWE-798 with redaction), cyclomatic complexity, and static performance checks through a multi-agent verification pipeline.
- Polls asynchronous review jobs until terminal status (`completed` or `failed`) and validates the API response envelope before reporting results.
- Explains detected bugs, CWE/OWASP-mapped vulnerabilities, architecture impact, and test gaps with exact file paths, line ranges, evidence snippets, and suggested fix diffs.
- Exports structured JSON or Markdown review reports and supports grounded Q&A via the Sentinel AI Developer Assistant endpoint.

## Detailed Description (Markdown)

Sentinel AI is an evidence-based Python code review and software intelligence platform built with FastAPI. This skill teaches AI agents how to integrate cleanly and securely with the real Sentinel AI REST API without inventing endpoints or fabricating findings.

### How It Works
1. Checks backend liveness (`GET /api/v1/health`).
2. Authenticates using environment-provided short-lived Bearer JWT tokens (`SENTINEL_ACCESS_TOKEN`).
3. Validates and uploads Python source files or safe ZIP archives (`POST /api/v1/reviews`, max 10 MB on hosted Render free tier).
4. Polls `GET /api/v1/reviews/{review_id}` until `status == "completed"`.
5. Returns verified findings with severity, confidence, verification status, evidence snippets, CWE/OWASP tags, and optional Markdown exports or grounded Q&A citations.

### Requirements & Known Limitations
- **Python projects only** (at least one `.py` file required per upload).
- **Bring your own Sentinel AI account** (JWT Bearer authentication; static API keys are not yet implemented in the backend).
- **Hosted Render free tier notes:** 10 MB max upload, 15-minute idle sleep (cold starts ~30–60s), ephemeral `/tmp` snapshot storage, Redis/Celery omitted (`/health/ready` returns `503`), and Docker sandbox execution disabled (`fail-closed`).
- Works with optional LLM enrichment when configured on the server; otherwise runs cleanly in `deterministic_fallback` mode using AST, Ruff, Bandit, secret scanner, complexity, and static performance analyzers.
