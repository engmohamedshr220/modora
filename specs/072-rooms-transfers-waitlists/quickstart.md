# Quickstart & Verification Guide: Coordinate Rooms, Transfers and Waitlists (P13.03 & P13 Exit Check)

**Feature**: `072-rooms-transfers-waitlists`

## Backend Verification Commands

```bash
# 1. Migration drift check
uv run python manage.py makemigrations --check --dry-run

# 2. Pure domain policy + OpenAPI + Staging contract tests
uv run pytest -p no:cacheprovider \
  apps/booking/tests/test_org_coordination_policy.py \
  apps/booking/tests/test_free_busy_policy.py \
  apps/catalog/tests/test_department_provider_policy.py \
  tests/test_openapi_contract.py \
  tests/test_staging_contract.py

# 3. Real PostgreSQL + Redis P13.03 + P13 Exit Check + regression tests
uv run python manage.py test \
  apps.booking.tests.test_rooms_transfers_waitlists \
  apps.booking.tests.test_p13_exit_check \
  apps.booking.tests.test_free_busy_sharing \
  apps.catalog.tests.test_department_provider_assignments

# 4. Lint, format, and secret scan
uv run ruff check . && gitleaks detect --no-git --source . --redact
```

## Frontend Verification Commands

```bash
cd frontend
npm run format:check
npm run lint
npm run typecheck
npm run build
npx playwright test tests/workspace-org-coordination.spec.ts tests/workspace-free-busy.spec.ts tests/workspace-department-providers.spec.ts
```
