# Implementation Plan: Provider Assignments (P3.04)

**Branch**: `feat/workspaces` | **Spec**: [spec.md](spec.md)

## Architecture & Layer Boundaries

- `apps/catalog/domain/providers.py`: Pure Python validators (`validate_membership_id`, `validate_provider_create`, `validate_provider_patch`, `validate_assignment_create`) with zero Django/DRF/Celery imports.
- `apps/catalog/models.py` & `apps/catalog/migrations/0004_provider_assignments.py`: `Provider` and `ProviderAssignment` models with unique constraints and cursor indexes `(workspace, created_at, id)`.
- `apps/catalog/application/providers.py`: `ProviderService` using `lock_workspace()`, `owner_membership_for()`, `active_membership_belongs_to_workspace()` from `apps.workspaces.application.permissions`, local `_database_failure()`, `SignedCursorCodec`, `IdempotencyService`, and `record_event`.
- `apps/catalog/infrastructure/rate_limits.py`: `ProviderAdmission` with `CATALOG_PROVIDER_LIMITS`.
- `apps/catalog/api/provider_views.py`, `serializers.py`, `transport.py`, `urls.py`: Dual-channel HTTP endpoints under `/v1/providers`, `/v1/providers/<uuid:provider_id>`, `/v1/provider_assignments`, `/v1/provider_assignments/<uuid:assignment_id>`.
