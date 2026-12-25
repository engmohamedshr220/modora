# Tasks: Scoped Customers (P3.05)

## Phase 1: Shared Registries & App Scaffold
- [x] **T001**: Update `apps/workspaces/domain/permissions.py` (`READ_CUSTOMERS`, `WRITE_CUSTOMERS`), `apps/integrations/domain/credentials.py` (`customers:read`: 16, `customers:write`: 32), `apps/integrations/models.py` + `0007_customer_credential_scopes.py` (`scope_mask` 1..63) + `apps/integrations/tests/test_credential_storage.py`, `apps/integrations/domain/webhooks.py` (`customer.*`, `customer_policy.updated`), and `apps/identity/api/session_transport.py` (`is_customers_path`).
- [x] **T002**: Scaffold `apps/customers/` (`__init__.py`, `apps.py`, `models.py`, `migrations/0001_initial.py`), register `CustomersConfig` & rate limits in `modora/settings.py`, mount in `modora/urls.py`, and add `apps.customers.tests` to `scripts/verify-backend.sh`.

## Phase 2: Domain & Application Layers
- [x] **T003**: Implement pure Python domain rules in `apps/customers/domain/customers.py`.
- [x] **T004**: Implement `apps/customers/application/ports.py`, `apps/customers/infrastructure/locks.py`, `apps/customers/infrastructure/rate_limits.py`, `apps/customers/bootstrap.py`, and `apps/customers/application/customers.py`.

## Phase 3: HTTP API & OpenAPI
- [x] **T005**: Implement `apps/customers/api/transport.py`, `apps/customers/api/serializers.py`, `apps/customers/api/views.py`, and `apps/customers/api/urls.py`.
- [x] **T006**: Update `modora/api/openapi.py` and `tests/test_openapi_contract.py` with `/v1/customer_identity_policy`, `/v1/customers`, `/v1/customers/{id}`.

## Phase 4: Tests & Verification
- [x] **T007**: Write `apps/customers/tests/test_customer_policy.py` and `apps/customers/tests/test_customers.py` (including PostgreSQL `TransactionTestCase` I7 concurrency test, policy switch conflict, PII exclusion in events, cross-tenant 404).
- [x] **T008**: Run `bash scripts/verify-backend.sh` and update `docs/project-status.md` row P3.05.
