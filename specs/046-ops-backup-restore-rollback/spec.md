# Feature Specification: P5.06 — Alerts, Backups, Restore & Rollback

**Feature Branch**: `feat/p5-ops-metrics`
**Status**: Planned

## Objectives

Define and exercise repeatable operational safeguards for Modora's PostgreSQL database, background workers, and application releases.

## Targets

- **RPO (Recovery Point Objective)**: `<= 24 hours` (daily encrypted backups; hourly WAL archiving recommended for production).
- **RTO (Recovery Time Objective)**: `<= 60 minutes` (verified via disposable restore drill).

## Alert Thresholds

- `healthz_ok == false`: critical alert.
- `error_rate_5xx > 0.01` (1%): critical alert.
- `worker_backlog > 500`: warning alert (`> 2000`: critical).
- `backup_age_hours > 26`: critical alert (`> 24`: warning).

## Safety Rules

- Backups require explicit environment variables; zero hardcoded credentials.
- Checksums (SHA-256) are written on backup and verified before restore.
- Restores refuse production database names unless explicitly overridden (`ALLOW_PRODUCTION_RESTORE=1`).
- Release rollbacks verify target revision and refuse destructive migration rollbacks unless `--allow-destructive-migrations` is passed.
