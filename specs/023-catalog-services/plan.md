# Implementation Plan: Catalog Services (P3.03)

**Branch**: `feat/workspaces` | **Spec**: [spec.md](spec.md)

## Architecture & Layer Boundaries

- `apps/catalog/domain/services.py`: Pure Python validators (`validate_booking_model`, `validate_duration_minutes`, `validate_price_amount`, `validate_currency`, `validate_service_create`, `validate_service_patch`) with zero Django/DRF/Celery imports.
- `apps/catalog/models.py` & `apps/catalog/migrations/0003_service.py`: `Service` model with `(workspace, created_at, id)` index and DB check constraints (`duration_minutes` 5..1440, `price_amount >= 0`).
- `apps/catalog/application/services.py`: `CatalogServiceService` using `lock_workspace()`, `owner_membership_for()`, `require_module_capacity(workspace_id, SERVICE_CATALOG, ...)` from `apps.workspaces.application`, local `_database_failure()`, `SignedCursorCodec`, `IdempotencyService`, and `record_event`.
- `apps/catalog/infrastructure/rate_limits.py`: `ServiceAdmission` with `CATALOG_SERVICE_LIMITS`.
- `apps/catalog/api/service_views.py`, `serializers.py`, `transport.py`, `urls.py`: Dual-channel HTTP endpoints under `/v1/services` and `/v1/services/<uuid:service_id>`.

## Shared Registry Updates
1. `apps/workspaces/domain/permissions.py`: `READ_SERVICES = "services:read"`, `WRITE_SERVICES = "services:write"` granted to `owner`.
2. `apps/integrations/domain/webhooks.py`: Add `"service.created"`, `"service.updated"` to `ALLOWED_EVENT_TYPES`.
3. `apps/identity/api/session_transport.py`: Extend `is_catalog_path()` to `/v1/services` and add `Vary: Authorization, Modora-Workspace` for `is_catalog_path()`.
4. `modora/settings.py`, `modora/api/openapi.py`, `tests/test_openapi_contract.py`.
