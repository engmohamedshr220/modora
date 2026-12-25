# Appointment rescheduling data model

## Schema impact

None. Existing `Appointment` columns (`starts_at`, `ends_at`, `occupied_start`, `occupied_end`, `time_zone`, `status`, `approval_expires_at`, `booked_by_account`, `guest_access_digest`, `version`, `updated_at`) and indexes (`booking_appointment_occupancy`, `booking_appt_ws_cursor_idx`) support in-place rescheduling without a migration.

## Eligibility and deadline invariants (`apps/booking/domain/rescheduling.py`)

| Channel | Prior status | Required condition | Resulting `approval_expires_at` |
| --- | --- | --- | --- |
| Private | `confirmed` | `now < starts_at` | Unchanged |
| Private | `requested` | `approval_expires_at is not None and now < approval_expires_at and now < starts_at` | `min(approval_expires_at, new_starts_at)` |
| Public | `confirmed` | `public_change_allowed(now, starts_at, cutoff_minutes)` | Unchanged |
| Public | `requested` | `approval_expires_at is not None and now < approval_expires_at and public_change_allowed(now, starts_at, cutoff_minutes)` | `min(approval_expires_at, new_starts_at)` |
| Any | All other statuses | Rejected (`409 invalid_state_transition`) | Unchanged |

Proof that `booking_appointment_deadline` check constraint (`approval_expires_at <= starts_at`) always holds for `requested`:
- Eligibility requires `now < approval_expires_at` and slot validation requires `now < new_starts_at`.
- Setting `new_approval_expires_at = min(approval_expires_at, new_starts_at)` guarantees `now < new_approval_expires_at <= new_starts_at` and prevents visitors from extending their approval window by rescheduling later.

## Self-exclusion occupancy invariant

When computing `occupied_appointment_intervals(workspace_id, provider_id, start, end, now, exclude_appointment_id=appointment.pk)`:
- Excludes ONLY `pk=appointment.pk` within `workspace_id`.
- Still checks all other `confirmed`, `checked_in`, and unexpired `requested` appointments for `provider_id` across all locations in `workspace_id`.
- Still enforces the provider's effective working windows (weekly hours, breaks, location holidays, provider-date exceptions) for the full buffered `[new_occupied_start, new_occupied_end)`.

## Durable idempotency scopes

- **Private** (optional `Idempotency-Key`):
  - `caller_type`: `"member"` or `"api_credential"`
  - `caller_id`: `member_id` or `credential_id`
  - `operation`: `"appointment.reschedule"`
  - `method`: `"POST"`, `route`: `f"/v1/appointments/{appointment_id}/reschedule"`
  - `payload`: `{"appointment_id": str(appointment_id), "starts_at": _utc_timestamp(new_starts_at)}`
- **Public** (required canonical UUID4 `Idempotency-Key`):
  - `caller_type`: `"public_guest"` (`caller_id = UUID(hex=guest_digest[:32])`) or `"public_account"` (`caller_id = account.id`)
  - `operation`: `"appointment.reschedule_public"`
  - `method`: `"POST"`, `route`: `f"/v1/public/profiles/{{slug}}/appointments/{appointment_id}/reschedule"`
  - `payload`: `{"appointment_id": str(appointment_id), "starts_at": _utc_timestamp(new_starts_at), "guest_access_digest": guest_digest}`
  - Ownership proof (`booked_by_account_id == account.id` or `hmac.compare_digest(guest_digest, appointment.guest_access_digest)`) MUST pass BEFORE `IdempotencyService.run_atomic` executes so unauthorized callers cannot probe or replay receipts.

## Event payload (`appointment.rescheduled`)

```json
{
  "object": "appointment",
  "id": "<uuid>",
  "service_id": "<uuid>",
  "provider_id": "<uuid>",
  "location_id": "<uuid>",
  "previous_starts_at": "2027-01-10T08:00:00Z",
  "previous_ends_at": "2027-01-10T08:30:00Z",
  "starts_at": "2027-01-10T09:00:00Z",
  "ends_at": "2027-01-10T09:30:00Z",
  "status": "confirmed",
  "version": 2,
  "updated_at": "2027-01-09T12:00:00Z"
}
```

Strictly exclude PII, customer contact fields, `booked_by_account_id`, and `management_code` / `guest_access_digest`.
