# Tasks: Professional Profile Management (P3.01)

## Phase 1: Shared Registries & App Scaffold
- [x] **T001**: Update `apps/workspaces/domain/permissions.py` with `READ_PROFILE = "profile:read"` and `WRITE_PROFILE = "profile:write"` granted to `owner`.
- [x] **T002**: Update `apps/integrations/domain/credentials.py` (`SCOPE_BITS` with `catalog:read`: 4, `catalog:write`: 8), `apps/integrations/models.py`, and add `apps/integrations/migrations/0006_catalog_credential_scopes.py` (update `apps/integrations/tests/test_credential_storage.py`).
- [x] **T003**: Update `apps/integrations/domain/webhooks.py` to add `"profile.updated"` to `ALLOWED_EVENT_TYPES`.
- [x] **T004**: Scaffold `apps/catalog/` (`__init__.py`, `apps.py`, `models.py`, `migrations/0001_initial.py`), register `apps.catalog.apps.CatalogConfig` and rate-limit settings in `modora/settings.py`, and mount `path("v1/", include("apps.catalog.api.urls"))` in `modora/urls.py`.

## Phase 2: Domain & Application Layers
- [x] **T005**: Implement pure Python domain rules in `apps/catalog/domain/profile.py` (slug, bilingual text, patch validation, ETag formatting/parsing) with zero Django/DRF/Celery imports.
- [x] **T006**: Implement `apps/catalog/application/ports.py`, `apps/catalog/infrastructure/locks.py`, `apps/catalog/infrastructure/rate_limits.py`, `apps/catalog/bootstrap.py`, and `apps/catalog/application/profile.py` (`ProfileService` with dual-channel read/upsert, `select_for_update`, `IdempotencyService`, and `record_event` for `profile.updated`).

## Phase 3: HTTP API & OpenAPI
- [x] **T007**: Implement `apps/catalog/api/transport.py`, `apps/catalog/api/serializers.py`, `apps/catalog/api/profile_views.py`, and `apps/catalog/api/urls.py`.
- [x] **T008**: Update `modora/api/openapi.py` and `tests/test_openapi_contract.py` with `GET /v1/profile` and `PATCH /v1/profile`.

## Phase 4: Verification & Tests
- [x] **T009**: Write pure domain unit tests in `apps/catalog/tests/test_profile_policy.py` and PostgreSQL API/concurrency/idempotency/isolation/event tests in `apps/catalog/tests/test_profile.py`.
- [x] **T010**: Add `apps.catalog.tests` to `scripts/verify-backend.sh` and run `ruff check`, `ruff format --check`, OpenAPI contract tests, and backend verification.
