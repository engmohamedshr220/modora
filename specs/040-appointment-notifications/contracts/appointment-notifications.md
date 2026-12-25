# Appointment notifications HTTP contract

Dual-channel read endpoint (`appointments:read` permission/scope + `appointment_booking` entitlement). Responses carry `Cache-Control: no-store` and `Modora-Request-Id`.

## List notification history for an appointment — `GET /v1/appointments/{id}/notifications`

- **Auth:** Session (`appointments:read`, `Modora-Workspace`) OR Bearer (`appointments:read`). Requires `appointment_booking` entitlement.
- **Query parameters:**
  - `limit`: optional integer `1..100` (default `25`, ASCII digits only)
  - `cursor`: optional opaque workspace-bound cursor (max 1024 chars, `SignedCursorCodec("booking.appointment_notifications.cursor")`)
  - Any unknown or repeated query parameter returns `400 validation_error`.
- **Body:** Must be empty (`400 validation_error`).
- **Order:** Ascending `(created_at, id)`.
- **Response `200 OK`:**
  ```json
  {
    "next": null,
    "previous": null,
    "results": [
      {
        "id": "uuid",
        "appointment_id": "uuid",
        "kind": "confirmed",
        "channel": "email",
        "locale": "ar",
        "status": "sent",
        "attempt_count": 1,
        "sent_at": "2027-01-09T12:00:02Z",
        "last_attempt_at": "2027-01-09T12:00:01Z",
        "next_retry_at": null,
        "last_error_code": null,
        "created_at": "2027-01-09T12:00:00Z",
        "updated_at": "2027-01-09T12:00:02Z"
      }
    ]
  }
  ```
- Strictly omits recipient email addresses, rendered email subjects/bodies, guest management codes, and raw SMTP error details.

## Error responses

| Status | `code` | Trigger |
| --- | --- | --- |
| 400 | `validation_error` | Invalid `limit`/`cursor`, unexpected query params, or non-empty body. |
| 401 | `authentication_required` | Missing/expired/revoked session or Bearer credential. |
| 403 | `permission_denied` | Missing `appointments:read` permission/scope or Origin mismatch. |
| 403 | `entitlement_required` | Workspace lacks enabled `appointment_booking` entitlement. |
| 404 | `not_found` | Appointment absent or belongs to another workspace. |
| 405 | `method_not_allowed` | Non-`GET` method (`Allow: GET`). |
| 429 | `rate_limited` | Shared Redis admission limit exceeded (`Retry-After` set). |
| 503 | `service_unavailable` | Redis or PostgreSQL unavailable. |
