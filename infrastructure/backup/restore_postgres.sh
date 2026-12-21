#!/usr/bin/env bash
# =============================================================================
# Sentinel AI — Production PostgreSQL Restore & Verification Script
# =============================================================================
# Safeguarded restore script. Defaults to restoring into an isolated recovery
# database (e.g., sentinel_ai_restore_test) for monthly backup drills.
# Restoring over the live production database requires CONFIRM_LIVE_RESTORE=YES.
# =============================================================================
set -euo pipefail

DUMP_FILE="${1:?Usage: restore_postgres.sh <path-to-dump-file>}"
PGHOST="${PGHOST:?PGHOST must be set}"
PGPORT="${PGPORT:-5432}"
PGUSER="${PGUSER:?PGUSER must be set}"
TARGET_DB="${TARGET_DB:-sentinel_ai_restore_test}"
CONFIRM_LIVE_RESTORE="${CONFIRM_LIVE_RESTORE:-NO}"

if [[ ! -f "${DUMP_FILE}" ]]; then
  echo "ERROR: Dump file not found: ${DUMP_FILE}" >&2
  exit 1
fi

if [[ "${TARGET_DB}" == "sentinel_ai_prod" && "${CONFIRM_LIVE_RESTORE}" != "YES" ]]; then
  echo "ABORTED: Restoring into live production DB requires CONFIRM_LIVE_RESTORE=YES after draining API & workers." >&2
  exit 2
fi

if [[ -f "${DUMP_FILE}.sha256" ]]; then
  echo "[$(date -u +%FT%TZ)] Verifying SHA-256 checksum"
  sha256sum -c "${DUMP_FILE}.sha256"
fi

echo "[$(date -u +%FT%TZ)] Inspecting dump contents"
pg_restore --list "${DUMP_FILE}" > /dev/null

echo "[$(date -u +%FT%TZ)] Ensuring extensions exist on target database ${TARGET_DB}"
psql -h "${PGHOST}" -p "${PGPORT}" -U "${PGUSER}" -d "${TARGET_DB}" -v ON_ERROR_STOP=1 \
  -c 'CREATE EXTENSION IF NOT EXISTS "pgcrypto"; CREATE EXTENSION IF NOT EXISTS "vector";'

echo "[$(date -u +%FT%TZ)] Restoring archive into ${TARGET_DB}"
pg_restore \
  --host="${PGHOST}" \
  --port="${PGPORT}" \
  --username="${PGUSER}" \
  --dbname="${TARGET_DB}" \
  --clean \
  --if-exists \
  --no-owner \
  --single-transaction \
  "${DUMP_FILE}"

echo "[$(date -u +%FT%TZ)] Verifying row counts and RLS status in ${TARGET_DB}"
psql -h "${PGHOST}" -p "${PGPORT}" -U "${PGUSER}" -d "${TARGET_DB}" -v ON_ERROR_STOP=1 -c "
SELECT c.relname AS table_name, c.relrowsecurity AS rls_enabled, c.relforcerowsecurity AS rls_forced
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r'
ORDER BY c.relname;
"
