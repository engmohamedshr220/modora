# Feature Specification: P5.08 — Production Release & Health Verification

**Feature Branch**: `feat/p5-ops-metrics`
**Status**: Pending explicit operator authorization

## Summary

Define the mandatory production deployment gate and post-release health verification procedure.

## Mandatory Authorization Gate

- No automated agent or script may connect to production databases, push releases, or deploy to production without **explicit human operator authorization**.

## Pre-Release Requirements

1. CI passes on the target commit (lint, tests, security scans, OpenAPI contract checks).
2. Read-only preflight (`python3 scripts/ops/verify_release_readiness.py`) exits `0`.
3. Encrypted PostgreSQL backup completed (`< 24h` old) and disposable restore drill passed within RTO (`<= 60m`).
4. Rollback target revision recorded and verified via `scripts/ops/rollback_release.sh`.

## Post-Release Health Checks

1. `GET /healthz` returns `200 OK`.
2. `python3 scripts/ops/check_alerts.py` returns exit code `0` (no critical or warning findings).
3. Monitor 5xx error rate (`<= 1%`) and worker backlog (`<= 500`) across the initial observation window.
