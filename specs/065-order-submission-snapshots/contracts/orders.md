# API Contract: Order Submission & Price Snapshots (P11.02)

All submission endpoints require `Idempotency-Key` (`1..128` printable ASCII chars) and return `Modora-Request-Id` and `Cache-Control: no-store`.

## 1. `POST /v1/orders` (Private Dashboard / API Submission)
- **Auth**: Session (`orders:write`, CSRF + Origin, `Modora-Workspace`) or Bearer (`orders:write`).
- **Headers**: `Idempotency-Key` (required).
- **Request Body**:
```json
{
  "items": [
    { "menu_item_id": "uuid-1", "quantity": 2 },
    { "menu_item_id": "uuid-2", "quantity": 1 }
  ],
  "customer_id": "uuid-or-null",
  "guest_name": "Sara Ahmed",
  "guest_phone": "+201000000000",
  "guest_email": "sara@example.com",
  "notes": "No sugar",
  "location_id": null,
  "branch_id": null,
  "department_id": null,
  "billing_record_id": null
}
```
- **Rules**:
  - `items`: required non-empty array (`1..50` items), distinct `menu_item_id`s, integer `quantity` in `1..999`.
  - Prices/totals are NEVER accepted from the client; server snapshots `MenuItem` prices inside the transaction.
- **201 Created** (headers: `ETag: "1"`, `Idempotent-Replayed: true` on replay):
```json
{
  "id": "uuid",
  "order_number": "ORD-2026-000001",
  "status": "submitted",
  "source": "dashboard",
  "currency": "EGP",
  "subtotal_minor": 17500,
  "total_minor": 17500,
  "item_count": 3,
  "customer_id": null,
  "guest_name": "Sara Ahmed",
  "guest_phone": "+201000000000",
  "guest_email": "sara@example.com",
  "notes": "No sugar",
  "location_id": null,
  "branch_id": null,
  "department_id": null,
  "billing_record_id": null,
  "line_items": [
    {
      "id": "uuid",
      "menu_item_id": "uuid-1",
      "name_en_snapshot": "Flat White",
      "name_ar_snapshot": "فلات وايت",
      "unit_price_minor_snapshot": 6500,
      "quantity": 2,
      "line_total_minor": 13000,
      "currency": "EGP",
      "sort_order": 0
    }
  ],
  "submitted_at": "2026-12-27T12:10:00Z",
  "confirmed_at": null,
  "preparing_at": null,
  "ready_at": null,
  "completed_at": null,
  "cancelled_at": null,
  "cancellation_reason": "",
  "version": 1,
  "created_at": "2026-12-27T12:10:00Z",
  "updated_at": "2026-12-27T12:10:00Z"
}
```
- **Errors**:
  - `400 validation_error`: missing/invalid `Idempotency-Key`, empty/duplicate items, invalid quantity, unknown/cross-tenant `menu_item_id`, invalid `customer_id`/`location_id`, currency mismatch.
  - `409 menu_item_unavailable`: referenced item is `draft`, `archived`, or `is_available=false`.
  - `409 idempotency_key_reused` / `409 idempotency_in_progress`.
  - `403 permission_denied` / `entitlement_required`, `429 rate_limited`.

## 2. `POST /v1/public/profiles/{slug}/orders` (Public Guest Order Submission)
- **Auth**: None (unauthenticated public submission; enforces CSRF + Origin for browser security).
- **Headers**: `Idempotency-Key` (required).
- **Rate Limit**: `PUBLIC_ORDERS_LIMITS["write"]` (`source: 20/60s`, `workspace: 60/60s`).
- **Request Body**:
```json
{
  "items": [
    { "menu_item_id": "uuid-1", "quantity": 2 }
  ],
  "guest_name": "Sara Ahmed",
  "guest_phone": "+201000000000",
  "guest_email": "",
  "notes": "Table 4"
}
```
- **Rules**: `guest_name` required (1..120 chars); at least one of `guest_phone` or `guest_email` required.
- **201 Created**:
```json
{
  "id": "uuid",
  "order_number": "ORD-2026-000002",
  "status": "submitted",
  "currency": "EGP",
  "subtotal_minor": 13000,
  "total_minor": 13000,
  "item_count": 2,
  "line_items": [ ... ],
  "submitted_at": "2026-12-27T12:15:00Z",
  "updated_at": "2026-12-27T12:15:00Z",
  "public_status_token": "raw-unguessable-token-returned-once"
}
```
- **Security**:
  - `public_status_token` is returned ONLY on the initial `201 Created` response and is NEVER stored in plaintext in `Order` or `IdempotencyRecord` (replays omit `public_status_token`).
  - Zero internal `workspace_id`, `branch_id`, or `department_id` in the public response.
  - Unpublished/unknown slug or disabled `orders` entitlement returns `404 not_found`.
