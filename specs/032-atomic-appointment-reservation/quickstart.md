# Local verification

Use the disposable staging fixture's appointment offering. Query a future date, reserve one returned slot using the scoped session API and verify the authorized detail snapshot. Reload availability and verify that the booked slot is absent. The PostgreSQL concurrency suite covers independent sessions/connections, cross-location contention, duplicate and mismatched keys, and rollback with no duplicate event.

```bash
bash scripts/verify-backend.sh
python3 scripts/verify-staging-local.py
cd frontend
npm run lint && npm run format:check && npm run typecheck && npm run build && npm run test:e2e
```

## Local evidence

On 2026-12-24 the isolated backend gate passed 295 PostgreSQL tests, 14 OpenAPI tests, 15 staging contract tests, migrations, Ruff and runtime probes. The PostgreSQL suite includes the session/Bearer race, the legacy appointment upgrade, rollback and credential revocation between the unlocked and locked checks. ShellCheck and all 102 frontend regression tests passed. Disposable staging verified the create and detail snapshots, original response replay, and removal of the slot from the refreshed availability dashboard. Independent defensive review found no material issues.
