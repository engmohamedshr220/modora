# Tasks: P5.06 — Alerts, Backups, Restore & Rollback

- [x] T001 Create `scripts/ops/backup_postgres.sh` (encrypted `pg_dump` + SHA-256 checksum).
- [x] T002 Create `scripts/ops/restore_postgres.sh` (checksum check + disposable DB guard + `pg_restore`).
- [x] T003 Create `scripts/ops/rollback_release.sh` (revision check + destructive migration guard).
- [x] T004 Create `scripts/ops/check_alerts.py` (stdlib threshold evaluator for healthz, 5xx rate, backlog, backup age).
- [x] T005 Create `tests/test_ops_scripts.py` (threshold unit tests + shell syntax/guard tests).
- [x] T006 Create `docs/operations.md` (operator runbook + P5.08 pre-deployment checklist).
