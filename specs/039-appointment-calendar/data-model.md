# Appointment calendar and booking history data model

## New indexes (`apps/booking/migrations/0007_appointment_calendar_indexes.py`)

Add two B-tree indexes to `Appointment.Meta.indexes`:
1. `models.Index(fields=("workspace", "starts_at", "id"), name="booking_appt_ws_starts_idx")` — backs chronological calendar range scans and `(starts_at, id)` keyset pagination.
2. `models.Index(fields=("workspace", "customer", "created_at", "id"), name="booking_appt_ws_cust_idx")` — backs per-customer booking history queries.

## Calendar range invariants (`apps/booking/domain/calendar.py`)

- `MAX_CALENDAR_RANGE = timedelta(days=31)`
- Both `starts_from` and `starts_to` must be offset-aware datetimes normalized to UTC.
- `starts_from < starts_to` (strictly positive interval).
- `starts_to - starts_from <= MAX_CALENDAR_RANGE` (at most 31 days).
- Query filter uses half-open `[starts_from, starts_to)`: `starts_at__gte=starts_from, starts_at__lt=starts_to`.

## Keyset pagination order

- `GET /v1/appointments`: ascending `(created_at, id)` using `SignedCursorCodec("booking.appointments.cursor")`.
- `GET /v1/appointment_calendar`: ascending `(starts_at, id)` using `SignedCursorCodec("booking.appointment_calendar.cursor")`.
  - Forward (`next`): `(starts_at > cursor_ts) | (starts_at == cursor_ts & id > cursor_id)`, `order_by("starts_at", "id")[:limit + 1]`.
  - Backward (`previous`): `(starts_at < cursor_ts) | (starts_at == cursor_ts & id < cursor_id)`, `order_by("-starts_at", "-id")[:limit + 1]`, reversed in Python.

## Calendar projection shape (`AppointmentCalendarItem`)

- Single query via `.select_related("service", "provider", "location", "customer")`.
- Fields: `id`, `service_id`, `service_name` (`{en, ar}`), `provider_id`, `provider_name` (`{en, ar}`), `location_id`, `location_name` (`{en, ar}`), `customer_id`, `customer_name` (nullable string from `customer.full_name` when linked; `null` for guest bookings), `starts_at` (UTC), `ends_at` (UTC), `local_starts_at` (offset-bearing in `time_zone`), `local_ends_at` (offset-bearing in `time_zone`), `time_zone`, `status`, `approval_expires_at`, `source`, `version`, `created_at`, `updated_at`.
- Strictly exclude `guest_email`, `guest_access_digest`, `booked_by_account_id`, and `customer.email`/`customer.phone`/`customer.notes`.
