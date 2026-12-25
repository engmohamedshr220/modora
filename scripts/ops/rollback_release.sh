#!/usr/bin/env bash
set -euo pipefail

# Safe release rollback script with revision verification and destructive migration guard.
# Usage: rollback_release.sh <target_revision> [--destructive-migrations] [--allow-destructive-migrations]

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <target_revision> [--destructive-migrations] [--allow-destructive-migrations]" >&2
  exit 1
fi

TARGET_REVISION="$1"
shift

HAS_DESTRUCTIVE_MIGRATIONS="0"
ALLOW_DESTRUCTIVE_MIGRATIONS="0"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --destructive-migrations)
      HAS_DESTRUCTIVE_MIGRATIONS="1"
      ;;
    --allow-destructive-migrations)
      ALLOW_DESTRUCTIVE_MIGRATIONS="1"
      ;;
    *)
      echo "ERROR: unknown option: $1" >&2
      exit 1
      ;;
  esac
  shift
done

if ! git rev-parse --verify "${TARGET_REVISION}^{commit}" >/dev/null 2>&1; then
  echo "ERROR: target revision '${TARGET_REVISION}' does not exist" >&2
  exit 1
fi

if [[ "${HAS_DESTRUCTIVE_MIGRATIONS}" == "1" && "${ALLOW_DESTRUCTIVE_MIGRATIONS}" != "1" ]]; then
  echo "ERROR: refusing destructive migration rollback without --allow-destructive-migrations" >&2
  exit 1
fi

RESOLVED_SHA="$(git rev-parse --short "${TARGET_REVISION}^{commit}")"
echo "Rollback preflight OK: target revision ${TARGET_REVISION} (${RESOLVED_SHA})"
if [[ "${HAS_DESTRUCTIVE_MIGRATIONS}" == "1" ]]; then
  echo "WARNING: destructive migration rollback explicitly authorized."
fi
echo "Next steps: redeploy image tag ${RESOLVED_SHA}, run non-destructive smoke checks, and verify /healthz."
