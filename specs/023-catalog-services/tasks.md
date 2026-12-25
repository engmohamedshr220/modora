# Tasks: Catalog Services (P3.03)

## Phase 1: Shared Registries & Model
- [x] **T001**: Update `apps/workspaces/domain/permissions.py` (`READ_SERVICES`, `WRITE_SERVICES` granted to `owner`), `apps/integrations/domain/webhooks.py` (`"service.created"`, `"service.updated"`), and `apps/identity/api/session_transport.py` (`is_catalog_path` for `/v1/services` + `Vary: Authorization, Modora-Workspace`).
- [x] **T002**: Add `Service` model to `apps/catalog/models.py`, create `apps/catalog/migrations/0003_service.py`, and add `CATALOG_SERVICE_RATE_NAMESPACE` / `CATALOG_SERVICE_LIMITS` to `modora/settings.py`.

## Phase 2: Domain & Application Layers
- [x] **T003**: Implement pure Python domain rules in `apps/catalog/domain/services.py`.
- [x] **T004**: Implement `ServiceAdmission` in `apps/catalog/infrastructure/rate_limits.py`, `catalog_service_service()` in `apps/catalog/bootstrap.py`, `ServiceNotFound`/entitlement ports in `apps/catalog/application/ports.py`, and `CatalogServiceService` in `apps/catalog/application/services.py` (with `require_module_capacity`).

## Phase 3: HTTP API & OpenAPI
- [x] **T005**: Implement `apps/catalog/api/service_views.py`, extend `apps/catalog/api/serializers.py`, `apps/catalog/api/transport.py`, and `apps/catalog/api/urls.py`.
- [x] **T006**: Update `modora/api/openapi.py` and `tests/test_openapi_contract.py` with `/v1/services` and `/v1/services/{id}`.

## Phase 4: Tests & Verification
- [x] **T007**: Write `apps/catalog/tests/test_service_policy.py` and `apps/catalog/tests/test_services.py` (including PostgreSQL `TransactionTestCase` concurrency test for `SERVICE_CATALOG` unit limit).
- [x] **T008**: Run `bash scripts/verify-backend.sh` and update `docs/project-status.md` row P3.03.
