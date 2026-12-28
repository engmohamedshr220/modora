# Quickstart & Verification Guide: Manage Departments and Provider Assignments (P13.01)

**Feature**: `070-department-provider-assignments`

## Backend Verification Commands

```bash
# 1. Migration drift check
uv run python manage.py makemigrations --check --dry-run

# 2. Pure domain policy + OpenAPI + Staging contract tests
uv run pytest -p no:cacheprovider \
  apps/catalog/tests/test_department_provider_policy.py \
  apps/catalog/tests/test_provider_policy.py \
  tests/test_openapi_contract.py \
  tests/test_staging_contract.py

# 3. Real PostgreSQL integration, ActorScope, N+1, and concurrency tests
uv run python manage.py test \
  apps.catalog.tests.test_department_provider_assignments \
  apps.catalog.tests.test_providers \
  apps.workspaces.tests.test_organization

# 4. Lint, format, and secret scan
uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact
```

## Frontend Verification Commands

```bash
cd frontend
npm run format:check
npm run lint
npm run typecheck
npm run build
npx playwright test tests/workspace-department-providers.spec.ts tests/workspace-providers.spec.ts
```
