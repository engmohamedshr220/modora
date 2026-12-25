# Tasks: Provider Assignments (P3.04)

## Phase 1: P3.03 Follow-up, Shared Registries & Models
- [x] **T001**: Fold in #27 note in `apps/catalog/application/services.py` (`require_module_access` for `is_active=False`).
- [x] **T002**: Update `apps/workspaces/domain/permissions.py` (`READ_PROVIDERS`, `WRITE_PROVIDERS`), `apps/workspaces/application/permissions.py` (`active_membership_belongs_to_workspace`), `apps/integrations/domain/webhooks.py` (`provider.*` events), and `apps/identity/api/session_transport.py` (`is_catalog_path` for `/v1/providers` & `/v1/provider_assignments` + `DELETE` origin check).
- [x] **T003**: Add `Provider` and `ProviderAssignment` models to `apps/catalog/models.py`, create `apps/catalog/migrations/0004_provider_assignments.py`, and add `CATALOG_PROVIDER_RATE_NAMESPACE` / `CATALOG_PROVIDER_LIMITS` to `modora/settings.py`.

## Phase 2: Domain & Application Layers
- [x] **T004**: Implement pure Python domain rules in `apps/catalog/domain/providers.py`.
- [x] **T005**: Implement `ProviderAdmission` in `apps/catalog/infrastructure/rate_limits.py`, `provider_service()` in `apps/catalog/bootstrap.py`, provider/assignment ports in `apps/catalog/application/ports.py`, and `ProviderService` in `apps/catalog/application/providers.py`.

## Phase 3: HTTP API & OpenAPI
- [x] **T006**: Implement `apps/catalog/api/provider_views.py`, extend `apps/catalog/api/serializers.py`, `apps/catalog/api/transport.py`, and `apps/catalog/api/urls.py`.
- [x] **T007**: Update `modora/api/openapi.py` and `tests/test_openapi_contract.py` with `/v1/providers`, `/v1/providers/{id}`, `/v1/provider_assignments`, `/v1/provider_assignments/{id}`.

## Phase 4: Tests & Verification
- [x] **T008**: Write `apps/catalog/tests/test_provider_policy.py` and `apps/catalog/tests/test_providers.py`.
- [x] **T009**: Run `bash scripts/verify-backend.sh` and update `docs/project-status.md` row P3.04.
