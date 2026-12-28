# Tasks — Provider-Neutral Payment Refunds (P10.03)

**Feature**: `062-payment-refunds` | **Owner**: `payments-backend`

## Prerequisites

- P10.01 (`060-provider-neutral-checkout`) and P10.02 (`061-payment-callbacks-reconciliation`) completed.
- `apps/billing/application/settlement.py:apply_refund_settlement` available from `billing-backend`.

## Implementation Tasks

- [x] **T001** Add pure refund validation helpers (`validate_refund_amount`, `REFUND_REASON_CODES`, `REFUND_STATUSES`, `can_transition_refund`) to `apps/payments/domain/transitions.py` and `RefundLimitExceededError` / `RefundNotFoundError` to `apps/payments/domain/errors.py`.
- [x] **T002** Implement `apps/payments/application/refunds.py` (`RefundService`):
  - `create_refund(...)`: enforces `payments` entitlement, `payments:refund` permission/scope, `PAYMENTS_LIMITS["refund"]`, `IdempotencyService`, 3-phase lock-free refund flow (`BillingRecord -> PaymentAttempt -> Refund`), `apply_refund_settlement` when applicable, `payment.refunded` event + audit.
  - `list_refunds(...)` and `get_refund(...)`: bounded cursor pagination (`limit` default 25, max 100), scoped to workspace and `ActorScope`.
- [x] **T003** Wire `RefundService` in `apps/payments/bootstrap.py` and add refund endpoints in `apps/payments/api/{views.py, serializers.py, urls.py}`:
  - `POST /v1/payments/attempts/<uuid:attempt_id>/refunds`
  - `GET /v1/payments/refunds`
  - `GET /v1/payments/refunds/<uuid:refund_id>`
- [x] **T004** Write and run tests:
  - `apps/payments/tests/test_refunds_api.py`
  - `apps/payments/tests/test_refund_concurrency.py` (`TransactionTestCase`)
  - **Check**: `pytest apps/payments/tests/test_refunds_api.py apps/payments/tests/test_refund_concurrency.py`

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
- External dependency note: live XCash and Easy Cash provider adapters remain intentionally disabled pending official provider API contracts and credentials.
