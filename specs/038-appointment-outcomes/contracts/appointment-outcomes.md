# Appointment outcomes HTTP contract

Operator-only dual-channel endpoints (no public routes). All responses carry `Cache-Control: no-store` and `Modora-Request-Id`.

## Endpoints

1. `POST /v1/appointments/{id}/check_in` — `confirmed -> checked_in`
2. `POST /v1/appointments/{id}/complete` — `checked_in -> completed`
3. `POST /v1/appointments/{id}/no_show` — `confirmed -> no_show` (requires `now >= starts_at`)

- **Auth:** Session (`appointments:write`, CSRF + same-origin, `Modora-Workspace`) OR Bearer (`appointments:write`). Requires `appointment_booking` entitlement.
- **Headers:** Optional `Idempotency-Key` (1–255 printable ASCII chars).
- **Query string:** Must be empty (`400 validation_error`, field `query`).
- **Body:** Must be empty (`400 validation_error`, field `body`).
- **Response `200 OK`:**
  - Headers: `ETag: "v<version>"`, plus `Idempotent-Replayed: true` on replay.
  - Body: bare `Appointment` object with updated `status`, incremented `version`, and updated `updated_at`.

## Error responses (RFC 9457 bilingual `application/problem+json`)

| Status | `code` | Trigger |
| --- | --- | --- |
| 400 | `validation_error` | Unexpected query params, non-empty body, or invalid `Idempotency-Key`. |
| 401 | `authentication_required` | Missing/expired/revoked session or Bearer credential (`WWW-Authenticate: Bearer` on Bearer failures). |
| 403 | `permission_denied` | CSRF/Origin failure or missing `appointments:write` permission/scope. |
| 403 | `entitlement_required` | Workspace lacks enabled `appointment_booking` entitlement. |
| 404 | `not_found` | Appointment absent or belongs to another workspace. |
| 405 | `method_not_allowed` | Non-`POST` method (`Allow: POST`). |
| 409 | `invalid_state_transition` | Prior status not eligible for action, or `now < starts_at` for `no_show`. |
| 409 | `idempotency_key_reused` | Caller reused an `Idempotency-Key` on a different appointment or outcome action. |
| 409 | `idempotency_in_progress` | Concurrent in-flight request with the same `Idempotency-Key` (`Retry-After: 1`). |
| 429 | `rate_limited` | Shared Redis admission limit exceeded (`Retry-After` set). |
| 503 | `service_unavailable` | Redis admission or PostgreSQL unavailable. |
