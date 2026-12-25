# Appointment outcomes data model

## Schema impact

None. `Appointment.Status` already defines `CHECKED_IN` (`"checked_in"`), `COMPLETED` (`"completed"`), and `NO_SHOW` (`"no_show"`).

## Transition invariants (`apps/booking/domain/outcomes.py`)

| Action | Allowed prior status | Time guard | Next status | Event type | Occupancy after commit |
| --- | --- | --- | --- | --- | --- |
| `check_in` | `confirmed` | None (early arrival allowed) | `checked_in` | `appointment.checked_in` | Occupied |
| `complete` | `checked_in` | None | `completed` | `appointment.completed` | Released |
| `no_show` | `confirmed` | `now >= starts_at` | `no_show` | `appointment.no_show` | Released |

Any other prior status or `now < starts_at` for `no_show` raises `ValueError("invalid_state_transition")` -> `409 invalid_state_transition`.

## Durable idempotency scope (when `Idempotency-Key` is supplied)

- `workspace_id`: authorized workspace UUID
- `caller_type`: `"member"` or `"api_credential"`
- `caller_id`: `member_id` or `credential_id`
- `operation`: `"appointment.outcome"` (shared across all three outcome actions so reusing a key across actions or appointments returns `409 idempotency_key_reused`)
- `method`: `"POST"`
- `route`: `f"/v1/appointments/{appointment_id}/{action}"`
- `payload`: `{"appointment_id": str(appointment_id), "action": action}`

## Event payload (`appointment.checked_in`, `appointment.completed`, `appointment.no_show`)

```json
{
  "object": "appointment",
  "id": "<uuid>",
  "service_id": "<uuid>",
  "provider_id": "<uuid>",
  "location_id": "<uuid>",
  "starts_at": "2027-01-10T08:00:00Z",
  "ends_at": "2027-01-10T08:30:00Z",
  "status": "checked_in",
  "previous_status": "confirmed",
  "version": 2,
  "updated_at": "2027-01-10T07:55:00Z"
}
```

Strictly exclude PII, customer contact details, `booked_by_account_id`, and guest fields.
