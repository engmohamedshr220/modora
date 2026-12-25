# Appointment cancellation HTTP contract

All responses carry `Cache-Control: no-store` and `Modora-Request-Id`.

## 1. Private cancel — `POST /v1/appointments/{id}/cancel`

- **Auth:** Session (`appointments:write`, CSRF + same-origin, `Modora-Workspace`) OR Bearer (`appointments:write`). Requires `appointment_booking` entitlement.
- **Headers:** Optional `Idempotency-Key` (1–255 printable ASCII chars).
- **Query string:** Must be empty (`400 validation_error`, field `query`).
- **Body:** Must be empty (`400 validation_error`, field `body`).
- **Response `200 OK`:**
  - Headers: `ETag: "v<version>"`, plus `Idempotent-Replayed: true` on replay.
  - Body: bare `Appointment` object with `"status": "cancelled"`, incremented `version`, and updated `updated_at`.

## 2. Public cancel — `POST /v1/public/profiles/{slug}/appointments/{id}/cancel`

- **Auth & transport:** Published profile slug + `PROFESSIONAL_PROFILE`, `SERVICE_CATALOG`, `APPOINTMENT_BOOKING` entitlements + `public_booking_enabled`. Reject `Authorization` and `Modora-Workspace` headers (`403 permission_denied`). Require CSRF + same-origin (`permitted(request)`), shared write rate limit (`PUBLIC_BOOKING_LIMITS["write"]`), and required canonical UUID4 `Idempotency-Key`.
- **Query string:** Must be empty (`400 validation_error`, field `query`).
- **Body (`application/json`, max 8192 bytes):**
  - **Account mode:** `{"identity": "account"}` (requires live verified `modora_session` matching `appointment.booked_by_account_id`).
  - **Guest mode:** `{"identity": "guest", "management_code": "<64 lowercase hex chars>"}` (requires constant-time digest match on `appointment.guest_access_digest`).
  - Account mode with `management_code` or any extra field fails with `400 validation_error`.
- **Response `200 OK`:**
  - Headers: `Cache-Control: no-store`, plus `Idempotent-Replayed: true` on replay.
  - Body: `PublicAppointmentReceipt` with `"status": "cancelled"` and incremented `version`. Zero PII, zero `customer_id`, zero `management_code`.

## Error responses (RFC 9457 bilingual `application/problem+json`)

| Status | `code` | Trigger |
| --- | --- | --- |
| 400 | `validation_error` | Unexpected query params, non-empty body (private), malformed JSON / extra fields / invalid `identity` or `management_code` (public), or invalid/missing `Idempotency-Key`. |
| 401 | `authentication_required` | Missing/expired/revoked session or Bearer credential (or public `account` mode without live verified session). |
| 403 | `permission_denied` | CSRF/Origin failure, forbidden header on public route, missing `appointments:write` permission/scope. |
| 403 | `entitlement_required` | Private route lacks enabled `appointment_booking` entitlement. |
| 404 | `not_found` | Appointment absent, cross-tenant, wrong public ownership proof, unpublished profile, or disabled public booking. |
| 405 | `method_not_allowed` | Non-`POST` method (`Allow: POST`). |
| 409 | `invalid_state_transition` | Appointment already `cancelled`, `declined`, `expired`, `checked_in`, `completed`, `no_show`, already started, expired `requested`, or public cutoff passed. |
| 409 | `idempotency_key_reused` | Caller reused an `Idempotency-Key` on a different appointment ID. |
| 409 | `idempotency_in_progress` | Concurrent in-flight cancel with the same `Idempotency-Key` (`Retry-After: 1`). |
| 429 | `rate_limited` | Shared Redis admission limit exceeded (`Retry-After` set). |
| 503 | `service_unavailable` | Redis admission or PostgreSQL unavailable. |
