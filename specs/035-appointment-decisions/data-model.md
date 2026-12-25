# Appointment decisions data model

## Existing `Appointment` columns reused (no schema column changes)

- `status`: `requested` -> `confirmed` (on `confirm`) or `requested` -> `declined` (on `decline`).
- `approval_expires_at`: preserved on the row when transitioning from `requested` to `confirmed` or `declined`. The existing `booking_appointment_deadline` check constraint (`~Q(status="requested") | Q(approval_expires_at__isnull=False, approval_expires_at__lte=F("starts_at"))`) remains satisfied.
- `version`: incremented by 1 on each committed transition (`version += 1`).
- `updated_at`: set to `max(now, appointment.updated_at + timedelta(microseconds=1))`.
- `occupied_start`, `occupied_end`: unchanged. `occupied_appointment_intervals` in `apps/booking/application/availability.py` already treats `confirmed` and `checked_in` as unconditionally occupied, `requested` as occupied strictly when `approval_expires_at > now`, and `declined` as unoccupied.

## New index (`apps/booking/migrations/0006_appointment_listing_index.py`)

Add a B-tree index on `Appointment`:
- `models.Index(fields=("workspace", "created_at", "id"), name="booking_appt_ws_cursor_idx")`

This backs cursor-paginated `GET /v1/appointments` ordered by `("created_at", "id")` without sequential scans.

## Transition invariants (`apps/booking/domain/decisions.py`)

| Action | Allowed prior status | Deadline check | Next status | Event emitted |
| --- | --- | --- | --- | --- |
| `confirm` | `requested` | `approval_expires_at is not None and now < approval_expires_at` | `confirmed` | `appointment.confirmed` |
| `decline` | `requested` | `approval_expires_at is not None and now < approval_expires_at` | `declined` | `appointment.declined` |

Any other prior status (`confirmed`, `declined`, `cancelled`, `expired`, `checked_in`, `completed`, `no_show`) or `now >= approval_expires_at` raises `InvalidAppointmentTransition` (`409 invalid_state_transition`).

## Durable idempotency scope (when `Idempotency-Key` header is supplied)

- `workspace_id`: authorized workspace UUID
- `caller_type`: `"member"` or `"api_credential"`
- `caller_id`: `member_id` or `credential_id`
- `operation`: `"appointment.confirm"` or `"appointment.decline"`
- `method`: `"POST"`
- `route`: `f"/v1/appointments/{appointment_id}/{decision}"`
- `payload`: `{"appointment_id": str(appointment_id), "decision": decision}`
- Stored `response_status`: `200`; `response_body`: the committed `appointment_snapshot` dict (no PII, no secrets).

## Event payload (`appointment.confirmed` / `appointment.declined`)

```json
{
  "object": "appointment",
  "id": "<uuid>",
  "service_id": "<uuid>",
  "provider_id": "<uuid>",
  "location_id": "<uuid>",
  "starts_at": "2027-01-10T08:00:00Z",
  "ends_at": "2027-01-10T08:30:00Z",
  "status": "confirmed",
  "previous_status": "requested",
  "version": 2,
  "updated_at": "2027-01-09T12:00:00Z"
}
```

Strictly exclude `guest_full_name`, `guest_email`, `guest_access_digest`, `booked_by_account_id`, and customer contact fields from event payloads and logs.
