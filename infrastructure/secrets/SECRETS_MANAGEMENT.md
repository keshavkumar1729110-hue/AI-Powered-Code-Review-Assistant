# Sentinel AI — Production Secrets Management Standard

**Scope:** Secret provisioning, isolation, injection, rotation, and validation for production deployments.  
**Status:** Prepared (documentation & validation procedure ready; external secret store not yet provisioned).

---

## 1. Strict Isolation & Zero-Credential Rules

1. **Complete Staging / Production Separation:** Staging and production MUST NEVER share `JWT_SECRET_KEY`, `POSTGRES_*_PASSWORD`, `REDIS_PASSWORD`, `LLM_API_KEY`, `GITHUB_WEBHOOK_SECRET`, `GITHUB_CLIENT_SECRET`, or `GITHUB_TOKEN`.
2. **No Credentials in Source Control or Container Images:**
   - Never commit `.env`, `.env.production`, `.pem`, `.key`, or credential JSON files.
   - Never bake runtime secrets into `Dockerfile` `ENV` or `ARG` instructions. Only non-secret public build variables (e.g., `NEXT_PUBLIC_API_URL`) may be passed as Docker build args.
3. **Fail-Closed Startup Validation:**
   - `backend/core/config.py` (`Settings.validate_production_security()`) enforces `DEBUG=false` and rejects placeholder markers (`dev-only-`, `replace-with-`, `change_me`, `changeme`, `insecure`) in `JWT_SECRET_KEY`, `DATABASE_URL`, `GITHUB_WEBHOOK_SECRET`, `GITHUB_CLIENT_SECRET`, `GITHUB_TOKEN`, and `LLM_API_KEY` when `ENVIRONMENT=production`.

---

## 2. Secret Inventory & Generation Standards

| Secret Name | Minimum Strength / Format | Owner Service(s) | Rotation Cadence |
| :--- | :--- | :--- | :--- |
| `JWT_SECRET_KEY` | >= 64 hex/base64url chars (256+ bits entropy, CSPRNG) | `api` | 90 days (or immediate on compromise; invalidates active sessions) |
| `POSTGRES_APP_PASSWORD` | >= 32 random URL-safe chars (no `@:/?#` if interpolated unencoded) | `postgres`, `api`, `worker` | 90 days via Secrets Manager dual-role or coordinated rotation |
| `POSTGRES_MIGRATOR_PASSWORD` | >= 32 random URL-safe chars | `postgres`, `migrate` | 90 days (stored only in CI/CD or privileged migration job scope) |
| `REDIS_PASSWORD` | >= 32 random URL-safe chars | `redis`, `api`, `worker` | 90 days |
| `LLM_API_KEY` | Provider-issued production API key (separate quota/project from staging) | `api`, `worker` | 90–180 days |
| `GITHUB_WEBHOOK_SECRET` | >= 32 random hex chars (`openssl rand -hex 32`) | `api`, GitHub App settings | 180 days |
| `GITHUB_CLIENT_SECRET` / `GITHUB_TOKEN` | GitHub App OAuth / installation credentials (least-privilege PR read/comment scope) | `api`, `worker` | Managed / 90 days |
| `BACKUP_ENCRYPTION_KMS_KEY_ID` | Cloud KMS CMK ARN or dedicated offline GPG public key | Backup runner only | Annual KMS key rotation |

> **Sandbox Isolation Rule:** `sentinel-sandbox` containers MUST NEVER receive any of the secrets above (`env_file` omitted; zero production environment variables).

---

## 3. Recommended Secret Injection Mechanisms (Choose One for Target Host)

### Option A: Cloud Secrets Manager (AWS Secrets Manager / GCP Secret Manager)
- Store secrets under `sentinel/prod/app`, `sentinel/prod/db`, `sentinel/prod/integrations`.
- Grant the `api` and `worker` IAM roles read-only `GetSecretValue` access to `sentinel/prod/app` and `sentinel/prod/integrations`.
- Restrict `sentinel/prod/db-migrator` strictly to the deployment/migration IAM role.
- Render runtime env into tmpfs (`/run/secrets/sentinel.env`, mode `0400`) at container entrypoint or inject via ECS/EKS Secret references.

### Option B: HashiCorp Vault / External Secrets Operator
- Mount KV v2 path `secret/data/sentinel/prod/*` with AppRole or Kubernetes Auth.
- Use separate Vault policies: `sentinel-prod-runtime` (excludes `migrator` DB credentials) and `sentinel-prod-migrate`.

### Option C: Docker Compose / Swarm Secrets (Single-Host Encrypted Secret Files)
- Store secret files outside the repository under `/etc/sentinel/prod/secrets/` with `chmod 0400` owned by root, mounted read-only as Docker secrets (`/run/secrets/*`), or fetched into an ephemeral `tmpfs` file on host boot.

---

## 4. Pre-Start Verification Command (Without Printing Secrets)

Run inside the target production environment prior to opening ingress:

```bash
python -c "from backend.core.config import get_settings; s = get_settings(); print({'environment': s.environment, 'debug': s.debug, 'rate_limit_enabled': s.rate_limit_enabled, 'cors_count': len(s.cors_origins_list)})"
```

Expected behavior:
- Exits `0` only if `Settings.validate_production_security()` passes.
- Prints only non-sensitive metadata (`environment`, `debug`, `rate_limit_enabled`, `cors_count`).
