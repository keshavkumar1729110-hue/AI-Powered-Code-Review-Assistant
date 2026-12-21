#!/usr/bin/env bash
# =============================================================================
# Sentinel AI — Production Storage (/app/storage) Snapshot Backup Script
# =============================================================================
# Archives uploaded project snapshots & artifacts with checksums and optional
# KMS-encrypted S3 sync.
# =============================================================================
set -euo pipefail

STORAGE_SOURCE="${STORAGE_SOURCE:-/var/lib/sentinel/storage}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/sentinel/storage}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
BACKUP_S3_BUCKET="${BACKUP_S3_BUCKET:-}"

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
ARCHIVE_FILE="${BACKUP_DIR}/sentinel_storage_${TIMESTAMP}.tar.gz"

mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

echo "[$(date -u +%FT%TZ)] Archiving ${STORAGE_SOURCE} -> ${ARCHIVE_FILE}"
tar -czf "${ARCHIVE_FILE}" -C "${STORAGE_SOURCE}" .
sha256sum "${ARCHIVE_FILE}" > "${ARCHIVE_FILE}.sha256"

if [[ -n "${BACKUP_S3_BUCKET}" ]]; then
  echo "[$(date -u +%FT%TZ)] Syncing archive to ${BACKUP_S3_BUCKET}/storage/"
  aws s3 cp "${ARCHIVE_FILE}" "${BACKUP_S3_BUCKET}/storage/" --sse aws:kms
  aws s3 cp "${ARCHIVE_FILE}.sha256" "${BACKUP_S3_BUCKET}/storage/" --sse aws:kms
fi

find "${BACKUP_DIR}" -type f -name "sentinel_storage_*.tar.gz*" -mtime +"${BACKUP_RETENTION_DAYS}" -delete
echo "[$(date -u +%FT%TZ)] Storage backup complete: ${ARCHIVE_FILE}"
