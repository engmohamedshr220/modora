#!/usr/bin/env bash
set -euo pipefail

# Safe PostgreSQL restore script targeting a DISPOSABLE database.
# Required env vars: BACKUP_FILE, TARGET_PGHOST, TARGET_PGPORT, TARGET_PGDATABASE, TARGET_PGUSER
# Optional env vars: CHECKSUM_FILE, ALLOW_PRODUCTION_RESTORE=1
# OpenSSL-encrypted backups require OPENSSL_PASSPHRASE_FILE.
# GPG-encrypted backups use the operator's configured GPG key.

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

expected=$(awk '
  NR == 1 && length($1) == 64 && $1 !~ /[^0-9a-fA-F]/ { digest = tolower($1) }
  END { if (NR != 1 || !digest) exit 1; print digest }
' "$CHECKSUM_FILE") || { echo "ERROR: invalid backup checksum" >&2; exit 1; }
if command -v sha256sum >/dev/null 2>&1; then
  actual=$(sha256sum < "$BACKUP_FILE")
else
  actual=$(shasum -a 256 < "$BACKUP_FILE")
fi
if [[ "${actual%% *}" != "$expected" ]]; then
  echo "ERROR: backup checksum mismatch" >&2
  exit 1
fi

archive="$BACKUP_FILE"
case "$BACKUP_FILE" in
  *.gpg|*.enc)
    umask 077
    scratch=$(mktemp -d "${TMPDIR:-/tmp}/modora-restore.XXXXXXXX")
    trap 'rm -rf -- "$scratch"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    archive="$scratch/backup.dump"
    case "$BACKUP_FILE" in
      *.gpg)
        gpg --batch --decrypt --output "$archive" -- "$BACKUP_FILE"
        ;;
      *.enc)
        : "${OPENSSL_PASSPHRASE_FILE:?OPENSSL_PASSPHRASE_FILE is required for OpenSSL backups}"
        openssl enc -d -aes-256-cbc -pbkdf2 -pass "file:${OPENSSL_PASSPHRASE_FILE}" \
          -in "$BACKUP_FILE" -out "$archive"
        ;;
    esac
    ;;
esac

pg_restore \
  --single-transaction \
  --clean \
  --if-exists \
  --no-owner \
  --no-privileges \
  --host="${TARGET_PGHOST}" \
  --port="${TARGET_PGPORT}" \
  --username="${TARGET_PGUSER}" \
  --dbname="${TARGET_PGDATABASE}" \
  "$archive"

echo "Restore complete into database: ${TARGET_PGDATABASE}"
