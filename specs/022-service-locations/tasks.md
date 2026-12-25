# Tasks: Service Locations (P3.02)

## Phase 1: Shared Registries & Model
- [x] **T001**: Update `apps/workspaces/domain/permissions.py` (`READ_LOCATIONS`, `WRITE_LOCATIONS` granted to `owner`), `apps/integrations/domain/webhooks.py` (`"location.created"`, `"location.updated"`), and `apps/identity/api/session_transport.py` (`is_catalog_path` for `/v1/locations`).
- [x] **T002**: Add `Location` model to `apps/catalog/models.py`, create `apps/catalog/migrations/0002_location.py`, and add `CATALOG_LOCATION_RATE_NAMESPACE` / `CATALOG_LOCATION_LIMITS` to `modora/settings.py`.

## Phase 2: Domain & Application Layers
- [x] **T003**: Implement pure Python domain rules in `apps/catalog/domain/locations.py`.
- [x] **T004**: Implement `LocationAdmission` in `apps/catalog/infrastructure/rate_limits.py`, `location_service()` in `apps/catalog/bootstrap.py`, `LocationNotFound`/`LocationPage` in `apps/catalog/application/ports.py`, and `LocationService` in `apps/catalog/application/locations.py`.

## Phase 3: HTTP API & OpenAPI
- [x] **T005**: Implement `apps/catalog/api/location_views.py`, extend `apps/catalog/api/serializers.py`, `apps/catalog/api/transport.py`, and `apps/catalog/api/urls.py`.
- [x] **T006**: Update `modora/api/openapi.py` and `tests/test_openapi_contract.py` with `/v1/locations` and `/v1/locations/{id}`.

## Phase 4: Tests & Verification
- [x] **T007**: Write `apps/catalog/tests/test_location_policy.py` and `apps/catalog/tests/test_locations.py`.
- [x] **T008**: Run `bash scripts/verify-backend.sh` and update `docs/project-status.md` row P3.02.
