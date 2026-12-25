# API Contract: Service Locations (`/v1/locations`)

## `GET /v1/locations`
- **Query params**: `limit` (1–100, default 25), `cursor` (opaque), `kind` (`physical`|`virtual`), `is_active` (`true`|`false`), `is_public` (`true`|`false`).
- **200 OK**: `{ "next": string|null, "previous": string|null, "results": LocationRecord[] }`.

## `POST /v1/locations`
- **Headers**: Optional `Idempotency-Key`.
- **Body**: `{ "name": {ar?, en?}, "kind": "physical"|"virtual", "time_zone": string, "address"?: {ar?, en?}|null, "meeting_instructions"?: {ar?, en?}|null, "is_active"?: boolean, "is_public"?: boolean }`
- **201 Created**: `LocationRecord` + `ETag: "v1"` (+ `Idempotent-Replayed: true` on replay).

## `GET /v1/locations/{id}`
- **200 OK**: `LocationRecord` + `ETag: "v<version>"`.
- **404 `not_found`**: Missing or cross-tenant.

## `PATCH /v1/locations/{id}`
- **Headers**: Required `If-Match: "v<version>"` (`428` if missing, `412` if stale); optional `Idempotency-Key`.
- **Body**: Any subset of `{name, kind, time_zone, address, meeting_instructions, is_active, is_public}` (`null` or `{}` clears `address`/`meeting_instructions` to `null`).
- **200 OK**: Updated `LocationRecord` + `ETag: "v<version>"`.

## Events (`location.created`, `location.updated`)
```json
{
  "object": "location",
  "id": "uuid",
  "kind": "physical",
  "time_zone": "Africa/Cairo",
  "is_active": true,
  "is_public": true,
  "updated_at": "2026-12-23T12:00:00Z"
}
```
