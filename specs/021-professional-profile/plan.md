# Implementation Plan: Professional Profile Management (P3.01)

**Branch**: `feat/workspaces` | **Spec**: [spec.md](spec.md)

## Architecture & Layer Boundaries

`apps/catalog/` follows Modora's layered DDD modular monolith:
- `apps/catalog/domain/profile.py`: Pure Python validators (`validate_slug`, `validate_bilingual_text`, `validate_profile_patch`, `format_etag`, `parse_etag`) with zero Django/DRF/Celery imports.
- `apps/catalog/models.py` & `apps/catalog/migrations/0001_initial.py`: `ProfessionalProfile` ORM model and PostgreSQL check/unique constraints.
- `apps/catalog/application/ports.py`: Transport-neutral exceptions and `ProfileSnapshot` dataclass.
- `apps/catalog/application/profile.py`: `ProfileService` handling authorization (`memberships_granting`), Redis admission, PostgreSQL transactions + `select_for_update()`, `IdempotencyService`, and `record_event` (`profile.updated`).
- `apps/catalog/infrastructure/rate_limits.py` & `locks.py`: Fail-closed Redis rate limiter and PostgreSQL lock timeout.
- `apps/catalog/bootstrap.py`: Wires `ProfileService` with identity sessions, `ProfileAdmission`, and `PostgresLocks`.
- `apps/catalog/api/`: `urls.py`, `profile_views.py`, `serializers.py`, `transport.py` — HTTP transport, dual-channel auth (Session+CSRF+`Modora-Workspace` or Bearer `catalog:read`/`catalog:write`), RFC 9457 error mapping.

## Shared Registry Updates

1. `apps/workspaces/domain/permissions.py`: Add `READ_PROFILE = "profile:read"` and `WRITE_PROFILE = "profile:write"` granted to `owner`.
2. `apps/integrations/domain/credentials.py`: Extend `SCOPE_BITS` with `catalog:read: 4` and `catalog:write: 8` (`scope_mask` 1..15).
3. `apps/integrations/models.py` + `apps/integrations/migrations/0006_catalog_credential_scopes.py`: Update `api_cred_valid_scopes` constraint to `scope_mask__gte=1, scope_mask__lte=15`.
4. `apps/integrations/domain/webhooks.py`: Add `"profile.updated"` to `ALLOWED_EVENT_TYPES`.
5. `modora/settings.py`, `modora/urls.py`, `modora/api/openapi.py`, `tests/test_openapi_contract.py`, `scripts/verify-backend.sh`.

## Entitlement Note

Solo owners can draft and edit their profile immediately after workspace creation (`profile:read` / `profile:write` owner permissions). Strict `professional_profile` module entitlement gating is reserved for `POST /v1/profile/publish` in P3.07.
