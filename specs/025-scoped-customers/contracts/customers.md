# API Contract: Scoped Customers (`/v1/customer_identity_policy`, `/v1/customers`)

## `GET /v1/customer_identity_policy`
- **200 OK**: `{id: uuid|null, workspace_id, mode, match_fields, allow_guest_booking, version, created_at, updated_at}` + `ETag: "v<version>"` (`"v0"` when unsaved).

## `PATCH /v1/customer_identity_policy`
- **Headers**: Optional `If-Match` when `version == 0` (or `*`), required `"v<version>"` when `version > 0`; optional `Idempotency-Key`.
- **Body**: `{mode?, match_fields?, allow_guest_booking?}`
- **200 OK**: Updated policy + `ETag: "v<version>"`.
- **409 `conflict`**: Switching to `reuse_existing` or expanding `match_fields` when duplicate contacts exist.

## `GET /v1/customers`
- **Query**: `limit` (1–100), `cursor`, `q`, `email`, `phone`, `is_active`.
- **200 OK**: `{next, previous, results: CustomerRecord[]}`.

## `POST /v1/customers`
- **201 Created**: `CustomerRecord` + `ETag: "v1"` (`409 conflict` on duplicate under `reuse_existing`).

## `GET /v1/customers/{id}` & `PATCH /v1/customers/{id}`
- **200 OK**: `CustomerRecord` + `ETag: "v<version>"` (`428`/`412` on missing/stale `If-Match`, `409 conflict` on duplicate under `reuse_existing`, `404 not_found` on missing/cross-tenant).

## Event Payloads (No PII)
- `customer.created` / `customer.updated`: `{object: "customer", id, is_active, updated_at}`
- `customer_policy.updated`: `{object: "customer_identity_policy", id, mode, allow_guest_booking, updated_at}`
