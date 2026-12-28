# Modora Operations Runbook

## Recovery Targets

- **RPO:** `<= 24 hours` (daily encrypted backups).
- **RTO:** `<= 60 minutes` (verified via disposable restore drill).

## Alert Evaluation

Run the threshold evaluator against health/metrics JSON:

```bash
python3 scripts/ops/check_alerts.py metrics.json
```

Thresholds:
- `healthz_ok == false`: critical
- `error_rate_5xx > 0.01`: critical
- `worker_backlog > 500`: warning (`> 2000`: critical)
- `backup_age_hours > 24`: warning (`> 26`: critical)

## Encrypted PostgreSQL Backup

```bash
PGHOST=db.internal PGPORT=5432 PGDATABASE=modora PGUSER=backup_user \
  BACKUP_DIR=/var/backups/modora \
  BACKUP_ENCRYPTION=gpg GPG_RECIPIENT=ops@modora.local \
  bash scripts/ops/backup_postgres.sh
```

Generates the encrypted dump and a `.sha256` checksum file. Backups stage data in a private temporary directory that is removed when the command exits.

## Disposable Restore Drill

```bash
BACKUP_FILE=/var/backups/modora/modora_modora_YYYYMMDDTHHMMSSZ.dump.gpg \
  TARGET_PGHOST=localhost TARGET_PGPORT=5432 \
  TARGET_PGDATABASE=modora_restore_drill TARGET_PGUSER=postgres \
  bash scripts/ops/restore_postgres.sh
```

Use the GPG key that can decrypt the archive. For an OpenSSL `.dump.enc` backup,
set `OPENSSL_PASSPHRASE_FILE` to the same passphrase file used for backup. Plain
`.dump` archives also work. The script verifies the selected archive against the checksum before decrypting
and applies the restore in a single transaction. It refuses production-named
databases unless `ALLOW_PRODUCTION_RESTORE=1` is set.

## Release Rollback

```bash
bash scripts/ops/rollback_release.sh <target_revision>
```

Pass `--destructive-migrations --allow-destructive-migrations` only when a schema downgrade has been explicitly reviewed and approved.

## P5.08 Pre-Deployment Checklist

- [ ] CI passes (`ruff`, `pytest`, security scans).
- [ ] Latest encrypted backup exists and is `< 24h` old.
- [ ] Disposable restore drill completed within RTO.
- [ ] Alert evaluator returns exit code `0` on staging metrics.
- [ ] Rollback target revision recorded and verified.
