#!/usr/bin/env bash
set -euo pipefail

# Safe PostgreSQL backup script with optional encryption and SHA-256 checksum.
# Required env vars: PGHOST, PGPORT, PGDATABASE, PGUSER, BACKUP_DIR
# Optional env vars: BACKUP_ENCRYPTION (none|gpg|openssl), GPG_RECIPIENT, OPENSSL_PASSPHRASE_FILE

: "${PGHOST:?PGHOST must be set}"
: "${PGPORT:?PGPORT must be set}"
: "${PGDATABASE:?PGDATABASE must be set}"
: "${PGUSER:?PGUSER must be set}"
: "${BACKUP_DIR:?BACKUP_DIR must be set}"

BACKUP_ENCRYPTION="${BACKUP_ENCRYPTION:-none}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BASE_NAME="modora_${PGDATABASE}_${TIMESTAMP}.dump"
RAW_FILE="${BACKUP_DIR}/${BASE_NAME}"
OUTPUT_FILE="${RAW_FILE}"

mkdir -p "${BACKUP_DIR}"

pg_dump \
  --format=custom \
  --no-owner \
  --no-privileges \
  --host="${PGHOST}" \
  --port="${PGPORT}" \
  --username="${PGUSER}" \
  --dbname="${PGDATABASE}" \
  --file="${RAW_FILE}"

case "${BACKUP_ENCRYPTION}" in
  none)
    ;;
  gpg)
    : "${GPG_RECIPIENT:?GPG_RECIPIENT must be set when BACKUP_ENCRYPTION=gpg}"
    OUTPUT_FILE="${RAW_FILE}.gpg"
    gpg --batch --yes --encrypt --recipient "${GPG_RECIPIENT}" --output "${OUTPUT_FILE}" "${RAW_FILE}"
    rm -f "${RAW_FILE}"
    ;;
  openssl)
    : "${OPENSSL_PASSPHRASE_FILE:?OPENSSL_PASSPHRASE_FILE must be set when BACKUP_ENCRYPTION=openssl}"
    OUTPUT_FILE="${RAW_FILE}.enc"
    openssl enc -aes-256-cbc -salt -pbkdf2 -pass "file:${OPENSSL_PASSPHRASE_FILE}" -in "${RAW_FILE}" -out "${OUTPUT_FILE}"
    rm -f "${RAW_FILE}"
    ;;
  *)
    echo "ERROR: unsupported BACKUP_ENCRYPTION=${BACKUP_ENCRYPTION} (expected none, gpg, or openssl)" >&2
    rm -f "${RAW_FILE}"
    exit 1
    ;;
esac

if command -v sha256sum >/dev/null 2>&1; then
  sha256sum "${OUTPUT_FILE}" > "${OUTPUT_FILE}.sha256"
else
  shasum -a 256 "${OUTPUT_FILE}" > "${OUTPUT_FILE}.sha256"
fi

echo "Backup complete: ${OUTPUT_FILE}"
echo "Checksum written: ${OUTPUT_FILE}.sha256"
