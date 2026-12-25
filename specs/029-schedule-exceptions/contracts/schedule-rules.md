# Schedule rules API

Both paths support GET with an empty body and PATCH with explicit `If-Match`. Use the same authority and `appointment_booking` entitlement as the [weekly hours API](../../028-provider-weekly-hours/contracts/schedules.md). Return 200 and no-store with `ETag: "vN"`. No-op requests with a current ETag preserve the version and emit no event. Missing, invalid and stale ETags return 428, 400 and 412 respectively. Unknown or foreign scope returns 404. The usual localized validation, entitlement and method errors apply.

## Recurring breaks

`/v1/schedules/{provider_id}/{location_id}/breaks` has no query parameters. The response includes `provider_id`, `location_id`, `time_zone`, `version`, and `weekly_breaks`. PATCH takes exactly `{"weekly_breaks":[{"weekday":1,"start_minute":720,"end_minute":780}]}`. The same half-open, ISO weekday, normalization and maximum eight intervals per day rules as weekly hours apply. Clearing a list stores no breaks. The break and weekly hours snapshots share a single version. A real break change emits `schedule.updated` with the weekly-hours event fields.

## Dated rules

`/v1/schedule_exceptions/{location_id}/{local_date}` takes an optional single `provider_id` UUID query parameter. Its absence selects a location holiday. Date must be a valid canonical `YYYY-MM-DD`. An unassigned provider pair or inactive location returns 404. A location holiday does not require a provider assignment.

PATCH takes exactly `mode` and `hours`. Modes are `inherit` and `closed` for either scope and `custom` for provider scope only. `hours` must be empty for inherited and closed modes. Custom hours contain one through eight `{"start_minute":540,"end_minute":720}` intervals, with the usual valid half-open, non-overlap rules. A default virtual day is inherited version zero. Resetting a stored row to inherit increments its version.

Response includes `location_id`, nullable `provider_id`, `local_date`, `time_zone`, `mode`, `hours`, `version` and `effective_hours`. Effective hours are a canonical interval array when a provider is selected and null for the location-wide rule. A location holiday returns empty provider effective hours. Custom provider hours entirely replace usual hours and recurring breaks on that date. Otherwise the usual day is weekly hours minus the recurring breaks.

The first real write emits `schedule_exception.created`, thereafter `schedule_exception.updated`. Event data contains `object: "schedule_exception"`, `id`, `provider_id`, `location_id`, `local_date`, `mode`, `version`, and UTC `updated_at`. No contact data.
