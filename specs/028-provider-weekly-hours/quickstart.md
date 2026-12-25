# Verify weekly provider hours

Use the invocation-owned PostgreSQL integration environment. In an explicitly authorized local environment, enable the module for an existing workspace with `python manage.py grant_appointment_booking WORKSPACE_UUID`.

1. Assign the workspace's active provider, service and location.
2. In the dashboard weekly-hours panel select the provider and location, enter Monday 09:00–12:00 and 13:00–17:00, and save.
3. Reopen it, verify the time zone and both ranges, switch to Arabic, then clear one interval and save.
4. Verify an external catalog credential sees the same schedule. Run the stale and foreign workspace cases and verify the event count from the database.

Run `bash scripts/verify-backend.sh`, `npm run lint`, `npm run format:check`, `npm run build`, and `npm run test:e2e -- workspace-schedule.spec.ts` from the appropriate project and frontend directories. Run the real staging browser flow through the local staging verifier.

## Local evidence

On 2026-12-23 the backend gate passed 257 PostgreSQL tests, 14 OpenAPI tests and 15 staging contract tests, plus lint, formatting, migrations, and worker and health probes. The 98-test Chromium regression passed. Its one staging-only test ran separately via `python3 scripts/verify-staging-local.py` and confirmed split hours, persistence and closing a day in both directions against Django and PostgreSQL. Frontend lint, formatting, type checking and build passed on Node 24.24.0.
