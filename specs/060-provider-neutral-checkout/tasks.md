# Tasks — Provider-Neutral Payment Initiation & Gateway Abstraction (P10.01)

**Feature**: `060-provider-neutral-checkout` | **Owner**: `payments-backend` (plus `platform-wiring` prerequisites)

## Prerequisites (Owned by `platform-wiring`)

- [x] **T001** [platform-wiring] Add `apps.billing.apps.BillingConfig` and `apps.payments.apps.PaymentsConfig` to `INSTALLED_APPS`, `apps.payments.tasks` to `CELERY_IMPORTS`, `payments-reconcile-unknown-sweep` to `CELERY_BEAT_SCHEDULE`, `PAYMENT_GATEWAY_SECRET_KEY`, `PAYMENTS_SANDBOX_ENABLED`, `BILLING_RATE_NAMESPACE`/`BILLING_LIMITS`, and `PAYMENTS_RATE_NAMESPACE`/`PAYMENTS_LIMITS` in `modora/settings.py`, plus URL includes in `modora/urls.py`.
- [x] **T002** [platform-wiring] Add `BILLING` and `PAYMENTS` module entitlements in `apps/workspaces/domain/entitlements.py` & `application/entitlements.py`; add `billing:read`, `billing:write`, `payments:read`, `payments:write`, `payments:refund` in `apps/workspaces/domain/permissions.py`; add the 12 P10 audit actions and `record_billing_audit`/`record_payment_audit` in `apps/workspaces/domain/audit.py` & `application/audit.py`; create `apps/workspaces/migrations/0016_billing_payments_entitlements_and_audit.py`.
- [x] **T003** [platform-wiring] Add `BILLING_READ` (`2^25`), `BILLING_WRITE` (`2^26`), `PAYMENTS_READ` (`2^27`), `PAYMENTS_WRITE` (`2^28`), `PAYMENTS_REFUND` (`2^29`) scope bits (max mask `1073741823`) in `apps/integrations/domain/credentials.py`, `models.py`, and `apps/integrations/migrations/0019_billing_payments_credential_scopes.py`; add P10 event types (`billing_record.issued`, `billing_record.voided`, `payment.initiated`, `payment.succeeded`, `payment.failed`, `payment.refunded`) in `apps/integrations/domain/webhooks.py` and recorders in `apps/integrations/application/events.py`.
  - **Check**: `pytest apps/workspaces/tests/ apps/integrations/tests/test_credential_policy.py apps/integrations/tests/test_credential_storage.py`

## Phase 1 — Payments App Scaffold & Pure Domain (Owned by `payments-backend`)

- [x] **T004** Scaffold `apps/payments/apps.py`, `apps/payments/__init__.py`, and pure domain modules:
  - `apps/payments/domain/errors.py`: `PaymentError`, `GatewayContractUnverifiedError`, `GatewayDisabledError`, `GatewayTimeoutError`, `GatewayRejectedError`, `InvalidPaymentTransitionError`, `ReconciliationRequiredError`, `PaymentConfigNotFoundError`, `PaymentAttemptNotFoundError`.
  - `apps/payments/domain/gateway.py`: `PaymentGateway` `Protocol`, `GatewayCapability`, `CheckoutRequest`, `CheckoutResult`, `VerifyRequest`, `VerifyResult`, `RefundRequest`, `RefundResult`, `VerifiedWebhookEvent`.
  - `apps/payments/domain/transitions.py`: pure `PaymentAttempt` state machine (`pending -> succeeded | failed | unknown`, `unknown -> succeeded | failed`) and validation helpers.
  - **Check**: `python -c "import apps.payments.domain.gateway, apps.payments.domain.transitions"` succeeds without Django setup.

- [x] **T005** Create `apps/payments/models.py` (`MerchantGatewayConfig`, `PaymentAttempt`, plus `PaymentWebhookEvent` and `Refund` models for unified `0001_initial.py` migration) and generate `apps/payments/migrations/0001_initial.py`.
  - **Check**: `python manage.py makemigrations --check --dry-run`

## Phase 2 — Gateways & Infrastructure (Owned by `payments-backend`)

- [x] **T006** Implement `apps/payments/infrastructure/secret_store.py` (Fernet encryption/decryption using `settings.PAYMENT_GATEWAY_SECRET_KEY`, failing closed if key missing) and `apps/payments/infrastructure/rate_limit.py` (wrapping `SharedRateLimiter`).
- [x] **T007** [P] Implement `apps/payments/gateways/sandbox.py` (`SandboxGatewayAdapter`: `provider_code="sandbox"`, `supported_capabilities=frozenset({"checkout", "verify", "refund", "webhook"})`, `verification_status="sandbox_verified"`, gated by `settings.PAYMENTS_SANDBOX_ENABLED`, HMAC-SHA256 webhook verification with `hmac.compare_digest`).
- [x] **T008** [P] Implement `apps/payments/gateways/xcash.py` (`XCashAdapter`) and `apps/payments/gateways/easy_cash.py` (`EasyCashAdapter`): `supported_capabilities=frozenset()`, `verification_status="unverified_pending_official_docs"`, raising `GatewayContractUnverifiedError` on all calls.
- [x] **T009** Implement `apps/payments/gateways/registry.py` (`GatewayRegistry`) resolving adapters by `provider_code` and exposing provider capability catalog.
  - **Check**: `pytest apps/payments/tests/test_domain_gateway.py`

## Phase 3 — Application Services, Wiring & API (Owned by `payments-backend`)

- [x] **T010** Implement `apps/payments/application/gateway_configs.py` (`GatewayConfigService`: owner-only create/update/deactivate, secret encryption, `payment_gateway.configured` audit, list/detail without plaintext secrets).
- [x] **T011** Implement `apps/payments/application/payment_service.py` (`PaymentService` + `PaymentReference` with `.pay()`): 3-phase lock-free external checkout initiation, `apps/billing/application/settlement.py` integration, `IdempotencyService`, `reconciliation_required` guard, `payment.initiated` event/audit, and paginated `list_attempts` / `get_attempt` selectors.
- [x] **T012** Wire `apps/payments/bootstrap.py` and implement `apps/payments/api/{errors.py, serializers.py, views.py, urls.py}` for `/v1/payment_gateways`, `/v1/payment_gateways/{id}`, `/v1/payments/checkout`, `/v1/payments/attempts`, and `/v1/payments/attempts/{id}`. Verify zero `domain`/`models`/`gateways` imports in `apps/payments/api/`.
  - **Check**: `pytest apps/payments/tests/test_checkout_api.py apps/payments/tests/test_checkout_concurrency.py`

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
- External dependency note: live XCash and Easy Cash provider adapters remain intentionally disabled pending official provider API contracts and credentials.
