# API Contract: Order Processing & Completion (P11.03)

All authenticated endpoints require `Modora-Workspace` (session) or Bearer `ApiCredential` (`orders:read` / `orders:write`), plus active `orders` entitlement. All responses include `Modora-Request-Id` and `Cache-Control: no-store`.

## 1. `GET /v1/orders`
- **Auth**: Session (`orders:read`) or Bearer (`orders:read`).
- **Query params**:
  - `status` (optional): `submitted | confirmed | preparing | ready | completed | cancelled`
  - `limit` (optional, default `25`, `1..100`)
  - `cursor` (optional, opaque signed cursor)
- **200 OK**:
```json
{
  "items": [ /* Order snapshots with prefetched line_items */ ],
  "next_cursor": "opaque-signed-cursor-or-null"
}
```

## 2. `GET /v1/orders/{id}`
- **Auth**: Session (`orders:read`) or Bearer (`orders:read`).
- **200 OK**: Full `Order` snapshot with `line_items` + `ETag: "<version>"`.
- **Errors**: `404 not_found` (unknown, cross-tenant, or outside `ActorScope`).

## 3. Order State Transitions
- `POST /v1/orders/{id}/confirm` (`submitted -> confirmed`)
- `POST /v1/orders/{id}/prepare` (`confirmed -> preparing`)
- `POST /v1/orders/{id}/ready` (`preparing -> ready`)
- `POST /v1/orders/{id}/complete` (`ready -> completed`)
- `POST /v1/orders/{id}/cancel` (`submitted | confirmed | preparing | ready -> cancelled`)
- **Auth**: Session (`orders:write`, CSRF + Origin) or Bearer (`orders:write`).
- **Headers**:
  - `If-Match: "<version>"` (required -> `428 precondition_required` if missing, `412 precondition_failed` if stale).
  - `Idempotency-Key` (optional; if supplied, replays safely with `Idempotent-Replayed: true`).
- **Request Body**:
  - For `confirm`, `prepare`, `ready`, `complete`: `{}` (empty JSON object or omitted body).
  - For `cancel`: `{ "reason": "Customer requested cancellation" }` (optional `reason`, 0–200 chars).
- **200 OK**: Updated `Order` snapshot + updated `ETag: "<new_version>"`.
- **Errors**: `409 invalid_state_transition`, `412 precondition_failed`, `428 precondition_required`, `404 not_found`, `403 permission_denied` / `entitlement_required`, `429 rate_limited`.

## 4. `GET /v1/public/profiles/{slug}/orders/{order_id}` (Public Status Check)
- **Auth**: None; requires proof header `X-Order-Token: <raw_public_status_token>`.
- **Rate Limit**: `PUBLIC_ORDERS_LIMITS["read"]` (`source: 120/60s`).
- **Headers**: `Cache-Control: no-store`, `Modora-Request-Id`.
- **200 OK** (strictly non-PII):
```json
{
  "id": "uuid",
  "order_number": "ORD-2026-000002",
  "status": "preparing",
  "currency": "EGP",
  "subtotal_minor": 13000,
  "total_minor": 13000,
  "item_count": 2,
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
  "submitted_at": "2026-12-27T12:15:00Z",
  "confirmed_at": "2026-12-27T12:16:00Z",
  "preparing_at": "2026-12-27T12:18:00Z",
  "ready_at": null,
  "completed_at": null,
  "cancelled_at": null,
  "updated_at": "2026-12-27T12:18:00Z"
}
```
- **Errors**: `404 not_found` (missing/invalid `X-Order-Token`, unknown/unpublished slug, disabled `orders` entitlement, non-public order, or mismatched workspace), `429 rate_limited`.
