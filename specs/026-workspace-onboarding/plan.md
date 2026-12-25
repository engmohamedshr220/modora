# Implementation Plan: Workspace Onboarding (P3.06)

**Branch**: `feat/workspaces` | **Spec**: [spec.md](spec.md)

## Architecture & Layer Boundaries

- `apps/workspaces/domain/onboarding.py`: Pure Python validators (`validate_onboarding_patch`, `validate_onboarding_confirm`, `format_etag`, `parse_etag`) reusing `is_known_module` from `apps.workspaces.domain.entitlements`.
- `apps/workspaces/models.py` & `apps/workspaces/migrations/0004_workspace_onboarding.py`: `WorkspaceOnboarding` model with check constraints.
- `apps/workspaces/application/onboarding.py`: `OnboardingService` using `owner_membership_for(..., lock=True)`, `database_failure`, `IdempotencyService`, `WorkspaceEntitlement`, and `record_event`.
- `apps/workspaces/infrastructure/rate_limits.py` & `apps/workspaces/bootstrap.py`: `OnboardingAdmission` and `onboarding_service()`.
- `apps/workspaces/api/onboarding_views.py`, `serializers.py`, `transport.py`, `urls.py`: Session+CSRF+`Modora-Workspace` endpoints under `/v1/onboarding` and `/v1/onboarding/confirm`.
