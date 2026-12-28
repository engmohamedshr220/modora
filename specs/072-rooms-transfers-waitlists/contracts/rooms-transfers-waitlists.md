# API & Event Contract: Coordinate Rooms, Transfers and Waitlists (P13.03)

**Feature**: `072-rooms-transfers-waitlists`  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md)  
**Shared Contract**: Both Backend and Frontend implement strictly against this contract.

## Authentication, Authorization, Entitlements & Headers

- **Dual-channel parity**:
  - **Session**: Cookie + `Modora-Workspace` (+ CSRF/same-origin on `POST`). Reads: `READ_APPOINTMENTS`; Writes: `WRITE_APPOINTMENTS` (`owner`, `receptionist`, `provider`, subject to fail-closed `ActorScope`).
  - **Bearer API credential**: Reads: `appointments:read`; Writes: `appointments:write` (`403 permission_denied` if missing).
- **Entitlements** (always checked AFTER authority):
  - `GET /v1/room_coordination`: `appointment_booking` + `resource_management`.
  - `POST /v1/appointments/{id}/transfer`: `appointment_booking` (+ `resource_management` if `resource_ids` is non-empty).
  - `/v1/appointment_waitlist*`: `appointment_booking` (+ `resource_management` on `/promote` if `resource_ids` is non-empty).
- **Headers**: `Cache-Control: no-store`, `ETag: "v<version>"`, `If-Match: "v<version>"` (required on waitlist `/promote` and `/cancel`), optional `Idempotency-Key` on `POST` mutations (`Idempotent-Replayed: true` on replay).

---

## 1. `GET /v1/room_coordination`

Coordinated room/resource schedule view for a location over 1–7 days.

The response is bounded: at most 100 authorized active resources, 1,000 matching
appointments, and 1,000 coalesced opaque partner intervals. Partner occupancy is
streamed and coalesced before the limit, so the response does not reveal the number
of underlying partner appointments. If a limit is exceeded,
the server returns `400 validation_error` without a partial schedule. The operator
can select one resource or narrow the date range and retry. Limits are applied after
workspace and organizational scope filtering; partner results remain opaque.

- **Query parameters** (unknown/repeated -> `400 validation_error`):
  - `location_id`: required canonical UUID
  - `start_date`: required `YYYY-MM-DD`
  - `end_date`: required `YYYY-MM-DD` (max 7 days inclusive)
  - `resource_id`: optional canonical UUID (filter to one room at that location)
  - `grant_id`: optional canonical UUID (active incoming `FreeBusyGrant` with `subject_type == "resource"` targeting this workspace; invalid/pending/revoked/expired/wrong-subject -> `404 not_found`)
- **ActorScope**: Location (and resource if provided) MUST be within `ActorScope`, else `404 not_found`.
- **Response (`200 OK`)**:
```json
{
  "location_id": "...",
  "location_name": {"en": "Main Clinic", "ar": "العيادة الرئيسية"},
  "time_zone": "Africa/Cairo",
  "start_date": "2026-12-28",
  "end_date": "2026-12-30",
  "rooms": [
    {
      "resource_id": "...",
      "code": "room-101",
      "resource_type": "room",
      "name": {"en": "Exam Room 101", "ar": "غرفة الفحص ١٠١"},
      "appointments": [
        {
          "id": "...",
          "provider_id": "...",
          "service_id": "...",
          "status": "confirmed",
          "starts_at": "2026-12-28T09:00:00Z",
          "ends_at": "2026-12-28T09:30:00Z",
          "occupied_start": "2026-12-28T09:00:00Z",
          "occupied_end": "2026-12-28T09:30:00Z",
          "local_starts_at": "2026-12-28T11:00:00+02:00",
          "local_ends_at": "2026-12-28T11:30:00+02:00"
        }
      ]
    }
  ],
  "opaque_partner_busy_intervals": [
    {
      "occupied_start": "2026-12-28T10:00:00Z",
      "occupied_end": "2026-12-28T11:00:00Z",
      "reason": "unavailable"
    }
  ]
}
```

---

## 2. `POST /v1/appointments/{id}/transfer`

Atomically transfer a `requested` (unexpired) or `confirmed` appointment to a new provider, location, start time, and optional resources.

- **Headers**: Optional `Idempotency-Key`.
- **Request body** (unknown keys -> `400 validation_error`):
```json
{
  "provider_id": "00000000-0000-4000-8000-000000000011",
  "location_id": "00000000-0000-4000-8000-000000000012",
  "starts_at": "2026-12-29T10:00:00Z",
  "resource_ids": ["00000000-0000-4000-8000-000000000013"]
}
```
  - `provider_id`: required canonical UUID
  - `location_id`: required canonical UUID
  - `starts_at`: required ISO-8601 UTC aware datetime
  - `resource_ids`: optional list of `0..10` distinct canonical UUIDs (default `[]`)
- **Validation & error outcomes**:
  - Source appointment or destination offering/resources not found or outside `ActorScope` -> `404 not_found`
  - Appointment not in `confirmed` or unexpired `requested` -> `409 invalid_state_transition`
  - Destination provider/resource unavailable or conflicts (including cross-organization shared-provider conflict) -> generic `409 booking_conflict` (rolls back completely; zero other-tenant leakage)
- **Response (`200 OK`)**: standard `Appointment` snapshot (updated `provider_id`, `location_id`, `starts_at`, `ends_at`, `occupied_start`, `occupied_end`, `resource_ids`).

---

## 3. Operational Appointment Waitlist Endpoints

### Waitlist Entry Representation
```json
{
  "id": "...",
  "workspace_id": "...",
  "customer_id": "...",
  "service_id": "...",
  "location_id": "...",
  "provider_id": null,
  "branch_id": null,
  "department_id": null,
  "preferred_start": "2026-12-28T08:00:00Z",
  "preferred_end": "2026-12-28T17:00:00Z",
  "priority": "urgent",
  "status": "waiting",
  "promoted_appointment_id": null,
  "version": 1,
  "created_at": "2026-12-27T12:00:00Z",
  "updated_at": "2026-12-27T12:00:00Z"
}
```

### `GET /v1/appointment_waitlist`
- Query params: `limit` (`1..100`, default `25`), `cursor`, `location_id`, `service_id`, `provider_id`, `status` (`waiting|promoted|cancelled|expired`), `priority` (`normal|urgent`).
- Enforces `ActorScope` on `branch_id`/`department_id`.
- Response (`200 OK`): `{ "results": [WaitlistEntry, ...], "next": string | null, "previous": string | null }`.

### `POST /v1/appointment_waitlist`
- Optional `Idempotency-Key`.
- Body: `{ customer_id, service_id, location_id, provider_id?, preferred_start, preferred_end, priority? ("normal"|"urgent") }`.
- Validates active customer (`get_active_capacity_customer`), active service & location (within `ActorScope`), optional active provider, and `preferred_start < preferred_end` (max 30 days span).
- Response (`201 Created`): `ETag: "v1"`, body = `WaitlistEntry`.

### `GET /v1/appointment_waitlist/{id}`
- Enforces `ActorScope` (`404` if out of scope).
- Response (`200 OK`): `ETag: "v<version>"`, body = `WaitlistEntry`.

### `POST /v1/appointment_waitlist/{id}/promote`
- Required `If-Match: "v<version>"` (`428` missing, `412` stale); optional `Idempotency-Key`.
- Body: `{ provider_id, starts_at, resource_ids?: [...] }`.
- Atomically reserves a `confirmed` appointment (using waitlist entry's `customer_id`, `service_id`, `location_id`) and sets waitlist entry `status="promoted"`, `promoted_appointment_id=appointment.id`, `version += 1`.
- Error outcomes: out-of-scope / missing -> `404`; not `waiting` -> `409 invalid_state_transition`; slot/provider/resource conflict -> `409 booking_conflict` (rolls back completely; entry stays `waiting`).
- Response (`200 OK`): `ETag: "v<version>"`, body = `{ "entry": WaitlistEntry, "appointment": Appointment }`.

### `POST /v1/appointment_waitlist/{id}/cancel`
- Required `If-Match: "v<version>"`; optional `Idempotency-Key`; empty body `{}` or empty.
- Transitions `waiting -> cancelled`, increments `version`. Not `waiting` -> `409 invalid_state_transition`.
- Response (`200 OK`): `ETag: "v<version>"`, body = `WaitlistEntry`.

---

## 4. Outbound Webhook Events & Audit Actions (PII-Free)

- `"appointment.transferred"` (`event_type` & audit action):
  `{ object: "appointment", id, provider_id, previous_provider_id, location_id, previous_location_id, service_id, starts_at, ends_at, resource_ids, previous_resource_ids, status, updated_at }`
- `"waitlist.updated"` (`event_type` & audit action):
  `{ object: "appointment_waitlist_entry", action: "added" | "promoted" | "cancelled", id, location_id, service_id, provider_id, priority, status, promoted_appointment_id, version, updated_at }`
- Strictly zero customer names, emails, phones, notes, or cross-tenant details.

---

## 5. OpenAPI 3.1.0, Session Transport & Staging Proxy Deltas

- **New OpenAPI paths (`+6` -> `181` total paths, `+7` -> `239` total operations)**:
  - `/v1/room_coordination`: `get`
  - `/v1/appointments/{id}/transfer`: `post`
  - `/v1/appointment_waitlist`: `get`, `post`
  - `/v1/appointment_waitlist/{id}`: `get`
  - `/v1/appointment_waitlist/{id}/promote`: `post`
  - `/v1/appointment_waitlist/{id}/cancel`: `post`
- **Session transport (`apps/identity/api/session_transport.py`)**: Register `/v1/room_coordination`, `/v1/appointment_waitlist`, `/v1/appointment_waitlist/` (`/v1/appointments/{id}/transfer` is already covered by `/v1/appointments/`).
- **Staging Nginx (`deploy/staging/nginx.conf`)**: Add `room_coordination|appointment_waitlist` to the `/v1/...` workspace-authenticated regex.
