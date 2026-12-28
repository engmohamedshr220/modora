# Feature Specification — Provider-Neutral Payment Refunds (P10.03)

**Feature ID** `062-payment-refunds`  
**Created** 2026-12-27  
**Status** Ready for implementation  
**Input** P10.03 “Refunds” and Section 7 of `MODORA_CODING_RESTRICTIONS.md`.

## Clarifications

No material product ambiguity blocks implementation. Refunds are persisted as separate `Refund` records linked to one `succeeded` `PaymentAttempt` and strictly bound to that attempt's original `provider` and `merchant_config`. Cumulative non-failed refunds (`pending + succeeded`) for a `PaymentAttempt` MUST NEVER exceed `PaymentAttempt.amount_minor`. Refund authority is restricted to workspace owners (`payments:refund` permission) or explicitly granted `payments:refund` API credentials. Refunding a payment does NOT mutate or delete historical `PaymentAttempt` amounts, nor does it automatically cancel bookings.

## User Scenarios & Testing

### User Story 1 — Issue a full or partial refund for a succeeded payment (Priority P1)

A workspace owner (or `payments:refund` integration) requests a full or partial refund against a `succeeded` `PaymentAttempt` with an `Idempotency-Key`. Modora guards the remaining refundable amount under PostgreSQL row locks, invokes the original gateway adapter outside the DB transaction, records the `Refund`, updates `BillingRecord.refunded_minor`, and emits `payment.refunded`.

**Why this priority** Enables controlled, auditable money return without risking over-refunding or gateway mismatches.

**Independent test** Settle a `sandbox` payment of `25000 EGP`. Issue a partial refund of `10000 EGP` with `Idempotency-Key`, verify `Refund.status == "succeeded"`, `BillingRecord.refunded_minor == 10000`, and `payment.refunded` event. Issue a second refund of `15000 EGP`, verify success. Attempt a third refund of `1 EGP`, verify `409 refund_limit_exceeded`.

1. **Given** a `succeeded` `PaymentAttempt` of `25000 EGP` on `sandbox`, **when** the workspace owner posts `POST /v1/payments/attempts/{id}/refunds` with `amount_minor: 10000` and `Idempotency-Key`, **then** a `Refund` is created, bound to the attempt's original `merchant_config` and `provider`, executed via `SandboxGatewayAdapter.refund_payment(...)` outside any DB lock, settled atomically, and `payment.refunded` event + audit entry are committed.
2. **Given** a receptionist or provider, **when** they attempt to create a refund, **then** the request is denied with `403 forbidden`.
3. **Given** a `PaymentAttempt` in `pending`, `failed`, or `unknown` status, **when** a refund is requested, **then** the request is rejected with `409 invalid_state_transition`.
4. **Given** a `PaymentAttempt` bound to `xcash` or `easy_cash`, **when** a refund is requested, **then** the adapter fails closed with `501 gateway_contract_unverified` and never routes the refund to a different gateway.

### User Story 2 — Prevent concurrent over-refunding and support safe retries (Priority P1)

Two concurrent refund requests target the same `succeeded` `PaymentAttempt` for more than its remaining refundable balance. PostgreSQL row locking ensures at most one succeeds and the cumulative refunded amount never exceeds `PaymentAttempt.amount_minor`.

**Why this priority** Concurrency bugs in refunds cause direct financial loss.

**Independent test** In a PostgreSQL `TransactionTestCase`, launch two threads simultaneously requesting `20000 EGP` refunds on a `25000 EGP` `PaymentAttempt` with distinct `Idempotency-Key`s. Assert exactly one succeeds (`201`) and one fails (`409 refund_limit_exceeded`). Re-submit the winning request with its same `Idempotency-Key`; assert `Idempotent-Replayed: true` and zero duplicate refunds.

### User Story 3 — Inspect refunds for an attempt or workspace (Priority P1)

Authorized staff (`payments:read`) inspect refunds for their workspace or for a specific `PaymentAttempt` with bounded cursor pagination and strict tenant + `ActorScope` isolation.

## Requirements

### Functional Requirements

- **FR-001** — `Refund` MUST be a separate model in `apps/payments/models.py` bound to one `PaymentAttempt` and its original `merchant_config` and `provider` (immutable), storing `internal_reference` (`ref_<uuid_hex>`), nullable `provider_refund_ref` (unique per `(provider, merchant_ref, provider_refund_ref)` when non-null), `amount_minor` (`> 0`), `currency`, `reason_code` (`customer_request | duplicate | late_payment | service_cancelled | other`), `status` (`pending | succeeded | failed`), `failure_code`, and timestamps.
- **FR-002** — Creating a refund MUST require the `payments` entitlement, `payments:refund` permission (owner-only for sessions) or `payments:refund` Bearer scope, mandatory `Idempotency-Key`, and `PAYMENTS_LIMITS["refund"]` Redis rate limiting.
- **FR-003** — Refund reservation MUST lock in strict order `BillingRecord -> PaymentAttempt -> Refund`, verify `attempt.status == "succeeded"`, sum existing `Refund` rows with `status in ("pending", "succeeded")`, and reject with `409 refund_limit_exceeded` if `existing_sum + requested_minor > attempt.amount_minor`.
- **FR-004** — External `adapter.refund_payment(...)` MUST execute strictly outside any DB transaction/lock (3-phase pattern: reserve `Refund(status="pending")` -> call adapter -> finalize `succeeded | failed` + call `apply_refund_settlement` + record `payment.refunded` event & audit).
- **FR-005** — If the `PaymentAttempt` was in `reconciliation_status="late_payment_review_required"` and cumulative succeeded refunds equal `attempt.amount_minor`, refunding does not corrupt `BillingRecord` (whose `paid_minor` was not incremented by the late payment; `apply_refund_settlement` is only called when the original attempt settled into `BillingRecord`, i.e., `reconciliation_status == "none"`).
- **FR-006** — Provide `GET /v1/payments/refunds` and `GET /v1/payments/refunds/{refund_id}` scoped to workspace and actor branch/department scope.

## Success Criteria

- **SC-001** — Full and partial refunds on `sandbox` succeed, update `BillingRecord.refunded_minor`, and emit `payment.refunded` events without PII/secrets.
- **SC-002** — Concurrent PostgreSQL `TransactionTestCase` proves cumulative refunds can never exceed `PaymentAttempt.amount_minor`.
- **SC-003** — Non-owners (receptionist/provider) receive `403 forbidden`; cross-workspace reads/writes receive `404 not_found`; unverified adapters return `501 gateway_contract_unverified`.
