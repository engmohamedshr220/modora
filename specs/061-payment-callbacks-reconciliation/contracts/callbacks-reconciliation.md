# API Contract — Payment Webhooks & Reconciliation (P10.02)

## 1. Public Inbound Provider Webhook Receiver

### `POST /v1/payment_webhooks/{provider}/{config_id}`
- **Auth**: Public (unauthenticated, CSRF-exempt). Verified strictly via provider signature.
- **Rate Limit**: `PAYMENTS_LIMITS["webhook"]` (`source`, `config`).
- **Sandbox Headers**: `X-Modora-Sandbox-Signature: sha256=<hmac_sha256_hex(webhook_secret, raw_body)>`
- **Sandbox Request Body**:
```json
{
  "event_id": "evt_sb_0001",
  "event_type": "payment.succeeded",
  "merchant_ref": "merch_demo_01",
  "internal_reference": "pay_9f86d081884c7d659a2feaa0c55ad015",
  "provider_tx_ref": "sb_tx_12345",
  "amount_minor": 25000,
  "currency": "EGP",
  "status": "succeeded",
  "failure_code": null
}
```
- **Responses**:
  - `200 OK`: `{"received": true, "deduplicated": false, "outcome": "applied"}` (or `"deduplicated": true` on duplicate `event_id`, or `"outcome": "late_payment_flagged"`, or `"outcome": "ignored_terminal"`).
  - `400 webhook_payload_mismatch`: merchant, amount, or currency mismatch.
  - `401 invalid_webhook_signature`: missing or invalid HMAC signature.
  - `404 not_found`: unknown `config_id` or `provider`.
  - `429 rate_limited`: with `Retry-After`.
  - `501 gateway_contract_unverified`: `xcash` or `easy_cash`.

## 2. Manual Attempt Reconciliation

### `POST /v1/payments/attempts/{attempt_id}/reconcile`
- **Auth**: Session (`Modora-Workspace` + CSRF) or Bearer (`payments:write`). Requires `payments` entitlement.
- **Rate Limit**: `PAYMENTS_LIMITS["reconcile"]`
- **Response `200 OK`**: Updated `PaymentAttempt` DTO.
- **Errors**: `404 not_found`, `409 invalid_state_transition` (already terminal `succeeded`/`failed`), `501 gateway_contract_unverified`.

## 3. Resolve Late-Payment Reconciliation Flag

### `POST /v1/payments/attempts/{attempt_id}/resolve_reconciliation`
- **Auth**: Session or Bearer (`payments:write`). Requires `payments` entitlement.
- **Headers**: `If-Match: "<version>"`
- **Request Body**: `{}` (optional technical `resolution_code`: `"manual_credit" | "refunded" | "other"`, no free-text PII).
- **Response `200 OK`**: Updated `PaymentAttempt` DTO with `reconciliation_status: "resolved"`.
- **Errors**: `404 not_found`, `409 stale_version`, `409 invalid_state_transition` (not in `late_payment_review_required`).

## 4. Transactional Events (`payment.succeeded`, `payment.failed`)

```json
{
  "object": "payment_attempt",
  "id": "uuid",
  "billing_record_id": "uuid",
  "provider": "sandbox",
  "internal_reference": "pay_...",
  "provider_tx_ref": "sb_tx_12345",
  "amount_minor": 25000,
  "currency": "EGP",
  "status": "succeeded",
  "reconciliation_status": "none",
  "updated_at": "2026-12-27T21:10:00Z"
}
```
