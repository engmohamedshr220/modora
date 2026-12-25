# Implementation Plan: Scoped Customers (P3.05)

**Branch**: `feat/workspaces` | **Spec**: [spec.md](spec.md)

## Architecture & Layer Boundaries

- `apps/customers/domain/customers.py`: Pure Python validators (`normalize_email`, `normalize_phone`, `validate_policy_patch`, `validate_customer_create`, `validate_customer_patch`, `format_etag`, `parse_etag`) with zero Django/DRF/Celery imports.
- `apps/customers/models.py` & `apps/customers/migrations/0001_initial.py`: `CustomerIdentityPolicy` and `Customer` models.
- `apps/customers/application/`: `ports.py`, `customers.py` (`CustomerService` using `lock_workspace()`, `owner_membership_for()`, local `_database_failure()`, `SignedCursorCodec`, `IdempotencyService`, `record_event`).
- `apps/customers/infrastructure/`: `locks.py`, `rate_limits.py` (`CustomerAdmission`).
- `apps/customers/bootstrap.py`: `customer_service()`.
- `apps/customers/api/`: `transport.py`, `serializers.py`, `views.py`, `urls.py`.

## Shared Registry Updates
1. `apps/workspaces/domain/permissions.py`: `READ_CUSTOMERS = "customers:read"`, `WRITE_CUSTOMERS = "customers:write"`.
2. `apps/integrations/domain/credentials.py`, `apps/integrations/models.py`, `apps/integrations/migrations/0007_customer_credential_scopes.py`: `customers:read` (16), `customers:write` (32), `scope_mask` 1..63.
3. `apps/integrations/domain/webhooks.py`: `"customer.created"`, `"customer.updated"`, `"customer_policy.updated"`.
4. `apps/identity/api/session_transport.py`: `is_customers_path()`.
5. `modora/settings.py`, `modora/urls.py`, `modora/api/openapi.py`, `tests/test_openapi_contract.py`, `scripts/verify-backend.sh`.
