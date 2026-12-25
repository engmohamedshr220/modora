# Appointment calendar and booking history HTTP contract

Dual-channel read endpoints (`appointments:read` permission/scope + `appointment_booking` entitlement). All responses carry `Cache-Control: no-store` and `Modora-Request-Id`. Request bodies must be empty (`400 validation_error`).

## 1. Filtered booking history — `GET /v1/appointments`

Extends P4.08 `GET /v1/appointments` with optional allowlisted filters:
- `limit`: integer `1..100` (default `25`, ASCII digits only)
- `cursor`: opaque workspace-bound cursor (max 1024 chars)
- `status`: optional `Appointment.Status` enum
- `provider_id`, `location_id`, `service_id`, `customer_id`: optional canonical UUIDs
- `starts_from`, `starts_to`: optional paired offset-aware RFC 3339 timestamps (`starts_from < starts_to`, span `<= 31 days`). Providing only one bound returns `400 validation_error`.
- **Order:** ascending `(created_at, id)`.
- **Response `200 OK`:** `AppointmentPage` (`next`, `previous`, `results: Appointment[]`), with active filter parameters preserved in `next`/`previous` links.

## 2. Chronological calendar view — `GET /v1/appointment_calendar`

- **Required query parameters:**
  - `starts_from`: offset-aware RFC 3339 timestamp
  - `starts_to`: offset-aware RFC 3339 timestamp (`starts_from < starts_to`, span `<= 31 days`)
- **Optional query parameters:**
  - `limit` (`1..100`, default `25`), `cursor`, `status`, `provider_id`, `location_id`, `service_id`, `customer_id`
- **Order:** ascending `(starts_at, id)`.
- **Response `200 OK`:**
  ```json
  {
    "next": "https://example/v1/appointment_calendar?starts_from=...&starts_to=...&limit=25&cursor=...",
    "previous": null,
    "results": [
      {
        "id": "uuid",
        "service_id": "uuid",
        "service_name": { "en": "Consultation", "ar": "استشارة" },
        "provider_id": "uuid",
        "provider_name": { "en": "Dr. Ahmed", "ar": "د. أحمد" },
        "location_id": "uuid",
        "location_name": { "en": "Cairo Clinic", "ar": "عيادة القاهرة" },
        "customer_id": "uuid-or-null",
        "customer_name": "Layla Ahmed",
        "starts_at": "2027-01-10T08:00:00Z",
        "ends_at": "2027-01-10T08:30:00Z",
        "local_starts_at": "2027-01-10T10:00:00+02:00",
        "local_ends_at": "2027-01-10T10:30:00+02:00",
        "time_zone": "Africa/Cairo",
        "status": "confirmed",
        "approval_expires_at": null,
        "source": "public",
        "version": 2,
        "created_at": "2027-01-09T12:00:00Z",
        "updated_at": "2027-01-09T12:15:00Z"
      }
    ]
  }
  ```

## Error responses

| Status | `code` | Trigger |
| --- | --- | --- |
| 400 | `validation_error` | Missing/unpaired `starts_from`/`starts_to`, range `<= 0` or `> 31 days`, invalid UUID/timestamp/status/limit/cursor, extra or repeated query params, or non-empty body. |
| 401 | `authentication_required` | Missing/expired/revoked session or Bearer credential. |
| 403 | `permission_denied` | Missing `appointments:read` permission/scope or Origin mismatch. |
| 403 | `entitlement_required` | Workspace lacks enabled `appointment_booking` entitlement. |
| 404 | `not_found` | Workspace inaccessible to session caller. |
| 405 | `method_not_allowed` | Non-`GET` method (`Allow: GET`). |
| 429 | `rate_limited` | Shared Redis admission limit exceeded (`Retry-After` set). |
| 503 | `service_unavailable` | Redis or PostgreSQL unavailable. |
