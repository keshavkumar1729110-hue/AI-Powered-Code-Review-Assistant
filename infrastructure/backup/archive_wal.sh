#!/usr/bin/env bash
# =============================================================================
# Sentinel AI — PostgreSQL Continuous WAL Archive Command
# =============================================================================
# Referenced by postgresql.prod.conf:
#   archive_command = '/usr/local/bin/archive_wal.sh %p %f'
#
# Archives completed WAL segments atomically to WAL_ARCHIVE_DIR and optionally
# replicates them to encrypted object storage (BACKUP_S3_BUCKET).
# =============================================================================
set -euo pipefail

WAL_PATH="${1:?Usage: archive_wal.sh <wal-source-path> <wal-file-name>}"
WAL_FILE="${2:?Usage: archive_wal.sh <wal-source-path> <wal-file-name>}"

WAL_ARCHIVE_DIR="${WAL_ARCHIVE_DIR:-/var/lib/postgresql/wal_archive}"
BACKUP_S3_BUCKET="${BACKUP_S3_BUCKET:-}"

if [[ ! -f "${WAL_PATH}" ]]; then
  echo "ERROR: WAL source file does not exist: ${WAL_PATH}" >&2
  exit 1
fi

if [[ "${WAL_FILE}" == *"/"* || "${WAL_FILE}" == *".."* ]]; then
  echo "ERROR: Invalid WAL filename: ${WAL_FILE}" >&2
  exit 1
fi

mkdir -p "${WAL_ARCHIVE_DIR}"
DEST_PATH="${WAL_ARCHIVE_DIR}/${WAL_FILE}"

# PostgreSQL archive_command must not overwrite an existing archived WAL segment.
if [[ -e "${DEST_PATH}" ]]; then
  if cmp -s "${WAL_PATH}" "${DEST_PATH}"; then
    exit 0
  fi
  echo "ERROR: WAL archive collision with differing content: ${DEST_PATH}" >&2
  exit 1
fi

TMP_PATH="${DEST_PATH}.tmp.$$"
trap 'rm -f "${TMP_PATH}"' EXIT
cp "${WAL_PATH}" "${TMP_PATH}"
chmod 0600 "${TMP_PATH}"
mv -n "${TMP_PATH}" "${DEST_PATH}"

if [[ -n "${BACKUP_S3_BUCKET}" ]]; then
  if ! command -v aws >/dev/null 2>&1; then
    echo "ERROR: BACKUP_S3_BUCKET is configured but aws CLI is missing" >&2
    exit 1
  fi
  aws s3 cp "${DEST_PATH}" "${BACKUP_S3_BUCKET%/}/wal/${WAL_FILE}" --sse aws:kms --only-show-errors
fi
