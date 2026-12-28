# API Contract — Provider-Neutral Payment Initiation & Gateway Configs (P10.01)

All endpoints live under `/v1/`, require `Accept: application/json`, support session auth (`Modora-Workspace` + CSRF) and Bearer API credentials (`payments:read` / `payments:write`), and enforce the `payments` module entitlement.

## 1. Gateway Configuration (Owner-Only Write, Staff Read)

### `GET /v1/payment_gateways`
- **Permission / Scope**: `payments:read`
- **Response `200 OK`**:
```json
{
  "providers": [
    {
      "provider": "sandbox",
      "verification_status": "sandbox_verified",
      "supported_capabilities": ["checkout", "refund", "verify", "webhook"],
      "enabled": true
    },
    {
      "provider": "xcash",
      "verification_status": "unverified_pending_official_docs",
      "supported_capabilities": [],
      "enabled": false
    },
    {
      "provider": "easy_cash",
      "verification_status": "unverified_pending_official_docs",
      "supported_capabilities": [],
      "enabled": false
    }
  ],
  "items": [
    {
      "id": "uuid",
      "provider": "sandbox",
      "merchant_ref": "merch_demo_01",
      "label": "Local Sandbox",
      "is_active": true,
      "is_default": true,
      "has_credentials": true,
      "webhook_secret_prefix": "whsec_ab",
      "version": 1,
      "created_at": "2026-12-27T21:00:00Z",
      "updated_at": "2026-12-27T21:00:00Z"
    }
  ]
}
```
> Plaintext `credentials` and `webhook_secret` are NEVER returned.

### `POST /v1/payment_gateways`
- **Permission / Scope**: Workspace `owner` role (or `payments:write` credential bound to workspace)
- **Rate Limit**: `PAYMENTS_LIMITS["config"]`
- **Request Body**:
```json
{
  "provider": "sandbox",
  "merchant_ref": "merch_demo_01",
  "label": "Local Sandbox",
  "credentials": {"api_key": "sb_key_123"},
  "webhook_secret": "whsec_abcdefghijklmnop",
  "is_default": true
}
```
- **Responses**: `201 Created` (config DTO without secrets), `400 validation_error`, `403 forbidden`, `403 entitlement_required`, `409 conflict` (duplicate `(workspace, provider, merchant_ref)`).

### `PATCH /v1/payment_gateways/{config_id}`
- **Headers**: `If-Match: "<version>"`
- **Body**: Optional `label`, `is_active`, `is_default`, `credentials` (replaces encrypted blob), `webhook_secret` (rotates encrypted secret).
- **Responses**: `200 OK`, `404 not_found`, `409 stale_version`.

## 2. Checkout Initiation

### `POST /v1/payments/checkout`
- **Permission / Scope**: `payments:write` (`owner`, `receptionist`, or `payments:write` credential)
- **Headers**: `Idempotency-Key: <required, max 255 chars>`
- **Rate Limit**: `PAYMENTS_LIMITS["checkout"]`
- **Request Body**:
```json
{
  "billing_record_id": "uuid",
  "gateway_config_id": "uuid (optional; uses active default if omitted)",
  "amount_minor": 25000,
  "return_url": "https://app.modora.example/payments/return"
}
```
- When `amount_minor` is omitted, checkout reserves the balance due less amounts already reserved by pending attempts. An explicit amount must be positive, fit within the invoice balance, and fit within the unreserved balance. Reservations apply across all gateway configurations of the invoice.
- `currency` is ALWAYS derived server-side from `BillingRecord.currency`.
- **Responses**:
  - `201 Created`:
    ```json
    {
      "id": "uuid",
      "billing_record_id": "uuid",
      "gateway_config_id": "uuid",
      "provider": "sandbox",
      "merchant_ref": "merch_demo_01",
      "internal_reference": "pay_9f86d081884c7d659a2feaa0c55ad015",
      "provider_tx_ref": "sb_tx_...",
      "amount_minor": 25000,
      "currency": "EGP",
      "status": "pending",
      "reconciliation_status": "none",
      "checkout_url": "https://sandbox.modora.local/checkout/pay_...",
      "failure_code": null,
      "version": 1,
      "initiated_at": "2026-12-27T21:05:00Z",
      "settled_at": null,
      "failed_at": null,
      "created_at": "2026-12-27T21:05:00Z",
      "updated_at": "2026-12-27T21:05:00Z"
    }
    ```
  - `200 OK` / `201 Created` with `Idempotent-Replayed: true` on exact retry.
  - `400 idempotency_key_required` / `validation_error`
  - `403 sandbox_gateway_disabled` (if `provider="sandbox"` and `PAYMENTS_SANDBOX_ENABLED=False`)
  - `404 not_found` (hidden/missing `billing_record_id` or `gateway_config_id`)
  - `409 invalid_state_transition` (`BillingRecord` is `draft`, `paid`, or `void`)
  - `409 reconciliation_required` when any attempt on the invoice is `unknown` or pending attempts already reserve the requested balance.
  - `409 idempotency_key_reused` / `idempotency_in_progress`
  - `501 gateway_contract_unverified` (`xcash` or `easy_cash` until official docs verified)

## 3. Payment Attempt Reads

### `GET /v1/payments/attempts`
- **Permission / Scope**: `payments:read`
- **Query Params**: `billing_record_id` (optional UUID), `status` (`pending|succeeded|failed|unknown`), `reconciliation_status` (`none|late_payment_review_required|resolved`), `limit` (default 25, max 100), `cursor` (signed).

### Reservation lifecycle

Checkout locks the workspace and billing record before reading or creating reservations. A pending attempt reserves its amount. An elapsed local deadline moves the attempt to `unknown` and retains the reservation while its original gateway is checked. A gateway may normalize a definitive expiration or cancellation to `failed` with a technical reason. That evidence releases the reservation. Successful capture applies to billing once. A success callback that contradicts a prior provider failure enters `late_payment_review_required` and leaves the invoice balance available for its current reservations. An owner can refund the extra capture on the original gateway and record the resolution after verifying it.
- **Ordering**: `(-created_at, -id)`. Scoped to workspace + actor's branch/department scope.

### `GET /v1/payments/attempts/{attempt_id}`
- **Permission / Scope**: `payments:read`
- **Response**: `200 OK` (attempt DTO + strong `ETag`) or `404 not_found`.

## 4. Transactional Event (`payment.initiated`)

```json
{
  "object": "payment_attempt",
  "id": "uuid",
  "billing_record_id": "uuid",
  "provider": "sandbox",
  "internal_reference": "pay_...",
  "amount_minor": 25000,
  "currency": "EGP",
  "status": "pending",
  "updated_at": "2026-12-27T21:05:00Z"
}
```
> Excludes credentials, webhook secrets, customer PII, and card data.
