# Appointment decisions HTTP contract

All endpoints support dual-channel authentication:
- **Session channel:** `modora_session` cookie + `Modora-Workspace` header (plus same-origin `Origin` and `X-CSRFToken` on `POST`).
- **Bearer channel:** `Authorization: Bearer <secret>` with `appointments:read` (for `GET`) or `appointments:write` (for `POST`). Reject `Modora-Workspace` when `Authorization` is present (handled by `_authenticate_bearer`).

All responses carry `Cache-Control: no-store` and `Modora-Request-Id`.

## 1. List workspace appointments — `GET /v1/appointments`

- **Auth:** `appointments:read` permission/scope + `appointment_booking` entitlement.
- **Query parameters:**
  - `limit` (optional integer, `1..100`, default `25`)
  - `cursor` (optional opaque signed cursor, max 1024 chars, workspace-bound via `SignedCursorCodec("booking.appointments.cursor")`)
  - `status` (optional string, one of `requested`, `confirmed`, `checked_in`, `completed`, `no_show`, `cancelled`, `declined`, `expired`)
  - Any unknown or repeated query parameter returns `400 validation_error`.
- **Body:** must be empty (`400 validation_error` otherwise).
- **Order:** ascending `(created_at, id)`.
- **Response `200 OK`:**
  ```json
  {
    "next": "https://example/v1/appointments?limit=25&cursor=...",
    "previous": null,
    "results": [
      {
        "id": "uuid",
        "service_id": "uuid",
        "provider_id": "uuid",
        "location_id": "uuid",
        "customer_id": "uuid-or-null",
        "starts_at": "2027-01-10T08:00:00Z",
        "ends_at": "2027-01-10T08:30:00Z",
        "time_zone": "Africa/Cairo",
        "status": "requested",
        "approval_expires_at": "2027-01-09T12:45:00Z",
        "source": "public",
        "version": 1,
        "created_at": "2027-01-09T12:00:00Z",
        "updated_at": "2027-01-09T12:00:00Z"
      }
    ]
  }
  ```

## 2. Confirm a pending request — `POST /v1/appointments/{id}/confirm`
## 3. Decline a pending request — `POST /v1/appointments/{id}/decline`

- **Auth:** `appointments:write` permission/scope + `appointment_booking` entitlement.
- **Headers:**
  - `Idempotency-Key` (optional string, valid per `apps/integrations/domain/idempotency.py`: 1–255 printable ASCII characters).
- **Query string:** must be empty (`400 validation_error`, field `query`).
- **Body:** must be empty (`400 validation_error`, field `body`).
- **Response `200 OK`:**
  - Headers: `ETag: "v<version>"`, plus `Idempotent-Replayed: true` when replayed from a completed idempotency record.
  - Body: bare `Appointment` object with updated `status` (`confirmed` or `declined`), incremented `version`, and updated `updated_at`.

## Error responses (RFC 9457 bilingual `application/problem+json`)

| Status | `code` | Trigger |
| --- | --- | --- |
| 400 | `validation_error` | Invalid `limit`, `cursor`, `status`, unexpected query param, non-empty body, or invalid `Idempotency-Key`. |
| 401 | `authentication_required` | Missing, expired, or revoked session or Bearer credential (`WWW-Authenticate: Bearer` on Bearer failures). |
| 403 | `permission_denied` | CSRF/Origin failure, missing permission, or credential missing `appointments:read`/`appointments:write`. |
| 403 | `entitlement_required` | Workspace lacks enabled `appointment_booking` entitlement. |
| 404 | `not_found` | Appointment absent, belongs to another workspace, or workspace not accessible. |
| 405 | `method_not_allowed` | Wrong HTTP method (`Allow` header set). |
| 409 | `invalid_state_transition` | Appointment is not in `requested` state or `now >= approval_expires_at`. |
| 409 | `idempotency_key_reused` | Same caller reused an `Idempotency-Key` for a different appointment or decision. |
| 409 | `idempotency_in_progress` | Concurrent in-flight request with the same `Idempotency-Key` (`Retry-After: 1`). |
| 429 | `rate_limited` | Shared Redis admission limit exceeded (`Retry-After` set). |
| 503 | `service_unavailable` | Redis admission or PostgreSQL unavailable (`Retry-After` set when lock timeout `55P03`). |
