# Sentinel AI — Agensi.io Agent Skill Package

This package wraps the existing **Sentinel AI (AI-Powered Code Review Assistant)** FastAPI backend as an open-standard `SKILL.md` package ready for manual review and submission on [Agensi.io](https://www.agensi.io).

- **Source Repository:** https://github.com/keshavkumar1729110-hue/AI-Powered-Code-Review-Assistant
- **Frontend:** https://sentinel-ai-web-2z8x.onrender.com
- **Backend API:** https://sentinel-ai-api-fkwf.onrender.com
- **Interactive OpenAPI Docs:** https://sentinel-ai-api-fkwf.onrender.com/docs

> **No breaking API changes were made.** This package targets the existing production FastAPI contract verbatim (39 paths / 43 operations, verified 1:1 against both source and live `/openapi.json`). Optional non-breaking local auth and rate-limit hardening is tracked in [references/backend-audit.md](references/backend-audit.md) (pending Render deploy).

## Package Structure

```text
agensi-sentinel-ai-skill/
├── SKILL.md                           # Required Agensi/Agent Skills metadata + agent instructions
├── README.md                          # Package overview, setup, limitations, submission checklist
├── LICENSE                            # Apache License 2.0
├── references/
│   ├── api-integration.md             # Auth lifecycle, envelope validation, polling, security rules
│   ├── endpoints-and-schemas.md       # Complete catalog of all 43 API operations & enums
│   └── backend-audit.md               # Phase 1 backend audit & recommended future improvements
├── scripts/
│   └── sentinel_client.py             # Stdlib-only Python CLI helper (no hardcoded secrets)
├── examples/
│   └── usage-examples.md              # Step-by-step CLI, curl, PowerShell & agent prompt examples
└── assets/
    ├── listing-metadata.md            # Draft copy for Agensi.io creator submission form
    └── sentinel-ai-logo-512.png       # 512×512 PNG logo generated from frontend brand mark
```

## Quick Start

### 1. Verify Python

Requires **Python 3.10+** (standard library only — no `pip install` needed).

### 2. Configure Environment Variables

Never hardcode secrets. Export runtime variables in your shell or agent runner:

```bash
export SENTINEL_BASE_URL="https://sentinel-ai-api-fkwf.onrender.com"
export SENTINEL_ACCESS_TOKEN="<short-lived-jwt-access-token>"
# Optional:
export SENTINEL_ORGANIZATION_ID="<org-uuid>"
```

On Windows PowerShell:

```powershell
$env:SENTINEL_BASE_URL = "https://sentinel-ai-api-fkwf.onrender.com"
$env:SENTINEL_ACCESS_TOKEN = "<short-lived-jwt-access-token>"
```

### 3. Smoke Test (Read-Only)

```bash
python scripts/sentinel_client.py health
```

### 4. Submit Code for Review

```bash
python scripts/sentinel_client.py review path/to/file.py --project-name my-service
```

See [examples/usage-examples.md](examples/usage-examples.md) for full workflows (single file, directory, ZIP, Markdown export, and grounded finding Q&A).

## Known Limitations (From Phase 1 Audit)

1. **Python only:** `POST /api/v1/reviews` requires at least one `.py` file (uploads without Python files return `400`).
2. **JWT Bearer auth only:** No static API keys / Personal Access Tokens exist yet. Access tokens expire after 30 minutes; refresh tokens expire after 7 days and rotate single-use.
3. **Render free tier constraints:**
   - Spins down after 15 minutes idle (first call may take 30–60s).
   - `MAX_UPLOAD_MB=10` (vs `50` MB default in local `config.py`).
   - Ephemeral `/tmp/sentinel-storage` (source snapshots lost on restart/redeploy; DB rows remain until Render's 30-day free Postgres expiry).
   - Redis/Celery are omitted (`GET /api/v1/health/ready` returns `503`; use `GET /api/v1/health`).
   - Isolated Docker sandbox is unavailable (`available: false`, `isolation_mode: "fail-closed"`).
4. **Untyped OpenAPI 2xx schemas:** All 43 operations return `{}` for 2xx response schemas in `/openapi.json` because FastAPI routes return `success_response(...)` dicts without `response_model`. Response structures are documented from source in [references/endpoints-and-schemas.md](references/endpoints-and-schemas.md).
5. **License:** Licensed under **Apache-2.0** (see `LICENSE`).

## Agensi.io Manual Submission Checklist

- [x] Review [SKILL.md](SKILL.md) and confirm `name` (`agensi-sentinel-ai-skill`) matches the root folder name.
- [x] Add `LICENSE` (**Apache-2.0**) and `license: Apache-2.0` frontmatter in `SKILL.md`.
- [x] Prepare a **512×512 square logo** PNG for the Agensi listing (`assets/sentinel-ai-logo-512.png`).
- [ ] Verify the live backend is awake (`python scripts/sentinel_client.py health`) and decide whether buyers bring their own Sentinel AI account or self-host (see [references/backend-audit.md](references/backend-audit.md) for service-account / API-key recommendations).
- [ ] Enable Creator Mode on Agensi.io (**Dashboard → Settings → Creator Mode**).
- [ ] Upload `agensi-sentinel-ai-skill.zip` at `https://agensi.io/dashboard/submit` and copy listing copy from [assets/listing-metadata.md](assets/listing-metadata.md).
- [ ] Do **not** upload `.env`, credentials, or private source code in the ZIP.
