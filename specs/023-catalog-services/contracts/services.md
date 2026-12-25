# API Contract: Catalog Services (`/v1/services`)

## `GET /v1/services`
- **Query params**: `limit` (1–100, default 25), `cursor` (opaque), `booking_model` (`appointment`|`capacity`), `is_active` (`true`|`false`), `is_public` (`true`|`false`).
- **200 OK**: `{ "next": string|null, "previous": string|null, "results": ServiceRecord[] }`.

## `POST /v1/services`
- **Headers**: Optional `Idempotency-Key`.
- **Body**: `{ "name": {ar?, en?}, "description"?: {ar?, en?}, "booking_model"?: "appointment"|"capacity", "duration_minutes": number, "price_amount"?: string|null, "currency": string, "is_active"?: boolean, "is_public"?: boolean }`
- **201 Created**: `ServiceRecord` + `ETag: "v1"` (+ `Idempotent-Replayed: true` on replay).
- **403 `entitlement_required` / `plan_limit_reached`**: Enforced transactionally when `is_active=true`.

## `GET /v1/services/{id}`
- **200 OK**: `ServiceRecord` + `ETag: "v<version>"`.
- **404 `not_found`**: Missing or cross-tenant.

## `PATCH /v1/services/{id}`
- **Headers**: Required `If-Match: "v<version>"` (`428` if missing, `412` if stale); optional `Idempotency-Key`.
- **Body**: Any subset of `{name, description, booking_model, duration_minutes, price_amount, currency, is_active, is_public}`.
- **200 OK**: Updated `ServiceRecord` + `ETag: "v<version>"`.
- **403 `entitlement_required` / `plan_limit_reached`**: Enforced when reactivating `is_active: false -> true`.

## Events (`service.created`, `service.updated`)
```json
{
  "object": "service",
  "id": "uuid",
  "booking_model": "appointment",
  "duration_minutes": 30,
  "price_amount": "300.00",
  "currency": "EGP",
  "is_active": true,
  "is_public": true,
  "updated_at": "2026-12-23T12:00:00Z"
}
```
