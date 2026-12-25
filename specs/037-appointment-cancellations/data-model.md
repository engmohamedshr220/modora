# Appointment cancellation data model

## Schema impact

None. `Appointment.Status.CANCELLED` (`"cancelled"`) and all ownership, deadline, and version columns already exist.

## Eligibility matrix (`apps/booking/domain/cancellations.py`)

| Channel | Prior status | Required condition | Next status |
| --- | --- | --- | --- |
| Private | `confirmed` | `now < starts_at` | `cancelled` |
| Private | `requested` | `approval_expires_at is not None and now < approval_expires_at and now < starts_at` | `cancelled` |
| Public | `confirmed` | `public_change_allowed(now, starts_at, cutoff_minutes)` | `cancelled` |
| Public | `requested` | `approval_expires_at is not None and now < approval_expires_at and public_change_allowed(now, starts_at, cutoff_minutes)` | `cancelled` |
| Any | `cancelled`, `declined`, `expired`, `checked_in`, `completed`, `no_show` | Rejected (`409 invalid_state_transition`) | Unchanged |

## Durable idempotency scopes

- **Private** (optional `Idempotency-Key`):
  - `caller_type`: `"member"` or `"api_credential"`
  - `caller_id`: `member_id` or `credential_id`
  - `operation`: `"appointment.cancel"`
  - `method`: `"POST"`, `route`: `f"/v1/appointments/{appointment_id}/cancel"`
  - `payload`: `{"appointment_id": str(appointment_id)}`
- **Public** (required canonical UUID4 `Idempotency-Key`):
  - `caller_type`: `"public_guest"` (`caller_id = UUID(hex=guest_digest[:32])`) or `"public_account"` (`caller_id = account.id`)
  - `operation`: `"appointment.cancel_public"`
  - `method`: `"POST"`, `route`: `f"/v1/public/profiles/{{slug}}/appointments/{appointment_id}/cancel"`
  - `payload`: `{"appointment_id": str(appointment_id), "guest_access_digest": guest_digest}`
  - Ownership proof MUST pass BEFORE `IdempotencyService.run_atomic`.

## Event payload (`appointment.cancelled`)

```json
{
  "object": "appointment",
  "id": "<uuid>",
  "service_id": "<uuid>",
  "provider_id": "<uuid>",
  "location_id": "<uuid>",
  "starts_at": "2027-01-10T08:00:00Z",
  "ends_at": "2027-01-10T08:30:00Z",
  "status": "cancelled",
  "previous_status": "confirmed",
  "version": 2,
  "updated_at": "2027-01-09T12:00:00Z"
}
```

Strictly exclude PII, customer contact details, `booked_by_account_id`, and `management_code` / `guest_access_digest`.
