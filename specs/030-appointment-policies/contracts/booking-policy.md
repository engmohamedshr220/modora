# Booking policy API

Both resources support GET with no body and PATCH with JSON, no query parameters, and exact current `If-Match: "vN"`. Return 200, `ETag: "vN"` and no-store. A canonical no-op keeps the existing version and emits no event. Missing and stale version return 428 and 412. Invalid JSON shape, precondition or values return structured 400. Use private session plus workspace header and CSRF, or HTTPS workspace credential without session or selector header. Session permissions and credential scopes are `booking_policy:read` and `booking_policy:write`. Both need `appointment_booking`. A missing/foreign workspace or inactive/foreign/capacity service returns concealed 404. An authenticated permitted caller with no feature entitlement receives 403.

## Workspace policy

`/v1/booking_policy` PATCH accepts exactly these fields. GET/PATCH return them plus integer `version`.

| Field | Type and default |
| --- | --- |
| `buffer_before_minutes` | Integer 0–1440, default 0 |
| `buffer_after_minutes` | Integer 0–1440, default 0 |
| `public_booking_enabled` | Boolean, default false |
| `approval_required` | Boolean, default true |
| `approval_timeout_minutes` | Integer 1–10080 or null, default null. Required if public booking and approval are enabled. |
| `public_change_cutoff_minutes` | Integer 0–10080 or null, default null. Required if public booking is enabled. |

Public cancellation and rescheduling use the same cutoff measured in minutes before the start. The cutoff is inclusive while the appointment is still in the future. A pending request expires at the earlier of start and its configured deadline. Workspace personnel may take separately authorized actions according to lifecycle rules.

## Service buffer

`/v1/appointment_buffers/{service_id}` PATCH accepts exactly `buffer_before_minutes` and `buffer_after_minutes`. Supply two bounded integers or two nulls for inheritance. Response includes these override values, `service_id`, `version`, `effective_buffer_before_minutes` and `effective_buffer_after_minutes`. A virtual override is inherited with version zero. Clearing a stored override increments its version, allowing callers to distinguish old edit versions.

## Events

`booking_policy.updated` and `appointment_buffer.updated` are recorded once per real change with data matching the object name, identifier, version and UTC updated_at. Buffer events also include service_id. Both are subscribable through the existing webhook workflow.
