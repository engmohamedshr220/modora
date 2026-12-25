# Implementation Plan: Service Locations (P3.02)

**Branch**: `feat/workspaces` | **Spec**: [spec.md](spec.md)

## Architecture & Layer Boundaries

- `apps/catalog/domain/locations.py`: Pure Python validators (`validate_kind`, `validate_time_zone` using `zoneinfo.available_timezones()`, `validate_location_create`, `validate_location_patch`) with zero Django/DRF/Celery imports.
- `apps/catalog/models.py` & `apps/catalog/migrations/0002_location.py`: `Location` model with `(workspace, created_at, id)` index and DB check constraints.
- `apps/catalog/application/locations.py`: `LocationService` using `lock_workspace()` and `owner_membership_for()` from `apps.workspaces.application.permissions`, local `_database_failure()` returning `apps.catalog.application.ports.Unavailable`, `SignedCursorCodec` for pagination, `IdempotencyService` for `POST`/`PATCH`, and `record_event` for `location.created`/`location.updated`.
- `apps/catalog/infrastructure/rate_limits.py`: Reuse `LocationAdmission` with `CATALOG_LOCATION_LIMITS` (`read`/`write`).
- `apps/catalog/api/location_views.py`, `serializers.py`, `urls.py`: Dual-channel HTTP endpoints under `/v1/locations` and `/v1/locations/<uuid:location_id>`.

## Shared Registry Updates
1. `apps/workspaces/domain/permissions.py`: `READ_LOCATIONS = "locations:read"`, `WRITE_LOCATIONS = "locations:write"` granted to `owner`.
2. `apps/integrations/domain/webhooks.py`: Add `"location.created"`, `"location.updated"` to `ALLOWED_EVENT_TYPES`.
3. `apps/identity/api/session_transport.py`: Extend `is_catalog_path()` to include `/v1/locations` and `/v1/locations/*`.
4. `modora/settings.py`, `modora/api/openapi.py`, `tests/test_openapi_contract.py`.
