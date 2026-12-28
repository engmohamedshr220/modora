# HTTP & Event Contracts: Reserve Rooms, Courts or Equipment with Required Providers (P7.02)

**Feature**: `053-exclusive-resource-reservations`  
**OpenAPI Version**: `3.1.0`  
**OpenAPI Delta**: `+0` paths (`95 -> 95`), `+0` operations (`126 -> 126`) — strictly additive, backward-compatible parameters and fields on existing `/v1` appointment endpoints.

All responses keep `Modora-Request-Id`, `Cache-Control: no-store`, and RFC 9457 bilingual `application/problem+json` errors (`Accept-Language`: `en`, `ar`).

---

## 1. Additive Schema Extensions

### `Appointment` (Extended)
Adds canonical sorted `"resource_ids"` (always present as an array of UUID strings; `[]` when no resources are attached):
```json
{
  "id": "8e1a0000-0000-4000-8000-000000000001",
  "service_id": "11110000-0000-4000-8000-000000000001",
  "provider_id": "22220000-0000-4000-8000-000000000001",
  "location_id": "33330000-0000-4000-8000-000000000001",
  "customer_id": "44440000-0000-4000-8000-000000000001",
  "resource_ids": [
    "5f6a0000-0000-4000-8000-000000000001",
    "5f6a0000-0000-4000-8000-000000000002"
  ],
  "starts_at": "2027-01-10T16:00:00Z",
  "ends_at": "2027-01-10T17:00:00Z",
  "time_zone": "Africa/Cairo",
  "status": "confirmed",
  "approval_expires_at": null,
  "source": "dashboard",
  "version": 1,
  "created_at": "2027-01-09T10:00:00Z",
  "updated_at": "2027-01-09T10:00:00Z"
}
```

### `CalendarResourceSummary` (New Component Schema)
```json
{
  "id": "5f6a0000-0000-4000-8000-000000000001",
  "code": "pitch-1",
  "resource_type": "court",
  "name": {"en": "Pitch 1", "ar": "ملعب 1"}
}
```

### `AppointmentCalendarItem` (Extended)
Inherits `resource_ids: string[]` from `Appointment` and adds `"resources": [CalendarResourceSummary]` (ordered identically to `resource_ids`; `[]` when no resources attached).

### `AppointmentAvailability` (Extended)
Adds `"resource_ids": string[]` (canonical sorted UUID strings matching the queried `resource_ids`, or `[]` when omitted).

---

## 2. Extended Endpoint Contracts

### 2.1 `GET /v1/appointment_availability` (`getAppointmentAvailability`)
- **New Optional Query Parameter**:
  - `resource_ids`: comma-separated list of `1..10` distinct canonical lowercase UUIDs (e.g., `resource_ids=5f6a...-0001,5f6a...-0002`).
  - Validation: empty string, empty segments (e.g. `a,,b`), duplicates, non-canonical UUID, or `> 10` IDs -> `400 validation_error`, field `"resource_ids"`.
- **Entitlement**:
  - When `resource_ids` is omitted: requires `appointment_booking`.
  - When `resource_ids` is present: requires `appointment_booking` AND `resource_management` (`403 entitlement_required` if either is disabled).
- **Resource Verification**:
  - Every ID in `resource_ids` MUST be an `active` `BookableResource` in `workspace_id` at `location_id` and allowed by the caller's `ActorScope`; otherwise returns uniform `404 not_found`.
- **Response `200`**: `AppointmentAvailability` with slots avoiding coalesced `(provider + shared-provider + all requested resources)` occupied intervals, plus `"resource_ids": [...]`.

### 2.2 `POST /v1/appointments` (`createAppointment`)
- **Request Body** (allowed keys: `service_id`, `provider_id`, `location_id`, `customer_id`, `starts_at`, and **optional** `resource_ids`):
  ```json
  {
    "service_id": "11110000-0000-4000-8000-000000000001",
    "provider_id": "22220000-0000-4000-8000-000000000001",
    "location_id": "33330000-0000-4000-8000-000000000001",
    "customer_id": "44440000-0000-4000-8000-000000000001",
    "starts_at": "2027-01-10T18:00:00+02:00",
    "resource_ids": [
      "5f6a0000-0000-4000-8000-000000000001",
      "5f6a0000-0000-4000-8000-000000000002"
    ]
  }
  ```
- **Validation**:
  - `resource_ids` (optional): JSON array of `0..10` distinct canonical UUID strings; invalid type, duplicate, invalid UUID, or `> 10` items -> `400 validation_error`, field `"resource_ids"`.
- **Idempotency Fingerprint**:
  - Includes `"resource_ids": [str(uid) for uid in sorted(resource_ids)]` when non-empty (Wait: keeping existing fingerprint format identical when `resource_ids` is empty ensures 100% compatibility with existing idempotency records: include `"resource_ids"` in fingerprint when `command.resource_ids` is non-empty, or always — since keys are fresh per request, including `"resource_ids": [str(u) for u in command.resource_ids]` when `command.resource_ids` is non-empty means `[]` and omitted hash identically, while `[R1]` and `[]` hash distinctly -> `409 idempotency_key_reused`!).
- **Entitlement & Scope**:
  - Checked under lock strictly AFTER actor/RBAC/credential checks. Non-empty `resource_ids` requires `resource_management`.
  - Any missing/inactive/archived/wrong-location/cross-tenant/out-of-scope resource -> `404 not_found` (zero partial writes/events).
- **Atomic Conflict Rule**:
  - If the provider OR ANY requested resource has an overlapping occupied `[occupied_start, occupied_end)` interval -> `409 booking_conflict` (bilingual: `"This appointment time or selected resource is no longer available."` / `"هذا الوقت أو المورد المحدد لم يعد متاحاً لحجز الموعد."`), rolling back the entire transaction with zero `Appointment` rows, zero `AppointmentResource` rows, zero events, and zero notifications.
- **Response `201`**: `Appointment` (including sorted `resource_ids`) + `ETag: "v1"` + `Location` (+ `Idempotent-Replayed: true` on replay).

### 2.3 `GET /v1/appointments` (`listAppointments`) & `GET /v1/appointment_calendar` (`getAppointmentCalendar`)
- **New Optional Query Parameter**:
  - `resource_id`: single canonical UUID string. Invalid UUID -> `400 validation_error`, field `"resource_id"`.
  - When `resource_id` is provided: requires `resource_management` entitlement in addition to `appointment_booking` (`403 entitlement_required` if disabled).
  - Filters results to appointments linked to `resource_id` (within the caller's `ActorScope`). Included in pagination `next`/`previous` links.
- **Response `200`**:
  - `GET /v1/appointments`: each item includes canonical sorted `resource_ids: string[]`.
  - `GET /v1/appointment_calendar`: each item includes `resource_ids: string[]` AND `resources: CalendarResourceSummary[]` fetched in O(1) queries (`<= 6` queries total).

### 2.4 `GET /v1/appointments/{id}` (`getAppointment`)
- **Response `200`**: `Appointment` including canonical sorted `resource_ids: string[]` + `ETag`.

### 2.5 `POST /v1/appointments/{id}/reschedule` (`rescheduleAppointment`)
- **Request Body** (allowed keys: required `starts_at`, optional `resource_ids`):
  - When `resource_ids` is omitted: retains the appointment's existing attached `resource_ids`, verifies `resource_management` entitlement (if non-empty), verifies all retained resources are still `active` at `appointment.location_id` (if any became `inactive`/`archived` -> `409 booking_conflict`), and checks coalesced occupancy excluding `appointment.pk`.
  - When `resource_ids` is explicitly provided (`0..10` distinct canonical UUIDs):
    - If non-empty: requires `resource_management` entitlement, validates all IDs are `active`, at `appointment.location_id`, and in `ActorScope` (`404 not_found` otherwise).
    - Checks coalesced occupancy excluding `appointment.pk` (`409 booking_conflict` on conflict — keeping original slot AND original resources untouched).
    - Atomically replaces `AppointmentResource` rows in the same transaction as updating `Appointment`.
- **Idempotency**: Fingerprint includes `starts_at` and (when explicitly provided) canonical sorted `resource_ids`.
- **Response `200`**: `Appointment` (with updated `version`, `starts_at`, `ends_at`, and `resource_ids`) + updated `ETag`.

### 2.6 `POST /v1/appointments/{id}/cancel` (`cancelAppointment`) & Decisions / Outcomes
- No request contract changes.
- Response `200` includes `resource_ids: string[]`.
- Cancelling or declining transitions `Appointment.status` out of active states, releasing all attached resources automatically and exactly once.

---

## 3. Webhook Event Payload Extensions (Additive, PII-Free)

Existing event types carry additive `"resource_ids"` (UUID strings only — zero resource names, descriptions, or PII):
- **`appointment.created`**: adds `"resource_ids": ["<uuid>", ...]`.
- **`appointment.rescheduled`**: adds `"previous_resource_ids": ["<uuid>", ...]` and `"resource_ids": ["<uuid>", ...]`.
- **`appointment.confirmed`**, **`appointment.declined`**, **`appointment.cancelled`**, **`appointment.checked_in`**, **`appointment.completed`**, **`appointment.no_show`**: add `"resource_ids": ["<uuid>", ...]`.

Rolled-back reservations and reschedules emit **zero** events.
