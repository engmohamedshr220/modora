# Weekly schedule API

`GET` and `PATCH /v1/schedules/{provider_id}/{location_id}`. Use canonical UUID path segments. No query parameters. GET has an empty body. Browser requests use the platform session and `Modora-Workspace` header with CSRF on PATCH. Bearer clients use secure transport, no session/selector header, and `catalog:read` or `catalog:write`. Both channels require `appointment_booking`.

GET returns HTTP 200 with `ETag: "vN"` and no-store. Its JSON contains `provider_id`, `location_id`, `time_zone` (IANA identifier), `version` (integer), and `weekly_hours` (array). A pair without saved hours returns `"v0"`, version zero and an empty array.

PATCH replaces only weekly hours, needs `If-Match` with the exact ETag, and accepts a JSON object with exactly one field.

```json
{"weekly_hours":[{"weekday":1,"start_minute":540,"end_minute":720},{"weekday":1,"start_minute":780,"end_minute":1020}]}
```

Weekdays are ISO 1–7. Start must be in 0–1439, end in 1–1440 and end greater than start. Each weekday has up to eight intervals. Booleans, overlap, and additional fields are invalid. Empty hours close the week. Return HTTP 200 with canonical sorted snapshot and ETag. A canonical no-op preserves version and emits no event, including when replacing a virtual empty week with empty hours.

Common structured errors apply. Missing precondition returns 428, invalid syntax 400 and stale version 412. Unknown or out-of-scope/inactive provider or location and pairs without a same-workspace active service assignment return 404. Without the module grant return 403 `entitlement_required`. A browser member outside the authorized workspace receives a concealed 404. Payload validation returns 400 `validation_error`.

`schedule.updated` contains object `schedule`, id, provider_id, location_id, version and UTC updated_at in data. Delivery follows the existing transactional event publisher.
