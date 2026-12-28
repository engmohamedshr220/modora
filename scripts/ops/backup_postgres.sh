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

case "$BACKUP_ENCRYPTION" in
  none)
    suffix=""
    ;;
  gpg)
    : "${GPG_RECIPIENT:?GPG_RECIPIENT must be set when BACKUP_ENCRYPTION=gpg}"
    suffix=".gpg"
    ;;
  openssl)
    : "${OPENSSL_PASSPHRASE_FILE:?OPENSSL_PASSPHRASE_FILE must be set when BACKUP_ENCRYPTION=openssl}"
    suffix=".enc"
    ;;
  *)
    echo "ERROR: unsupported BACKUP_ENCRYPTION=${BACKUP_ENCRYPTION} (expected none, gpg, or openssl)" >&2
    exit 1
    ;;
esac

umask 077
mkdir -p "${BACKUP_DIR}"
scratch=$(mktemp -d "${BACKUP_DIR}/.modora-backup.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
RAW_FILE="${scratch}/${BASE_NAME}"
archive_name="${BASE_NAME}${suffix}"
archive="${scratch}/${archive_name}"
OUTPUT_FILE="${BACKUP_DIR}/${archive_name}"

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
    gpg --batch --encrypt --recipient "${GPG_RECIPIENT}" --output "$archive" "${RAW_FILE}"
    ;;
  openssl)
    openssl enc -aes-256-cbc -salt -pbkdf2 -pass "file:${OPENSSL_PASSPHRASE_FILE}" -in "${RAW_FILE}" -out "$archive"
    ;;
esac

(
  cd "$scratch"
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -- "$archive_name"
  else
    shasum -a 256 -- "$archive_name"
  fi
) > "${archive}.sha256"

mv -- "$archive" "$OUTPUT_FILE"
mv -- "${archive}.sha256" "${OUTPUT_FILE}.sha256"

echo "Backup complete: ${OUTPUT_FILE}"
echo "Checksum written: ${OUTPUT_FILE}.sha256"
