# Availability API

Authenticate a platform session with `Modora-Workspace` or an HTTPS workspace credential scoped to `appointments:read` without session or selector headers. Enforce `appointment_booking`. Both endpoints are read-only, reject request bodies, use no-store, and return localized 400 errors for invalid parameters. Unknown, foreign, inactive, capacity or unassigned targets are concealed as 404. Return 403 if the otherwise authorized workspace lacks the entitlement.

## GET /v1/appointment_offerings

Accept optional `cursor`, with a page size of 25 and no other query parameters. Use a separate, workspace-bound signed cursor. Return standard `{results,next,previous}` with absolute continuation links. Each item contains the UUIDs `service_id`, `provider_id`, `location_id`, bilingual maps `service_name`, `provider_name`, `location_name`, and `time_zone`. Include only active eligible appointment assignments.

## GET /v1/appointment_availability

Require exactly one value each of `service_id`, `provider_id`, `location_id` and `date`. Use canonical UUIDs and a canonical `YYYY-MM-DD` date with years 0002–9998 so buffered bounds fit supported date arithmetic. Any valid past date returns an empty slot list. For example, a Cairo consultation returns this shape.

```json
{
  "service_id": "f1810000-0000-4000-8000-000000000001",
  "provider_id": "f1810000-0000-4000-8000-000000000002",
  "location_id": "f1810000-0000-4000-8000-000000000003",
  "date": "2030-01-07",
  "time_zone": "Africa/Cairo",
  "duration_minutes": 30,
  "slots": [{
    "starts_at": "2030-01-07T07:00:00Z",
    "ends_at": "2030-01-07T07:30:00Z",
    "local_starts_at": "2030-01-07T09:00:00+02:00",
    "local_ends_at": "2030-01-07T09:30:00+02:00"
  }]
}
```

Candidate starts are local quarter-hour marks. Skip nonexistent times and return distinct UTC instants for repeated times. Sort by UTC start. Slots start strictly after the query instant. Duration and buffers are elapsed minutes. The complete buffered span must be covered by working hours. Omit overlapping live reservations across this provider's locations. Expired requests are ignored from their deadline onward. A read is advisory and exposes no appointment or customer records.
