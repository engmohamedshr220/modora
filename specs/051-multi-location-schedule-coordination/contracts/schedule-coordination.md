# HTTP & Event Contracts: Coordinate Schedules Across Authorized Locations (P6.03)

**Feature**: `051-multi-location-schedule-coordination`  
**OpenAPI Version**: `3.1.0`  
**OpenAPI Delta**: `+1` path (`89 -> 90`), `+1` operation (`118 -> 119`)

All responses include `Modora-Request-Id` and `Cache-Control: no-store`. All errors use RFC 9457 `application/problem+json` with bilingual `title`/`detail` per `Accept-Language` (`en`, `ar`).

---

## 1. Endpoint: `GET /v1/schedule_coordination` (`getScheduleCoordination`)

### Channels & Authorization
- **Dashboard (Session)**: `Modora-Workspace: <workspace_id>` + verified `PlatformSession` cookie + `appointments:read` (`owner`, `receptionist`, `provider`) + `appointment_booking` module entitlement (`403 entitlement_required` if disabled).
- **External Client (Bearer)**: `Authorization: Bearer <secret>` with scope `appointments:read` + `appointment_booking` module entitlement. Rejects session cookie or `Modora-Workspace` header (`403 permission_denied`).
- **Scope Enforcement**: Resolves `ActorScope` via `BookingAuthority.authorize_scoped`.
  - Unknown or cross-tenant `provider_id` -> `404 not_found`.
  - Scoped staff member (`branch_id` / `department_id`) when `provider_id` has zero active assignments inside the caller's authorized scope -> `404 not_found`.
  - Optional `location_id` outside caller's scope or not actively assigned to `provider_id` -> `404 not_found`.

### Query Parameters (Strict Allow-List)
| Parameter | Type | Required | Validation |
| --- | --- | --- | --- |
| `provider_id` | UUID string | Yes | Canonical lowercase UUID |
| `start_date` | ISO date (`YYYY-MM-DD`) | Yes | Valid calendar date (years 0002–9998) |
| `end_date` | ISO date (`YYYY-MM-DD`) | Yes | Valid calendar date, `start_date <= end_date`, `(end_date - start_date).days <= 6` (max 7 inclusive days) |
| `location_id` | UUID string | No | Canonical lowercase UUID restricting output to one authorized location |

- Rejects duplicate query params, unknown query params, or non-empty GET request body with `400 validation_error`.

### Success Response (`200 OK`)
Headers: `Modora-Request-Id`, `Cache-Control: no-store`, `Vary: Cookie, Accept-Language, Authorization, Modora-Workspace`.

```json
{
  "provider_id": "2f1c0000-0000-4000-8000-000000000010",
  "provider_display_name": {
    "en": "Dr. Ahmed",
    "ar": "د. أحمد"
  },
  "start_date": "2027-01-12",
  "end_date": "2027-01-14",
  "locations": [
    {
      "location_id": "11110000-0000-4000-8000-000000000001",
      "location_name": {
        "en": "Cairo Clinic",
        "ar": "عيادة القاهرة"
      },
      "branch_id": "aaaa0000-0000-4000-8000-000000000001",
      "department_id": null,
      "time_zone": "Africa/Cairo",
      "days": [
        {
          "local_date": "2027-01-12",
          "effective_hours": [
            {"start": "09:00", "end": "17:00"}
          ],
          "has_conflict": true
        }
      ],
      "appointments": [
        {
          "id": "99990000-0000-4000-8000-000000000001",
          "service_id": "55550000-0000-4000-8000-000000000001",
          "status": "confirmed",
          "starts_at": "2027-01-12T08:00:00Z",
          "ends_at": "2027-01-12T08:30:00Z",
          "occupied_start": "2027-01-12T08:00:00Z",
          "occupied_end": "2027-01-12T08:30:00Z",
          "local_starts_at": "2027-01-12T10:00:00+02:00",
          "local_ends_at": "2027-01-12T10:30:00+02:00"
        }
      ]
    }
  ],
  "opaque_busy_intervals": [
    {
      "occupied_start": "2027-01-12T10:00:00Z",
      "occupied_end": "2027-01-12T10:45:00Z",
      "reason": "unavailable"
    }
  ]
}
```

### Privacy & Opaque Busy Block Rules
- `opaque_busy_intervals` contains ONLY merged, sorted half-open intervals `[occupied_start, occupied_end)` from commitments NOT already present in `locations[*].appointments` (i.e., unauthorized locations inside the same workspace OR linked provider commitments in other workspaces).
- Every item has **strictly** three keys: `occupied_start` (RFC 3339 UTC), `occupied_end` (RFC 3339 UTC), and `reason: "unavailable"`.
- **Forbidden fields** (must NEVER appear anywhere in `opaque_busy_intervals` or error responses): `workspace_id`, `location_id`, `location_name`, `branch_id`, `department_id`, `provider_id`, `appointment_id`, `service_id`, `customer_id`, `status`, or any string distinguishing "same workspace other branch" from "another workspace".
- `days[*].has_conflict`: `true` iff any effective working-hour window on that local date (converted to UTC in the location's IANA time zone) overlaps either:
  1. Any interval in `opaque_busy_intervals`, OR
  2. Any appointment belonging to a *different* authorized location in `locations`.

### Error Responses
- `400 validation_error`: invalid/missing `provider_id`, `start_date`, `end_date`, `location_id`, date range > 7 days or inverted, unknown/duplicate query params, non-empty GET body.
- `401 authentication_required`: missing/expired/revoked session or invalid Bearer credential.
- `403 permission_denied`: missing `appointments:read` scope or forbidden transport/header combination.
- `403 entitlement_required`: workspace lacks active `appointment_booking` entitlement.
- `404 not_found`: unknown/cross-tenant workspace/provider, out-of-scope `location_id`, or scoped member with zero authorized locations for the provider.
- `405 method_not_allowed`: non-GET method (`Allow: GET`).
- `429 rate_limited`: Redis rate limit exceeded (`Retry-After` header).
- `500 internal_error` / `503 service_unavailable`.

---

## 2. Shared-Provider Conflict Contract on Existing Booking Endpoints

Applies unchanged to:
- `GET /v1/appointment_availability` & `GET /v1/public/profiles/{slug}/appointment_availability` (omits slots overlapping any shared-provider active occupancy across workspaces)
- `POST /v1/appointments` & `POST /v1/public/profiles/{slug}/appointments`
- `POST /v1/appointments/{id}/reschedule` & `POST /v1/public/profiles/{slug}/appointments/{id}/reschedule`

When a reservation or reschedule conflicts with another workspace's active appointment for the same shared provider:
- HTTP Status: `409 Conflict`
- Content-Type: `application/problem+json`
- Body `code`: `"booking_conflict"`
- Body `detail`: Identical generic bilingual string (`"This appointment time is no longer available."` / `"هذا الوقت لم يعد متاحًا لحجز الموعد."`) with zero cross-tenant identifiers or metadata.
- Outbound Events & Notifications: **None** (transaction rolls back cleanly).

---

## 3. Session Transport & Staging Nginx

- **`apps/identity/api/session_transport.py`**: Add `"/v1/schedule_coordination"` to `is_catalog_path`.
- **`deploy/staging/nginx.conf`**: Add `schedule_coordination` to the private `/v1/...` regex location block behind `auth_basic "Modora staging";` with full proxy header sanitization (`Authorization ""`, `X-Forwarded-* ""`, `X-Modora-Source $remote_addr`).
