# Tasks: Public Profile Publishing & P3 Exit Check (P3.07)

## Phase 1: Shared Registries & Settings
- [x] **T001**: Update `apps/workspaces/domain/permissions.py` (`PUBLISH_PROFILE = "profile:publish"`), `apps/integrations/domain/webhooks.py` (`"profile.published"`, `"profile.unpublished"`), and add `CATALOG_PUBLIC_PROFILE_RATE_NAMESPACE` / `CATALOG_PUBLIC_PROFILE_LIMITS` to `modora/settings.py`.

## Phase 2: Domain & Application Layers
- [x] **T002**: Implement pure Python domain rules in `apps/catalog/domain/publishing.py`.
- [x] **T003**: Implement `ProfileEntitlementRequired` & `ProfileStateConflict` in `apps/catalog/application/ports.py`, `PublicProfileAdmission` in `apps/catalog/infrastructure/rate_limits.py`, `publishing_service()` in `apps/catalog/bootstrap.py`, and `PublishingService` in `apps/catalog/application/publishing.py`.

## Phase 3: HTTP API & OpenAPI
- [x] **T004**: Implement `apps/catalog/api/publishing_views.py`, extend `apps/catalog/api/transport.py`, and mount routes in `apps/catalog/api/urls.py`.
- [x] **T005**: Update `modora/api/openapi.py` and `tests/test_openapi_contract.py` with `/v1/profile/preview`, `/v1/profile/publish`, `/v1/profile/unpublish`, and `/v1/public/profiles/{slug}`.

## Phase 4: Tests, Docs & Verification
- [x] **T006**: Write `apps/catalog/tests/test_publishing_policy.py` and `apps/catalog/tests/test_p3_exit_check.py` (full P3 E2E PostgreSQL + outbox/webhook + concurrency `[200, 409]` verification).
- [x] **T007**: Update `docs/project-status.md` (header summary, P3.07 row, and dated P3 evidence) and `AGENTS.md` (Current Spec Kit Plan `021`–`027`), and run `bash scripts/verify-backend.sh`.
