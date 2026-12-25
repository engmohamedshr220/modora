# Implementation Plan: P5.06 — Alerts, Backups, Restore & Rollback

## Deliverables

1. `scripts/ops/backup_postgres.sh`: `pg_dump` custom format with optional `gpg`/`openssl` encryption, SHA-256 checksum, strict env var checks.
2. `scripts/ops/restore_postgres.sh`: SHA-256 verification, production DB name guard, disposable database restore via `pg_restore`.
3. `scripts/ops/rollback_release.sh`: Verifies target revision exists and refuses destructive migration rollback without explicit flag.
4. `scripts/ops/check_alerts.py`: Python stdlib JSON alert threshold evaluator returning exit code `0` (healthy) or `1` (alerts triggered).
5. `tests/test_ops_scripts.py`: Unit tests for `check_alerts.py` thresholds and shell script syntax/guard checks.
6. `docs/operations.md`: Concise operator runbook with P5.08 pre-deployment checklist.

## Verification

- `uv run ruff check scripts/ops/check_alerts.py tests/test_ops_scripts.py`
- `bash -n scripts/ops/*.sh` and `shellcheck scripts/ops/*.sh` (when installed)
- `pytest tests/test_ops_scripts.py`
