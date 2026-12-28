# P9.03 Verification Quickstart

Run from the repository root unless noted. Use the disposable local staging environment only; it removes its synthetic resources at teardown and must not target a production host.

## Backend contract and database gates

```sh
bash scripts/verify-backend.sh
```

This runs Ruff check/format, staging and OpenAPI contract tests, model/migration drift checks, migrations, the PostgreSQL CRM/business suite, plan access, and disposable web/worker/Beat runtime probes. Confirm the CRM migrations apply from an empty database and the completed idempotency receipt failures roll back the full Follow-up transaction.

Focused debugging, using the same PostgreSQL/Redis service setup from the verification script:

```sh
rtk pytest apps/crm/tests/test_follow_up_policy.py apps/crm/tests/test_follow_up_api.py apps/crm/tests/test_follow_up_time.py
rtk pytest apps/crm/tests/test_follow_up_concurrency.py -m postgres
```

The second command requires real PostgreSQL and must exercise overlapping transactions, not SQLite.

## Frontend gates

Run from `frontend/`:

```sh
npm run format:check
npm run lint
npm run typecheck
npm run build
npx playwright test workspace-follow-ups.spec.ts --workers=1
npm run test:e2e
```

Check English LTR and Arabic RTL; 320px and 1280px; keyboard creation, queue filtering/paging, detail, reassign/reschedule, provider-own completion, manager cancellation, and stale/denied recovery.

## Disposable local staging

From repository root:

```sh
python3 scripts/verify-staging-local.py
```

The live Chromium checks must authenticate as isolated synthetic workspaces, exercise API and UI through the same origin, prove tenant/branch/department isolation, check deal activity/event agreement and DST ambiguity responses, then remove all disposable services and files.

## Acceptance evidence

Record observed test totals, build/lint results, migration state, actual browser flows and independent Sol review outcome in `specs/059-sales-follow-ups/verification.md`. Do not call any check passed if it ran against mocks in place of an explicitly required live scenario.
