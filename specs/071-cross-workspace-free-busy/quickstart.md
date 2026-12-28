# Quickstart & Verification Guide: Authorize Cross-Workspace Free/Busy Sharing (P13.02)

**Feature**: `071-cross-workspace-free-busy`

## Backend Verification Commands

```bash
# 1. Migration drift check
uv run python manage.py makemigrations --check --dry-run

# 2. Pure domain policy + OpenAPI + Staging contract tests
uv run pytest -p no:cacheprovider \
  apps/booking/tests/test_free_busy_policy.py \
  apps/booking/tests/test_coordination_policy.py \
  tests/test_openapi_contract.py \
  tests/test_staging_contract.py

# 3. Real PostgreSQL + Redis integration, privacy, N+1, and concurrency tests
uv run python manage.py test \
  apps.booking.tests.test_free_busy_sharing \
  apps.booking.tests.test_schedule_coordination \
  apps.booking.tests.test_p6_exit_check

# 4. Lint, format, and secret scan
uv run ruff check . && uv run ruff format --check apps/booking/ apps/catalog/ apps/workspaces/ apps/integrations/ apps/identity/ modora/ tests/ && gitleaks detect --no-git --source . --redact
```

## Frontend Verification Commands

```bash
cd frontend
npm run format:check
npm run lint
npm run typecheck
npm run build
npx playwright test tests/workspace-free-busy.spec.ts tests/workspace-schedule-coordination.spec.ts
```
