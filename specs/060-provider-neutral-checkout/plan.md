# Implementation Plan: Provider-Neutral Payment Initiation & Gateway Abstraction

**Feature**: `060-provider-neutral-checkout` (P10.01) | **Branch**: `feat/payments-billing` (shared P10 branch) | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Introduce `apps/payments` implementing Modora's Strategy + Adapter payment gateway architecture (`PaymentService -> PaymentReference -> PaymentGateway -> SandboxGatewayAdapter | XCashAdapter | EasyCashAdapter`), Fernet-encrypted `MerchantGatewayConfig`, immutable `PaymentAttempt`, durable caller-scoped idempotency, Redis rate limiting, and dual-channel `/v1` APIs. Keep `apps/billing` completely decoupled from gateway payloads by reading payable state exclusively via `apps/billing/application/settlement.py`.

## Technical Context

- **Runtime**: Python 3.12, Django 5.2, DRF, PostgreSQL, Redis, Celery; React + TypeScript + Vite frontend.
- **Persistence**: New Django app `apps/payments` (`apps/payments/models.py`, `apps/payments/migrations/0001_initial.py`).
- **Encryption**: Fernet (`cryptography.fernet.Fernet`) via `settings.PAYMENT_GATEWAY_SECRET_KEY` inside `apps/payments/infrastructure/secret_store.py`, matching `apps/integrations/infrastructure/webhooks.py`.
- **Rate Limiting**: `SharedRateLimiter` (`modora/redis_admission.py`) with `PAYMENTS_RATE_NAMESPACE = "modora:payments:v1"` and `PAYMENTS_LIMITS`.
- **Idempotency**: `apps/integrations/application/idempotency.py` (`IdempotencyService`) with operation `"payments.checkout.initiate"`.
- **External I/O Isolation**: Checkout uses a 3-phase pattern:
  1. **Phase 1 (Short DB TX)**: Acquire locks in order `BillingRecord -> PaymentAttempt`, validate billing status (`issued | partially_paid`), verify no `unknown` attempt exists for the billing record, verify active `MerchantGatewayConfig`, compute server-side `amount_minor` and `currency`, persist `PaymentAttempt(status="pending")` with unique `internal_reference`. Commit & release all DB locks.
  2. **Phase 2 (No DB TX / No Locks)**: Call `gateway.initiate_checkout(request)` via `GatewayRegistry`. Translate provider errors into normalized domain errors (`GatewayContractUnverifiedError`, `GatewayTimeoutError`, `GatewayRejectedError`).
  3. **Phase 3 (Short DB TX)**: Lock `PaymentAttempt`, update `provider_tx_ref` / `checkout_url` (or mark `failed`/`unknown` on rejection/timeout), record `payment.initiated` (or `payment.failed`) event + audit entry, finalize idempotency receipt.

## Architecture and Layer Boundaries

| Layer | Package / Files | Allowed Dependencies |
| --- | --- | --- |
| Domain | `apps/payments/domain/models.py`, `apps/payments/domain/transitions.py`, `apps/payments/domain/errors.py`, `apps/payments/domain/gateway.py` | Python stdlib only (`dataclasses`, `typing.Protocol`, `enum`, `decimal`, `re`). Zero Django/DRF/SDK imports. |
| Application | `apps/payments/application/payment_service.py`, `apps/payments/application/gateway_configs.py`, `apps/payments/application/selectors.py`, `apps/payments/application/ports.py` | `apps/payments/domain`, `apps/payments/models`, `apps/billing/application/settlement.py`, `apps/workspaces/application/{permissions,entitlements,audit}.py`, `apps/integrations/application/{idempotency,events}.py`. |
| Gateways / Infrastructure | `apps/payments/gateways/registry.py`, `apps/payments/gateways/sandbox.py`, `apps/payments/gateways/xcash.py`, `apps/payments/gateways/easy_cash.py`, `apps/payments/infrastructure/secret_store.py`, `apps/payments/infrastructure/rate_limit.py` | `apps/payments/domain`, `apps/payments/application/ports`, `cryptography`, `hmac`, `hashlib`, `modora/redis_admission.py`. |
| Wiring | `apps/payments/bootstrap.py` | Binds `GatewayRegistry`, `FernetGatewaySecretStore`, `PaymentService`, `GatewayConfigService`, `PaymentRateLimiter`. |
| API | `apps/payments/api/views.py`, `apps/payments/api/serializers.py`, `apps/payments/api/urls.py`, `apps/payments/api/errors.py` | `apps/payments/bootstrap.py` and `apps/payments/application/*` DTOs/exceptions ONLY. Never imports `domain`, `models`, or `gateways`. |

## Data Model (`apps/payments/models.py`)

### `MerchantGatewayConfig`
- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)`
- `provider`: `CharField(max_length=32)` — check `provider__in=["sandbox", "xcash", "easy_cash"]`
- `merchant_ref`: `CharField(max_length=128)`
- `label`: `CharField(max_length=80)`
- `is_active`: `BooleanField(default=True)`
- `is_default`: `BooleanField(default=False)`
- `encrypted_credentials`: `TextField()` (Fernet ciphertext of JSON credentials dict)
- `encrypted_webhook_secret`: `TextField()` (Fernet ciphertext of webhook signing secret)
- `webhook_secret_prefix`: `CharField(max_length=16)` (non-sensitive display prefix, e.g. first 8 chars)
- `version`: `PositiveIntegerField(default=1)`
- `created_at`, `updated_at`: `DateTimeField()`
- **Constraints**:
  - `UniqueConstraint(fields=["workspace", "provider", "merchant_ref"], name="pay_gw_cfg_unique_merchant")`
  - `UniqueConstraint(fields=["workspace"], condition=Q(is_default=True, is_active=True), name="pay_gw_cfg_one_default")`
  - `CheckConstraint(condition=Q(provider__in=["sandbox", "xcash", "easy_cash"]), name="pay_gw_cfg_valid_provider")`
  - `CheckConstraint(condition=Q(version__gte=1), name="pay_gw_cfg_positive_version")`

### `PaymentAttempt`
- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)`
- `billing_record_id`: `UUIDField(db_index=True)` (cross-module UUID reference; validated via `apps/billing/application/settlement.py`, never a direct ORM join across apps)
- `merchant_config`: `ForeignKey(MerchantGatewayConfig, on_delete=models.PROTECT)`
- `provider`: `CharField(max_length=32)` (copied at creation, immutable)
- `merchant_ref`: `CharField(max_length=128)` (copied at creation, immutable)
- `internal_reference`: `CharField(max_length=64, unique=True)` (`pay_<32-hex>`)
- `provider_tx_ref`: `CharField(max_length=128, null=True, blank=True)`
- `amount_minor`: `BigIntegerField()` (check `amount_minor__gt=0`, immutable)
- `currency`: `CharField(max_length=3)` (ISO 4217 uppercase, immutable)
- `status`: `CharField(max_length=16)` (`pending | succeeded | failed | unknown`)
- `reconciliation_status`: `CharField(max_length=32, default="none")` (`none | late_payment_review_required | resolved`)
- `checkout_url`: `URLField(max_length=2048, null=True, blank=True)`
- `failure_code`: `CharField(max_length=64, null=True, blank=True)`
- `branch_id`: `UUIDField(null=True, blank=True)` (copied from `BillingRecord` snapshot for `ActorScope` filtering)
- `department_id`: `UUIDField(null=True, blank=True)`
- `version`: `PositiveIntegerField(default=1)`
- `initiated_at`, `settled_at` (null), `failed_at` (null), `created_at`, `updated_at`: `DateTimeField()`
- **Constraints**:
  - `UniqueConstraint(fields=["provider", "merchant_ref", "provider_tx_ref"], condition=Q(provider_tx_ref__isnull=False), name="pay_attempt_unique_provider_tx")`
  - `CheckConstraint(condition=Q(amount_minor__gt=0), name="pay_attempt_positive_amount")`
  - `CheckConstraint(condition=Q(status__in=["pending", "succeeded", "failed", "unknown"]), name="pay_attempt_valid_status")`
  - `CheckConstraint(condition=Q(reconciliation_status__in=["none", "late_payment_review_required", "resolved"]), name="pay_attempt_valid_reconciliation")`
- **Indexes**:
  - `Index(fields=["workspace", "billing_record_id", "-created_at"], name="pay_attempt_ws_bill_idx")`
  - `Index(fields=["workspace", "-created_at", "-id"], name="pay_attempt_ws_order_idx")`
  - `Index(fields=["status", "initiated_at"], name="pay_attempt_status_init_idx")`

## Lock Ordering

`Workspace -> BillingRecord -> PaymentAttempt -> Refund -> PaymentWebhookEvent`

## Verification Plan

- Unit tests (`apps/payments/tests/test_domain_gateway.py`): pure domain transitions, `PaymentGateway` capability declarations, `XCashAdapter`/`EasyCashAdapter` fail-closed behavior, `SandboxGatewayAdapter` checkout & HMAC signing.
- API & security tests (`apps/payments/tests/test_checkout_api.py`): RBAC (owner-only config, owner/receptionist checkout, provider read-only), `payments` entitlement gate, Bearer credential scopes, secret non-disclosure, cross-tenant `404`, `reconciliation_required` block.
- Concurrency tests (`apps/payments/tests/test_checkout_concurrency.py`, `TransactionTestCase`): concurrent idempotent checkout retries and `idempotency_key_reused`.
