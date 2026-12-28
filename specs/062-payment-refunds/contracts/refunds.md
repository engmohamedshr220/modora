# API Contract — Provider-Neutral Payment Refunds (P10.03)

All endpoints live under `/v1/`, require `Accept: application/json`, support session auth (`Modora-Workspace` + CSRF) and Bearer credentials, and enforce the `payments` module entitlement.

## 1. Create Refund

### `POST /v1/payments/attempts/{attempt_id}/refunds`
- **Permission / Scope**: `payments:refund` (session: `owner` only; Bearer: `payments:refund` scope)
- **Headers**: `Idempotency-Key: <required, max 255 chars>`
- **Rate Limit**: `PAYMENTS_LIMITS["refund"]`
- **Request Body**:
```json
{
  "amount_minor": 10000,
  "reason_code": "customer_request"
}
```
- `amount_minor` is optional; when omitted, refunds the entire remaining refundable amount (`attempt.amount_minor - existing_reserved_minor`).
- `reason_code` must be one of `customer_request | duplicate | late_payment | service_cancelled | other`.
- **Responses**:
  - `201 Created`:
    ```json
    {
      "id": "uuid",
      "payment_attempt_id": "uuid",
      "billing_record_id": "uuid",
      "provider": "sandbox",
      "merchant_ref": "merch_demo_01",
      "internal_reference": "ref_...",
      "provider_refund_ref": "sb_ref_...",
      "amount_minor": 10000,
      "currency": "EGP",
      "reason_code": "customer_request",
      "status": "succeeded",
      "failure_code": null,
      "created_at": "2026-12-27T21:15:00Z",
      "settled_at": "2026-12-27T21:15:00Z",
      "failed_at": null,
      "updated_at": "2026-12-27T21:15:00Z"
    }
    ```
  - `400 idempotency_key_required` / `validation_error`
  - `403 forbidden` / `entitlement_required`
  - `404 not_found`
  - `409 invalid_state_transition` (`PaymentAttempt` is not `succeeded`)
  - `409 refund_limit_exceeded` (cumulative refunds exceed `attempt.amount_minor`)
  - `409 idempotency_key_reused` / `idempotency_in_progress`
  - `501 gateway_contract_unverified` (`xcash` or `easy_cash`)

## 2. Read Refunds

### `GET /v1/payments/refunds`
- **Permission / Scope**: `payments:read`
- **Query Params**: `payment_attempt_id` (optional UUID), `billing_record_id` (optional UUID), `status` (`pending|succeeded|failed|unknown`), `limit` (default 25, max 100), `cursor` (signed).
- **Ordering**: `(-created_at, -id)`.

### `GET /v1/payments/refunds/{refund_id}`
- **Permission / Scope**: `payments:read`
- **Response**: `200 OK` or `404 not_found`.

## 3. Verify the outcome of an existing refund

### `POST /v1/payments/refunds/{refund_id}/reconcile`

- Workspace-owner session (with CSRF) or Bearer `payments:refund`. Uses the refund rate limit and existing workspace and branch or department scope.
- An empty body or empty JSON object requests read-only verification by the original gateway. The gateway must match the persisted merchant, internal refund reference, amount, currency and available provider reference.
- `200` returns the status in the existing refund representation. Repeated calls on a terminal refund return its current record. `504 gateway_timeout` leaves the reservation in place. `501 gateway_contract_unverified` indicates unavailable provider verification. A mismatched provider result yields `409 invalid_state_transition`.
- Beat checks `unknown` and aged `pending` refunds in bounded batches for enabled providers that advertise `verify_refund`. Confirmed success settles the refund and emits one event. Definitive failure releases the quota and records an audit entry.
- For unsupported gateways, collect authoritative evidence tied to the original merchant and provider refund reference in the provider’s merchant console or support channel. Keep the refund reserved until an approved reconciliation path can verify that evidence. Escalate a stalled or inconsistent result to the workspace’s payment operator. Submitting another refund is unsafe while the original outcome is uncertain.

## 4. Transactional Event (`payment.refunded`)

```json
{
  "object": "refund",
  "id": "uuid",
  "payment_attempt_id": "uuid",
  "billing_record_id": "uuid",
  "provider": "sandbox",
  "internal_reference": "ref_...",
  "provider_refund_ref": "sb_ref_...",
  "amount_minor": 10000,
  "currency": "EGP",
  "reason_code": "customer_request",
  "status": "succeeded",
  "updated_at": "2026-12-27T21:15:00Z"
}
```
