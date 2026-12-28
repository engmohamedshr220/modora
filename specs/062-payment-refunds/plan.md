# Implementation Plan: Provider-Neutral Payment Refunds

**Feature**: `062-payment-refunds` (P10.03) | **Branch**: `feat/payments-billing` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Implement `Refund` persistence (included in `apps/payments/migrations/0001_initial.py`), pure refund validation rules in `apps/payments/domain/transitions.py`, 3-phase lock-free `RefundService` in `apps/payments/application/refunds.py`, `SandboxGatewayAdapter.refund_payment(...)`, `XCashAdapter`/`EasyCashAdapter` fail-closed `refund_payment(...)`, and `/v1/payments/attempts/{id}/refunds` + `/v1/payments/refunds` APIs.

## Technical Context

- **3-Phase Lock-Free Refund Flow**:
  1. **Phase 1 (Short DB TX)**: Acquire locks in order `BillingRecord -> PaymentAttempt`. Verify `attempt.status == "succeeded"`, verify `adapter.supports("refund")` (fail closed with `501 gateway_contract_unverified` before creating a pending refund if adapter is unverified), compute `reserved_sum = sum(Refund.amount_minor where status in ("pending", "succeeded"))`, assert `reserved_sum + amount_minor <= attempt.amount_minor` (else `409 refund_limit_exceeded`), insert `Refund(status="pending", internal_reference=f"ref_{uuid4().hex}")`. Commit & release DB locks.
  2. **Phase 2 (No DB TX / No Locks)**: Decrypt credentials for `attempt.merchant_config` and call `adapter.refund_payment(RefundRequest(...))`.
  3. **Phase 3 (Short DB TX)**: Lock `BillingRecord -> PaymentAttempt -> Refund`.
     - On `succeeded`: set `Refund.status = "succeeded"`, `provider_refund_ref`, `settled_at`. If `attempt.reconciliation_status == "none"` (i.e., it had been applied to `BillingRecord.paid_minor`), call `apply_refund_settlement(...)` on `apps/billing/application/settlement.py`. Record `payment.refunded` integration event + `payment.refunded` audit entry.
     - On `failed`: set `Refund.status = "failed"`, `failure_code`, `failed_at` (releasing the reserved refundable balance for future attempts).
- **Idempotency**: `IdempotencyService` with operation `"payments.refund.create"`.

## Data Model (`apps/payments/models.py`, included in `0001_initial.py`)

### `Refund`
- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)`
- `payment_attempt`: `ForeignKey(PaymentAttempt, on_delete=models.PROTECT, related_name="refunds")`
- `billing_record_id`: `UUIDField(db_index=True)`
- `merchant_config`: `ForeignKey(MerchantGatewayConfig, on_delete=models.PROTECT)`
- `provider`: `CharField(max_length=32)` (copied from `PaymentAttempt`, immutable)
- `merchant_ref`: `CharField(max_length=128)` (copied from `PaymentAttempt`, immutable)
- `internal_reference`: `CharField(max_length=64, unique=True)` (`ref_<32-hex>`)
- `provider_refund_ref`: `CharField(max_length=128, null=True, blank=True)`
- `amount_minor`: `BigIntegerField()` (check `amount_minor__gt=0`)
- `currency`: `CharField(max_length=3)` (copied from `PaymentAttempt`, immutable)
- `reason_code`: `CharField(max_length=32)` (`customer_request | duplicate | late_payment | service_cancelled | other`)
- `status`: `CharField(max_length=16)` (`pending | succeeded | failed`)
- `failure_code`: `CharField(max_length=64, null=True, blank=True)`
- `branch_id`, `department_id`: `UUIDField(null=True, blank=True)`
- `created_at`, `updated_at`, `settled_at` (null), `failed_at` (null): `DateTimeField()`
- **Constraints**:
  - `UniqueConstraint(fields=["provider", "merchant_ref", "provider_refund_ref"], condition=Q(provider_refund_ref__isnull=False), name="pay_refund_unique_provider_ref")`
  - `CheckConstraint(condition=Q(amount_minor__gt=0), name="pay_refund_positive_amount")`
  - `CheckConstraint(condition=Q(status__in=["pending", "succeeded", "failed"]), name="pay_refund_valid_status")`
  - `CheckConstraint(condition=Q(reason_code__in=["customer_request", "duplicate", "late_payment", "service_cancelled", "other"]), name="pay_refund_valid_reason")`

## Verification Plan

- API & RBAC tests (`apps/payments/tests/test_refunds_api.py`): full refund, partial refunds, over-refund rejection (`409 refund_limit_exceeded`), non-owner `403`, non-succeeded attempt `409`, late-payment refund (does not underflow `BillingRecord.paid_minor`), unverified adapter `501`.
- Concurrency tests (`apps/payments/tests/test_refund_concurrency.py`, `TransactionTestCase`): two concurrent partial refunds exceeding total -> exactly one succeeds; identical `Idempotency-Key` replay -> `Idempotent-Replayed: true`.
