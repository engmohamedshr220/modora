# P9.02 Verification

**Date**: 2026-12-27  
**Environment**: Local Docker Compose, PostgreSQL 17 and Redis; disposable synthetic workspaces and browser accounts. No production systems or data were used.

## Backend

- `bash scripts/verify-backend.sh` — passed. Ruff check and format, 17 staging contract tests, 18 OpenAPI contract tests, migration drift check, migrations, 555 PostgreSQL-backed Django tests, 7 plan-access tests, runtime health, and worker probe all passed.
- Deal/pipeline tables, CRM/deal credential scopes, CRM entitlement and pipeline audit actions migrate cleanly. `makemigrations --check` reported no drift.
- Failure injection covered deal creation, activity, audit, event, idempotency record creation, and completed-receipt persistence; each failure left no partial deal state.
- Staging Nginx proxies deal and pipeline routes to the API. Contract checks assert JSON responses rather than the SPA fallback.

## Frontend and staging

- Frontend format check, ESLint, TypeScript typecheck, and production build passed. ESLint reported no warnings. Vite reports the existing application bundle exceeds 500 kB.
- `npm run test:e2e` — 168 passed, 8 skipped. The skipped cases require the staging origin and were exercised by the local staging run.
- `python3 scripts/verify-staging-local.py` — passed. Eight real same-origin Chromium checks covered lead conversion, persisted deal reads, stage movement with `If-Match` and idempotency, activity history, owner pipeline configuration, cross-workspace denial, English/Arabic layout, and disposable resource teardown.
- Staging additionally verified fail-closed startup on a simulated migration failure and Celery Beat expiry processing.

## Independent review

- Sol review findings were fixed, including pipeline snapshot consistency, request authority teardown, stale ETag invalidation, stage editor identity, cross-selection mutation denials, independent write retry keys, multi-page browsing, and transactional persistence failure coverage. Final independent Sol review approved.
