# Sentinel AI Skill — Usage Examples

All examples use environment variables for credentials and never hardcode tokens or passwords.

## 1. Setup Environment Variables

### macOS / Linux (bash/zsh)

```bash
export SENTINEL_BASE_URL="https://sentinel-ai-api-fkwf.onrender.com"
export SENTINEL_ACCESS_TOKEN="<your-jwt-access-token>"
# Optional:
export SENTINEL_ORGANIZATION_ID="<your-org-uuid>"
```

### Windows PowerShell

```powershell
$env:SENTINEL_BASE_URL = "https://sentinel-ai-api-fkwf.onrender.com"
$env:SENTINEL_ACCESS_TOKEN = "<your-jwt-access-token>"
```

## 2. Check Backend Liveness (Read-Only, No Auth)

```bash
python scripts/sentinel_client.py health
python scripts/sentinel_client.py sandbox
# Optional authenticated check (never prints your token):
python scripts/sentinel_client.py whoami
```

Expected liveness output on Render free tier:
- `data.status`: `"ok"`
- `data.database`: `"connected"`
- `data.redis`: `"unavailable"` (expected on free tier)
- `data.sandbox.available`: `false` (`isolation_mode: "fail-closed"`)

## 3. Submit a Python File or Project Using `scripts/sentinel_client.py`

### Single file (human-readable summary)

```bash
python scripts/sentinel_client.py review path/to/app.py --project-name billing-service
```

### Entire directory (auto-zipped safely, JSON output)

Excludes `.env`, `.env.*`, `.git`, `.venv`, `venv`, `__pycache__`, `node_modules`, `.pem`, and `.key` automatically:

```bash
python scripts/sentinel_client.py review ./src --project-name billing-service --format json --poll-timeout 180
```

### Filter findings from a completed review

```bash
python scripts/sentinel_client.py get-review <review_uuid> --severity high
```

### Inspect one finding with full evidence & suggested fixes

```bash
python scripts/sentinel_client.py finding <finding_uuid>
```

### Export Markdown report

```bash
python scripts/sentinel_client.py export <review_uuid> --format markdown > review-report.md
```

### Ask the grounded assistant to explain an issue

```bash
python scripts/sentinel_client.py ask <review_uuid> "Explain why the highest-severity issue is dangerous and how to fix it."
```

## 4. Raw `curl` Workflow (Without Python Helper)

### Step A: Health check

```bash
curl -sS https://sentinel-ai-api-fkwf.onrender.com/api/v1/health
```

### Step B: Login (obtain short-lived JWT — 30 min TTL)

Use stdin/read so the password is not saved in shell history:

```bash
read -r -p "Email: " SENTINEL_EMAIL
read -r -s -p "Password: " SENTINEL_PASSWORD; echo
curl -sS -X POST https://sentinel-ai-api-fkwf.onrender.com/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"${SENTINEL_EMAIL}\",\"password\":\"${SENTINEL_PASSWORD}\"}"
```

Export `data.access_token` as `SENTINEL_ACCESS_TOKEN`.

### Step C: Upload Python code (`202 Accepted`)

```bash
curl -sS -X POST https://sentinel-ai-api-fkwf.onrender.com/api/v1/reviews \
  -H "Authorization: Bearer ${SENTINEL_ACCESS_TOKEN}" \
  -F "project_name=my-python-app" \
  -F "files=@path/to/app.py"
```

### Step D: Poll until `status` is `"completed"` or `"failed"`

```bash
curl -sS "https://sentinel-ai-api-fkwf.onrender.com/api/v1/reviews/<review_uuid>" \
  -H "Authorization: Bearer ${SENTINEL_ACCESS_TOKEN}"
```

### Step E: Export Markdown report

```bash
curl -sS "https://sentinel-ai-api-fkwf.onrender.com/api/v1/reviews/<review_uuid>/export?format=markdown" \
  -H "Authorization: Bearer ${SENTINEL_ACCESS_TOKEN}"
```

## 5. Refreshing an Expired Token (Single-Use Rotation)

When you receive `401` with `error.message = "Token has expired."`:

```bash
curl -sS -X POST https://sentinel-ai-api-fkwf.onrender.com/api/v1/auth/refresh \
  -H "Content-Type: application/json" \
  -d "{\"refresh_token\":\"${SENTINEL_REFRESH_TOKEN}\"}"
```

Save **both** the new `data.access_token` and new `data.refresh_token` — the previous refresh token is revoked immediately.

## 6. Example End-User Prompts That Activate This Skill

- *"Review `src/auth.py` with Sentinel AI for bugs and security vulnerabilities."*
- *"Upload my Python project folder to Sentinel AI and return a prioritized Markdown report with line numbers and CWE mappings."*
- *"Check finding `<uuid>` in Sentinel AI and explain the evidence and suggested patch."*
- *"Export the latest Sentinel AI review `<uuid>` as Markdown."*
