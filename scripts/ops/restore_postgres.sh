#!/usr/bin/env bash
set -euo pipefail

# Safe PostgreSQL restore script targeting a DISPOSABLE database.
# Required env vars: BACKUP_FILE, TARGET_PGHOST, TARGET_PGPORT, TARGET_PGDATABASE, TARGET_PGUSER
# Optional env vars: CHECKSUM_FILE, ALLOW_PRODUCTION_RESTORE=1

: "${BACKUP_FILE:?BACKUP_FILE must be set}"
: "${TARGET_PGHOST:?TARGET_PGHOST must be set}"
: "${TARGET_PGPORT:?TARGET_PGPORT must be set}"
: "${TARGET_PGDATABASE:?TARGET_PGDATABASE must be set}"
: "${TARGET_PGUSER:?TARGET_PGUSER must be set}"

CHECKSUM_FILE="${CHECKSUM_FILE:-${BACKUP_FILE}.sha256}"
ALLOW_PRODUCTION_RESTORE="${ALLOW_PRODUCTION_RESTORE:-0}"

if [[ ! -f "${BACKUP_FILE}" ]]; then
  echo "ERROR: backup file not found: ${BACKUP_FILE}" >&2
  exit 1
fi

if [[ ! -f "${CHECKSUM_FILE}" ]]; then
  echo "ERROR: checksum file not found: ${CHECKSUM_FILE}" >&2
  exit 1
fi

# Guard against accidental restores into production databases.
case "${TARGET_PGDATABASE}" in
  *prod*)
    if [[ "${ALLOW_PRODUCTION_RESTORE}" != "1" ]]; then
      echo "ERROR: refusing to restore into production-named database '${TARGET_PGDATABASE}' without ALLOW_PRODUCTION_RESTORE=1" >&2
      exit 1
    fi
    ;;
esac

if command -v sha256sum >/dev/null 2>&1; then
  sha256sum --check "${CHECKSUM_FILE}"
else
  shasum -a 256 -c "${CHECKSUM_FILE}"
fi

pg_restore \
  --clean \
  --if-exists \
  --no-owner \
  --no-privileges \
  --host="${TARGET_PGHOST}" \
  --port="${TARGET_PGPORT}" \
  --username="${TARGET_PGUSER}" \
  --dbname="${TARGET_PGDATABASE}" \
  "${BACKUP_FILE}"

echo "Restore complete into database: ${TARGET_PGDATABASE}"
