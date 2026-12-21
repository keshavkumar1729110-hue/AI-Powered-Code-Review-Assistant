# Sentinel AI — Production Database Migration & Rollback Procedures

**Database Engine:** PostgreSQL 16 + `pgcrypto` + `pgvector`  
**Migration Tool:** Alembic (`alembic.ini`, `backend/db/migrations/`)  
**Current Schema Head:** `0002_harden_rls_policies` (revises `0001_initial_schema`)

---

## 1. Role Separation Principle

- **Migrations (`migrate` job):** Connects using `MIGRATION_DATABASE_URL` (`sentinel_migrator`, schema/table owner). Never shared with runtime `api` or `worker`.
- **Application Runtime (`api`, `worker`):** Connects using `DATABASE_URL` (`sentinel_app` with `NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`), ensuring `ENABLE` and `FORCE ROW LEVEL SECURITY` on all 14 tenant tables cannot be bypassed.

---

## 2. Pre-Migration Safety Gate (Mandatory)

1. **Check current Alembic revision:**
   ```bash
   docker compose -f docker-compose.prod.yml run --rm migrate alembic current
   ```
2. **Inspect pending SQL before applying (dry-run offline SQL generation):**
   ```bash
   docker compose -f docker-compose.prod.yml run --rm migrate alembic upgrade head --sql
   ```
3. **Create a verified pre-migration logical backup (non-destructive):**
   ```bash
   ./infrastructure/backup/backup_postgres.sh
   ```
   Confirm `pg_restore --list` succeeds and SHA-256 checksum is recorded before continuing.
4. **Verify lock safety:** Ensure DDL changes set `lock_timeout = '5s'` and `statement_timeout = '30s'` (configured in `postgresql.prod.conf`). Avoid long-running table rewrites without expand-and-contract phasing.

---

## 3. Forward Migration Procedure

1. Run the one-shot `migrate` container **before** rolling out new `api` or `worker` replicas:
   ```bash
   docker compose -f docker-compose.prod.yml run --rm migrate alembic upgrade head
   ```
2. Verify single head state and RLS enforcement:
   ```bash
   docker compose -f docker-compose.prod.yml run --rm migrate alembic current
   psql -h "$PG_HOST" -U "$POSTGRES_MIGRATOR_USER" -d sentinel_ai_prod -c \
     "SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'sentinel_app';"
   ```
3. Confirm `sentinel_app` reports `rolsuper = f` and `rolbypassrls = f`.

---

## 4. Rollback Procedures

### Scenario A: Backward-Compatible Migration (Application Rollback Only)
If the new schema revision is backward-compatible with `<PREVIOUS_TAG>`:
1. Stop new task intake on `worker` (`celery control cancel_consumer`) and drain in-flight jobs.
2. Roll back `api`, `worker`, and `frontend` containers to `<PREVIOUS_TAG>`.
3. Leave the database at the current revision; verify `/api/v1/health` and core flows.

### Scenario B: Schema Downgrade Required (No Destructive Data Loss)
1. Drain `api` traffic (edge maintenance response) and gracefully stop `worker` and `api`.
2. Verify target revision and execute Alembic downgrade (roundtrip tested via `tests/unit/test_migration_consistency.py`):
   ```bash
   docker compose -f docker-compose.prod.yml run --rm migrate alembic downgrade <PREVIOUS_REV>
   ```
3. Re-deploy `<PREVIOUS_TAG>` containers and verify `alembic current` + `/api/v1/health`.

### Scenario C: Data Mutation / Failed Migration Recovery (Snapshot Restore)
1. Keep `api` and `worker` stopped so no concurrent writes occur.
2. Restore the verified pre-migration dump into a **staging/verification DB first** if time permits, or execute controlled restore via:
   ```bash
   CONFIRM_LIVE_RESTORE=YES TARGET_DB=sentinel_ai_prod \
     ./infrastructure/backup/restore_postgres.sh /var/backups/sentinel/postgres/sentinel_prod_<TIMESTAMP>.dump
   ```
3. For mid-window point recovery, use managed PostgreSQL PITR / WAL replay to the exact timestamp before the failed migration.
4. Re-verify `sentinel_app` privileges (`rolsuper = f`, `rolbypassrls = f`) and `FORCE ROW LEVEL SECURITY` on all 14 tenant tables.
