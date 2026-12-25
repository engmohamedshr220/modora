# Operator reservation API

Browser clients use a live session and `Modora-Workspace` with CSRF on POST. Credential clients use an authorized secure integration channel without session or workspace selector. POST requires `appointments:write`. Detail requires `appointments:read`. Both require an active `appointment_booking` entitlement. Reject query parameters and reject a request body on GET. Use no-store. Unknown or foreign appointment/assignment/customer IDs and inactive assignment/customer records are concealed as 404. An authorized workspace without the entitlement receives 403.

## POST /v1/appointments

Accept a JSON object with exactly UUID strings `service_id`, `provider_id`, `location_id`, `customer_id`, and `starts_at`. Use canonical UUIDs and an RFC 3339 timestamp with an explicit UTC offset or Z. Normalize matching offsets to the same UTC fingerprint. The local time must be a quarter-hour mark and strictly in the future. Return 400 for bad inputs and 409 `booking_conflict` if a valid candidate no longer fits the current schedule, buffers or occupancy.

Require a syntactically valid `Idempotency-Key`. Scope it to workspace, actor identity and reservation operation. Respond with a validation problem on the `idempotency_key` field when the key is missing or invalid. First success returns 201 and `Location: /v1/appointments/{id}`. Replaying the same fingerprint returns the original 201 and body with `Idempotent-Replayed: true`. Changed fingerprints return 409 `idempotency_key_reused`. The response contains the initial ETag.

## GET /v1/appointments/{id}

Return 200 and the stored ETag. The response shape for create and detail includes UUID `id`, `service_id`, `provider_id`, `location_id`, nullable `customer_id`, UTC `starts_at` and `ends_at`, `time_zone`, `status`, `source`, integer `version`, and UTC `created_at` and `updated_at`. The source of new private reservations is dashboard for sessions and api for credentials. Creation returns confirmed and version 1. Detail reads remain accessible even if a referenced catalog record later becomes inactive.

## Event

One `appointment.created` event commits per successful reservation. Event data includes `object: "appointment"`, id, service_id, provider_id, location_id, UTC starts_at and ends_at, status and version. Availability read failures, rejected requests and replays emit no event.
