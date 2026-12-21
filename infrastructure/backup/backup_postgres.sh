#!/usr/bin/env bash
# =============================================================================
# Sentinel AI — Production PostgreSQL Automated Backup Script
# =============================================================================
# Creates a custom-format pg_dump (-Fc), verifies archive integrity via
# pg_restore -l, optionally encrypts with GPG/KMS, uploads to object storage,
# and prunes local backups older than BACKUP_RETENTION_DAYS.
#
# Usage:
#   PGHOST=... PGUSER=sentinel_migrator PGDATABASE=sentinel_ai_prod \
#   BACKUP_DIR=/var/backups/sentinel/postgres \
#   ./infrastructure/backup/backup_postgres.sh
# =============================================================================
set -euo pipefail

PGHOST="${PGHOST:?PGHOST must be set}"
PGPORT="${PGPORT:-5432}"
PGUSER="${PGUSER:?PGUSER must be set}"
PGDATABASE="${PGDATABASE:-sentinel_ai_prod}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/sentinel/postgres}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
BACKUP_S3_BUCKET="${BACKUP_S3_BUCKET:-}"
GPG_RECIPIENT="${GPG_RECIPIENT:-}"

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP_FILE="${BACKUP_DIR}/sentinel_prod_${TIMESTAMP}.dump"
UPLOAD_TARGET="${DUMP_FILE}"

mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

echo "[$(date -u +%FT%TZ)] Starting PostgreSQL backup for ${PGDATABASE} on ${PGHOST}:${PGPORT}"
pg_dump \
  --host="${PGHOST}" \
  --port="${PGPORT}" \
  --username="${PGUSER}" \
  --dbname="${PGDATABASE}" \
  --format=custom \
  --compress=6 \
  --no-owner \
  --file="${DUMP_FILE}"

echo "[$(date -u +%FT%TZ)] Verifying archive table of contents (pg_restore -l)"
pg_restore --list "${DUMP_FILE}" > /dev/null
sha256sum "${DUMP_FILE}" > "${DUMP_FILE}.sha256"

if [[ -n "${GPG_RECIPIENT}" ]]; then
  echo "[$(date -u +%FT%TZ)] Encrypting backup archive for recipient ${GPG_RECIPIENT}"
  gpg --batch --yes --trust-model always --encrypt --recipient "${GPG_RECIPIENT}" "${DUMP_FILE}"
  rm -f "${DUMP_FILE}"
  UPLOAD_TARGET="${DUMP_FILE}.gpg"
  sha256sum "${UPLOAD_TARGET}" > "${UPLOAD_TARGET}.sha256"
fi

if [[ -n "${BACKUP_S3_BUCKET}" ]]; then
  echo "[$(date -u +%FT%TZ)] Uploading backup to ${BACKUP_S3_BUCKET}/postgres/"
  aws s3 cp "${UPLOAD_TARGET}" "${BACKUP_S3_BUCKET}/postgres/" --sse aws:kms
  aws s3 cp "${UPLOAD_TARGET}.sha256" "${BACKUP_S3_BUCKET}/postgres/" --sse aws:kms
fi

echo "[$(date -u +%FT%TZ)] Pruning local backups older than ${BACKUP_RETENTION_DAYS} days"
find "${BACKUP_DIR}" -type f \( -name "sentinel_prod_*.dump*" \) -mtime +"${BACKUP_RETENTION_DAYS}" -delete

echo "[$(date -u +%FT%TZ)] Backup completed successfully: ${UPLOAD_TARGET}"
