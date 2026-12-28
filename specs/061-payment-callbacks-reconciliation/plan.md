# Implementation Plan: Verified Payment Callbacks & Timeout Reconciliation

**Feature**: `061-payment-callbacks-reconciliation` (P10.02) | **Branch**: `feat/payments-billing` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Add verified inbound provider webhook ingestion (`POST /v1/payment_webhooks/{provider}/{config_id}`), durable PostgreSQL deduplication (`PaymentWebhookEvent`), atomic settlement into `apps/billing` via `apply_payment_settlement`, explicit late-payment flagging (`late_payment_review_required`), manual reconciliation & resolution endpoints, and a lock-free Celery Beat sweep (`payments.reconcile_unknown_attempts`).

## Technical Context

- **Webhook Verification**: Delegated exclusively to `adapter.verify_webhook(raw_body, headers, webhook_secret)` inside `apps/payments/gateways/<provider>.py`. For `SandboxGatewayAdapter`, uses `X-Modora-Sandbox-Signature: sha256=<hex>` verified via `hmac.compare_digest(expected, provided)`.
- **Deduplication**: `PaymentWebhookEvent` table in `apps/payments/models.py` with `UniqueConstraint(fields=["provider", "merchant_ref", "event_id"], name="pay_wh_event_unique_id")`.
- **Transaction & Lock Order**:
  1. Outside DB TX: load `MerchantGatewayConfig` by `(provider, config_id)` (active or inactive — even if deactivated after checkout, existing attempts must still be able to settle if config exists!), decrypt `webhook_secret`, call `adapter.verify_webhook(...)` to obtain `VerifiedWebhookEvent`.
  2. Inside `transaction.atomic()`:
     - Locate `PaymentAttempt` by `(workspace_id, provider, merchant_ref, internal_reference)` (or `provider_tx_ref`).
     - Lock `BillingRecord` via `lock_billing_record_for_settlement(...)`.
     - Lock `PaymentAttempt` via `select_for_update()`.
     - Insert `PaymentWebhookEvent` inside nested savepoint; on `IntegrityError`, return deduplicated `200 OK` without mutating state.
     - Verify `merchant_ref`, `amount_minor == attempt.amount_minor`, `currency == attempt.currency`, and transition validity (`attempt.status in ("pending", "unknown")`).
     - If verified `succeeded`: call `apply_payment_settlement(...)`. If `result.late_payment`, set `attempt.reconciliation_status = "late_payment_review_required"` and record `payment.late_flagged` audit; else record `payment.succeeded` audit. Record `payment.succeeded` integration event.
     - If verified `failed`: transition `attempt.status = "failed"`, `failure_code`, `failed_at`, record `payment.failed` audit + integration event.
- **Celery Task (`apps/payments/tasks.py`)**:
  - `reconcile_unknown_attempts` (`name="payments.reconcile_unknown_attempts"`):
    - Step 1 (short TX): Mark up to 50 stale `pending` attempts (`initiated_at <= now - PAYMENTS_TIMEOUT_UNKNOWN_SECONDS`) as `unknown`.
    - Step 2: Fetch up to 50 `unknown` attempt IDs whose provider supports `"verify"`.
    - Step 3: For each ID, call `PaymentService.reconcile_attempt_system(attempt_id)` which performs `adapter.verify_payment(...)` outside any DB TX, then opens a short TX to apply the verified result.

## Data Model Additions (`apps/payments/models.py`, included in `0001_initial.py`)

### `PaymentWebhookEvent`
- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)`
- `merchant_config`: `ForeignKey(MerchantGatewayConfig, on_delete=models.PROTECT)`
- `payment_attempt`: `ForeignKey(PaymentAttempt, on_delete=models.PROTECT, null=True, blank=True)`
- `provider`: `CharField(max_length=32)`
- `merchant_ref`: `CharField(max_length=128)`
- `event_id`: `CharField(max_length=128)`
- `event_type`: `CharField(max_length=64)`
- `processing_outcome`: `CharField(max_length=32)` (`applied | ignored_terminal | late_payment_flagged | rejected_mismatch`)
- `received_at`: `DateTimeField()`
- **Constraints**:
  - `UniqueConstraint(fields=["provider", "merchant_ref", "event_id"], name="pay_wh_event_unique_id")`
  - `CheckConstraint(condition=Q(processing_outcome__in=["applied", "ignored_terminal", "late_payment_flagged", "rejected_mismatch"]), name="pay_wh_valid_outcome")`

## Verification Plan

- Webhook & deduplication tests (`apps/payments/tests/test_webhooks_api.py`): valid signed success/failure, bad signature (`401`), amount/currency/merchant mismatch (`400`), out-of-order terminal preservation, late payment on voided billing record.
- Concurrency tests (`apps/payments/tests/test_webhook_concurrency.py`, `TransactionTestCase`): concurrent identical webhook deliveries -> single `BillingRecord` settlement and single `payment.succeeded` event.
- Reconciliation tests (`apps/payments/tests/test_reconciliation.py`): manual reconcile, `resolve_reconciliation`, stale pending -> `unknown` sweep, `XCashAdapter`/`EasyCashAdapter` fail-closed `501`.
