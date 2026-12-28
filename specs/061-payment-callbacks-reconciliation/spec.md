# Feature Specification — Verified Payment Callbacks & Timeout Reconciliation (P10.02)

**Feature ID** `061-payment-callbacks-reconciliation`  
**Created** 2026-12-27  
**Status** Ready for implementation  
**Input** P10.02 “Payment callbacks, deduplication, and reconciliation” and Section 7 of `MODORA_CODING_RESTRICTIONS.md`.

## Clarifications

No material product ambiguity blocks implementation. Provider callbacks arrive at an unauthenticated public endpoint scoped to `(provider, config_id)` and MUST pass cryptographic signature verification (constant-time comparison), merchant match, internal reference match, exact amount & currency match, durable event deduplication, and valid state transition checks before mutating any state. Late payments arriving for voided or already-settled billing records (or expired/cancelled bookings) MUST NEVER auto-confirm expired inventory or un-void a billing record; they are recorded as `succeeded` with `reconciliation_status="late_payment_review_required"` and audited for manual operator resolution.

## User Scenarios & Testing

### User Story 1 — Process verified provider payment webhooks safely (Priority P1)

A payment provider delivers a signed callback (`payment.succeeded` or `payment.failed`) to Modora's public webhook receiver. Modora verifies authenticity, deduplicates repeats, verifies amount/currency/merchant/reference, updates the `PaymentAttempt`, and settles the `BillingRecord` in one atomic transaction.

**Why this priority** Verified callbacks are the authoritative settlement signal, replacing untrusted browser redirects.

**Independent test** Initiate a `sandbox` checkout for `25000 EGP`, POST an HMAC-SHA256-signed callback with `status="succeeded"` to `POST /v1/payment_webhooks/sandbox/{config_id}`, verify `200 OK`, `PaymentAttempt.status == "succeeded"`, `BillingRecord.status == "paid"`, `BillingRecord.paid_minor == 25000`, and one `payment.succeeded` integration event. Re-send the identical webhook and verify `200 OK` (`duplicate: true`) with zero duplicate state mutations or events.

1. **Given** a `pending` `PaymentAttempt` and a valid HMAC-SHA256-signed `sandbox` callback matching merchant, internal reference, amount, and currency, **when** delivered to `POST /v1/payment_webhooks/sandbox/{config_id}`, **then** the `PaymentWebhookEvent` is durably recorded, `PaymentAttempt` transitions `pending -> succeeded`, `BillingRecord` updates via `apply_payment_settlement`, and `payment.succeeded` event + audit entry are committed atomically.
2. **Given** a webhook with an invalid signature, tampered body, mismatched amount, mismatched currency, or mismatched merchant, **when** delivered, **then** the endpoint rejects it (`401 invalid_webhook_signature` or `400 webhook_payload_mismatch`), leaves `PaymentAttempt` and `BillingRecord` untouched, and emits zero events.
3. **Given** a duplicate webhook with the same `(provider, merchant_ref, event_id)` delivered concurrently or sequentially, **when** processed, **then** exactly one transition and one integration event occur and subsequent deliveries return `200 OK` (`deduplicated: true`).
4. **Given** an out-of-order `failed` webhook arriving after `succeeded` (or `succeeded` after `failed`), **when** processed, **then** the terminal state is preserved, no state overwrite occurs, and the webhook is logged as ignored/conflict without corrupting settlement.

### User Story 2 — Handle late payments without auto-confirming expired or voided records (Priority P1)

A provider callback reports `succeeded` after the associated `BillingRecord` was voided (or already fully paid / its linked booking expired). Modora records that funds were captured without un-voiding the billing record or confirming expired inventory.

**Why this priority** Prevents silent double-booking or resurrection of voided invoices while preserving financial truth for refund/manual review.

**Independent test** Create & issue a `BillingRecord`, initiate checkout (`pending`), void the `BillingRecord`, then deliver a signed `succeeded` webhook for that attempt. Verify `PaymentAttempt.status == "succeeded"`, `PaymentAttempt.reconciliation_status == "late_payment_review_required"`, `BillingRecord.status == "void"` (unchanged), and `payment.late_flagged` audit entry is recorded.

1. **Given** a `pending` or `unknown` `PaymentAttempt` whose `BillingRecord` is now `void` or has insufficient remaining balance (`paid_minor + amount_minor > total_minor`), **when** a verified `succeeded` callback arrives, **then** `PaymentAttempt` transitions to `succeeded` with `reconciliation_status="late_payment_review_required"`, `BillingRecord` stays untouched, and `payment.late_flagged` audit + `payment.succeeded` event (carrying `reconciliation_status`) are recorded.
2. **Given** a `late_payment_review_required` attempt, **when** an authorized operator resolves it after manual review (or after issuing a refund in P10.03), **then** `reconciliation_status` transitions to `resolved` with an audit entry `payment.reconciled`.

### User Story 3 — Reconcile timed-out or unknown payment attempts (Priority P1)

When a checkout callback never arrives within `PAYMENTS_TIMEOUT_UNKNOWN_SECONDS`, a Celery Beat sweep marks stale `pending` attempts `unknown` and reconciles them against the original gateway/merchant without holding DB locks during external calls. Operators can also trigger manual reconciliation on a specific `pending` or `unknown` attempt.

**Why this priority** Resolves uncertain outcomes before allowing any new charge, preventing double billing.

**Independent test** Transition a `pending` `PaymentAttempt` to `unknown` (or trigger `POST /v1/payments/attempts/{id}/reconcile`), verify the service queries `SandboxGatewayAdapter.verify_payment(...)` outside any DB lock using the attempt's original `merchant_config`, and applies the verified `succeeded` or `failed` outcome atomically.

1. **Given** a `pending` or `unknown` `PaymentAttempt` bound to `sandbox`, **when** an authorized operator calls `POST /v1/payments/attempts/{id}/reconcile`, **then** `PaymentService` invokes `verify_payment` on the original adapter outside any DB transaction, then atomically applies the verified outcome.
2. **Given** a `pending` or `unknown` `PaymentAttempt` bound to `xcash` or `easy_cash`, **when** reconciliation is triggered, **then** it fails closed with `501 gateway_contract_unverified` and never switches gateways automatically.

## Requirements

### Functional Requirements

- **FR-001** — Provide public webhook receiver `POST /v1/payment_webhooks/{provider}/{config_id}` exempt from session/CSRF auth, protected by `PAYMENTS_LIMITS["webhook"]` rate limiting and strict adapter-owned cryptographic signature verification (`hmac.compare_digest`).
- **FR-002** — Persist `PaymentWebhookEvent` with unique constraint on `(provider, merchant_ref, event_id)` inside the settlement transaction so concurrent duplicate deliveries deduplicate atomically via PostgreSQL `IntegrityError`.
- **FR-003** — Verify `merchant_ref`, `internal_reference` (or `provider_tx_ref`), exact `amount_minor`, exact `currency`, and allowed state transition (`pending | unknown -> succeeded | failed`) before mutating `PaymentAttempt` or `BillingRecord`.
- **FR-004** — Lock in strict order `BillingRecord -> PaymentAttempt -> PaymentWebhookEvent` when applying verified settlement. Call `apps/billing/application/settlement.py:apply_payment_settlement(...)`.
- **FR-005** — If `apply_payment_settlement` reports `late_payment=True` (e.g., `BillingRecord` is `void` or overpaid), mark `PaymentAttempt.status="succeeded"` and `reconciliation_status="late_payment_review_required"`, never un-voiding the billing record or confirming expired bookings.
- **FR-006** — Provide `POST /v1/payments/attempts/{attempt_id}/reconcile` (`payments:write` + `payments` entitlement) and `POST /v1/payments/attempts/{attempt_id}/resolve_reconciliation` (`payments:write` + `If-Match`) to resolve `late_payment_review_required -> resolved`.
- **FR-007** — Provide lock-free Celery Beat task `payments.reconcile_unknown_attempts` (every 60s) that marks stale `pending` attempts (`initiated_at <= now - PAYMENTS_TIMEOUT_UNKNOWN_SECONDS`) as `unknown` in bounded batches (`<= 50`) and reconciles `unknown` attempts for adapters supporting `"verify"`, performing all adapter calls outside DB transactions.
- **FR-008** — Never log raw webhook secrets, API keys, or card data; store only sanitized non-PII technical metadata on `PaymentWebhookEvent`.

### Key Entities

- **PaymentWebhookEvent** — Durable deduplication and audit log of verified incoming provider callbacks, uniquely keyed by `(provider, merchant_ref, event_id)`.

## Success Criteria

- **SC-001** — Signed `sandbox` webhook transitions `PaymentAttempt` to `succeeded` and `BillingRecord` to `paid`; duplicate concurrent deliveries produce exactly one settlement and one `payment.succeeded` event.
- **SC-002** — Invalid signature, tampered amount, wrong currency, or wrong merchant webhook is rejected with zero state mutation.
- **SC-003** — Late `succeeded` webhook for a voided `BillingRecord` flags `reconciliation_status="late_payment_review_required"` and leaves `BillingRecord.status == "void"`.
- **SC-004** — Manual and Celery Beat reconciliation resolve `unknown` attempts against the original gateway without holding DB locks during adapter calls.
