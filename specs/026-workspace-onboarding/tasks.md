# Tasks: Workspace Onboarding (P3.06)

## Phase 1: Shared Registries & Model
- [x] **T001**: Update `apps/workspaces/domain/permissions.py` (`READ_ONBOARDING`, `WRITE_ONBOARDING`), `apps/integrations/domain/webhooks.py` (`"onboarding.confirmed"`), and `apps/identity/api/session_transport.py` (`is_onboarding_path`).
- [x] **T002**: Add `WorkspaceOnboarding` model to `apps/workspaces/models.py`, create `apps/workspaces/migrations/0004_workspace_onboarding.py`, and add `WORKSPACE_ONBOARDING_RATE_NAMESPACE` / `WORKSPACE_ONBOARDING_LIMITS` to `modora/settings.py`.

## Phase 2: Domain & Application Layers
- [x] **T003**: Implement pure Python domain rules in `apps/workspaces/domain/onboarding.py`.
- [x] **T004**: Implement `OnboardingAdmission` in `apps/workspaces/infrastructure/rate_limits.py`, `onboarding_service()` in `apps/workspaces/bootstrap.py`, onboarding ports in `apps/workspaces/application/ports.py`, and `OnboardingService` in `apps/workspaces/application/onboarding.py`.

## Phase 3: HTTP API & OpenAPI
- [x] **T005**: Implement `apps/workspaces/api/onboarding_views.py`, extend `apps/workspaces/api/serializers.py`, `apps/workspaces/api/transport.py`, and `apps/workspaces/api/urls.py`.
- [x] **T006**: Update `modora/api/openapi.py` and `tests/test_openapi_contract.py` with `/v1/onboarding` and `/v1/onboarding/confirm`.

## Phase 4: Tests & Verification
- [x] **T007**: Write `apps/workspaces/tests/test_onboarding_policy.py` and `apps/workspaces/tests/test_onboarding.py` (including PostgreSQL `TransactionTestCase` concurrent confirm `[200, 409]`).
- [x] **T008**: Run `bash scripts/verify-backend.sh` and update `docs/project-status.md` row P3.06.
