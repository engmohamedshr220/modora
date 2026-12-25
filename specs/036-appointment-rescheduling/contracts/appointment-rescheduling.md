# Appointment rescheduling HTTP contract

All responses carry `Cache-Control: no-store` and `Modora-Request-Id`.

## 1. Private reschedule — `POST /v1/appointments/{id}/reschedule`

- **Auth:** Session (`appointments:write`, CSRF + same-origin, `Modora-Workspace`) OR Bearer (`appointments:write`). Requires `appointment_booking` entitlement.
- **Headers:** Optional `Idempotency-Key` (1–255 printable ASCII chars).
- **Query string:** Must be empty (`400 validation_error`, field `query`).
- **Body (`application/json`, max 8192 bytes):**
  ```json
  { "starts_at": "2027-01-10T11:00:00+02:00" }
  ```
  - Exact keys: `{"starts_at"}`. Must be offset-aware RFC 3339 with zero sub-second precision, strictly in the future, on the location's 15-minute local grid, and different from the appointment's current `starts_at`.
- **Response `200 OK`:**
  - Headers: `ETag: "v<version>"`, plus `Idempotent-Replayed: true` on replay.
  - Body: bare `Appointment` object with updated `starts_at`, `ends_at`, `time_zone`, `approval_expires_at`, incremented `version`, and updated `updated_at`.

## 2. Public reschedule — `POST /v1/public/profiles/{slug}/appointments/{id}/reschedule`

- **Auth & transport:** Published profile slug + `PROFESSIONAL_PROFILE`, `SERVICE_CATALOG`, `APPOINTMENT_BOOKING` entitlements + `public_booking_enabled`. Reject `Authorization` and `Modora-Workspace` headers (`403 permission_denied`). Require CSRF + same-origin (`permitted(request)`), shared write rate limit (`PUBLIC_BOOKING_LIMITS["write"]`), and required canonical UUID4 `Idempotency-Key`.
- **Query string:** Must be empty (`400 validation_error`, field `query`).
- **Body (`application/json`, max 8192 bytes):**
  - **Account mode** (requires active verified `modora_session` matching `appointment.booked_by_account_id`):
    ```json
    {
      "starts_at": "2027-01-10T11:00:00+02:00",
      "identity": "account"
    }
    ```
  - **Guest mode** (requires `management_code` matching `appointment.guest_access_digest` via constant-time comparison):
    ```json
    {
      "starts_at": "2027-01-10T11:00:00+02:00",
      "identity": "guest",
      "management_code": "<64 lowercase hex chars>"
    }
    ```
  - Account mode with `management_code` or any extra field fails with `400 validation_error`.
- **Response `200 OK`:**
  - Headers: `Cache-Control: no-store`, plus `Idempotent-Replayed: true` on replay.
  - Body: `PublicAppointmentReceipt` (`id`, `service_id`, `provider_id`, `location_id`, `starts_at`, `ends_at`, `time_zone`, `status`, `approval_expires_at`, `version`). Zero PII, zero `customer_id`, zero `management_code`.

## Error responses (RFC 9457 bilingual `application/problem+json`)

| Status | `code` | Trigger |
| --- | --- | --- |
| 400 | `validation_error` | Malformed JSON, unknown fields, invalid `starts_at` (naive, past, off-grid, or unchanged), invalid `identity`/`management_code`, invalid/missing `Idempotency-Key`, or unexpected query params. |
| 401 | `authentication_required` | Missing/expired/revoked session or Bearer credential (or public `account` mode without live verified session). |
| 403 | `permission_denied` | CSRF/Origin failure, forbidden header on public route, missing `appointments:write` permission/scope. |
| 403 | `entitlement_required` | Private route lacks enabled `appointment_booking` entitlement. |
| 404 | `not_found` | Appointment absent, cross-tenant, wrong public ownership proof (wrong account or wrong `management_code`), unpublished profile, disabled public booking, or hidden/inactive public assignment. |
| 405 | `method_not_allowed` | Non-`POST` method (`Allow: POST`). |
| 409 | `invalid_state_transition` | Appointment status not in (`requested`, `confirmed`), expired `requested` (`now >= approval_expires_at`), already started (`now >= starts_at`), or public change cutoff passed. |
| 409 | `booking_conflict` | Target slot is unavailable (occupied by another active appointment, outside effective working hours, or private assignment inactive). Original slot remains intact. |
| 409 | `idempotency_key_reused` | Caller reused an `Idempotency-Key` with different target `starts_at` or appointment ID. |
| 409 | `idempotency_in_progress` | Concurrent in-flight reschedule with the same `Idempotency-Key` (`Retry-After: 1`). |
| 429 | `rate_limited` | Shared Redis admission limit exceeded (`Retry-After` set). |
| 503 | `service_unavailable` | Redis admission or PostgreSQL unavailable. |
