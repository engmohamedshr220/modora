# Implementation Plan: Public Profile Publishing (P3.07)

**Branch**: `feat/workspaces` | **Spec**: [spec.md](spec.md)

## Architecture & Layer Boundaries

- `apps/catalog/domain/publishing.py`: Pure Python validators (`validate_publishable`, `validate_public_slug`) with zero Django/DRF/Celery imports.
- `apps/catalog/application/publishing.py`: `PublishingService` using `owner_membership_for()`, `lock_workspace()`, `require_module_access(workspace_id, PROFESSIONAL_PROFILE)`, local `_database_failure()`, `IdempotencyService`, and `record_event`.
- `apps/catalog/infrastructure/rate_limits.py` & `apps/catalog/bootstrap.py`: `PublicProfileAdmission` and `publishing_service()`.
- `apps/catalog/api/publishing_views.py` & `apps/catalog/api/urls.py`: Endpoints `/v1/profile/preview`, `/v1/profile/publish`, `/v1/profile/unpublish`, `/v1/public/profiles/<str:slug>`.
