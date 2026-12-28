# Tasks — Verified Payment Callbacks & Timeout Reconciliation (P10.02)

**Feature**: `061-payment-callbacks-reconciliation` | **Owner**: `payments-backend`

## Prerequisites

- P10.01 (`060-provider-neutral-checkout`) T001–T012 completed (including `PaymentWebhookEvent` in `apps/payments/models.py`).
- `apps/billing/application/settlement.py` (`lock_billing_record_for_settlement`, `apply_payment_settlement`) available from `billing-backend`.

## Implementation Tasks

- [x] **T001** Implement `apps/payments/application/webhooks.py` (`PaymentWebhookService`):
  - Rate limit via `PAYMENTS_LIMITS["webhook"]` (`source`, `config`).
  - Lookup `MerchantGatewayConfig` by `(provider, config_id)` and decrypt `webhook_secret` outside DB TX.
  - Invoke `adapter.verify_webhook(raw_body, headers, webhook_secret)` outside DB TX.
  - Inside `transaction.atomic()` with lock order `BillingRecord -> PaymentAttempt -> PaymentWebhookEvent`: deduplicate via `PaymentWebhookEvent`, verify `merchant_ref`/`amount_minor`/`currency`/transition, call `apply_payment_settlement`, handle `late_payment_review_required`, and record `payment.succeeded`/`payment.failed` events + audits.
- [x] **T002** Extend `apps/payments/application/payment_service.py` with:
  - `reconcile_attempt(...)`: lock-free `adapter.verify_payment(...)` on the attempt's original `merchant_config`, then atomic settlement/failure application.
  - `resolve_reconciliation(...)`: requires `payments:write`, `If-Match` version check, transitions `late_payment_review_required -> resolved`, records `payment.reconciled` audit.
  - `mark_stale_pending_unknown(now, batch_size=50)` and `reconcile_attempt_system(attempt_id)` for Celery Beat.
- [x] **T003** Create `apps/payments/tasks.py` implementing `@shared_task(name="payments.reconcile_unknown_attempts")` delegating exclusively to `bootstrap.payment_service()`.
- [x] **T004** Add API endpoints in `apps/payments/api/{views.py, serializers.py, urls.py}`:
  - `POST /v1/payment_webhooks/<str:provider>/<uuid:config_id>` (public, CSRF-exempt, raw body passed to application service)
  - `POST /v1/payments/attempts/<uuid:attempt_id>/reconcile`
  - `POST /v1/payments/attempts/<uuid:attempt_id>/resolve_reconciliation`
- [x] **T005** Write and run tests:
  - `apps/payments/tests/test_webhooks_api.py`
  - `apps/payments/tests/test_webhook_concurrency.py` (`TransactionTestCase`)
  - `apps/payments/tests/test_reconciliation.py`
  - **Check**: `pytest apps/payments/tests/test_webhooks_api.py apps/payments/tests/test_webhook_concurrency.py apps/payments/tests/test_reconciliation.py`

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
- External dependency note: live XCash and Easy Cash provider adapters remain intentionally disabled pending official provider API contracts and credentials.
