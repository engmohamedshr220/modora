# Implementation Plan: Coordinate Rooms, Transfers and Waitlists (P13.03 & P13 Exit Check)

**Branch**: `057-lead-capture` (shared working tree)  
**Milestone**: P13.03 (+ **P13 Exit Check**)  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md) · **Contract**: [contracts/rooms-transfers-waitlists.md](contracts/rooms-transfers-waitlists.md) · **Tasks**: [tasks.md](tasks.md)

## Technical Context & DDD Guardrails

Room coordination returns no partial results. It reads at most 101 scoped resources,
1,001 matching appointments, and streams partner occupancy into at most 1,001
coalesced intervals to detect overflow. An
overflow returns `400 validation_error`; the operator narrows the date range or
selects a resource. This bounds memory and response size without silently concealing
occupancy. The resource cap applies after `ActorScope` filtering.

- `apps/booking/domain/org_coordination.py`: pure Python stdlib-only (zero Django/ORM/DRF imports).
- `apps/booking/application/{room_coordination,transfers,waitlist}.py`: NEVER import `apps.catalog.models`, `apps.customers.models`, or `apps.workspaces.models`. Use application-layer selectors only:
  - `apps/catalog/application/resources.py`: `list_active_resources_for_location`, `get_active_resources_for_booking`
  - `apps/catalog/application/locations.py`: `get_active_location_info`
  - `apps/catalog/application/services.py`: `active_service_exists`
  - `apps/catalog/application/providers.py`: `provider_status_in_workspace`, `shared_provider_context`
  - `apps/catalog/application/appointment_offerings.py`: `get_appointment_offering`, `is_active_appointment_service`
  - `apps/customers/application/capacity_customers.py`: `get_active_capacity_customer`
  - `apps/workspaces/application/audit.py`: `record_org_coordination_audit`
- `apps/booking/api/org_coordination_views.py`: thin HTTP translation only; NEVER imports `domain/` or ORM `models` directly.
- Deadlock-free lock ordering:
  - Transfer: `Workspace -> Membership -> IdempotencyRecord -> Appointment(select_for_update) -> SharedProvider(sorted distinct linked_account_ids)`.
  - Waitlist Promote: `Workspace -> Membership -> IdempotencyRecord -> AppointmentWaitlistEntry(select_for_update) -> SharedProvider(linked_account_id)`.
- Privacy: generic `409 booking_conflict` across organizations; strictly 3-key opaque partner intervals in `GET /v1/room_coordination`; PII-free `appointment.transferred` & `waitlist.updated` outbox/audit.

---

## Backend Layered Design (`apps/`, `modora/`, `deploy/`, `tests/`)

### 1. Audit & Webhook Registry
- `apps/workspaces/domain/audit.py`: add `APPOINTMENT_TRANSFERRED = "appointment.transferred"`, `WAITLIST_UPDATED = "waitlist.updated"`, `ORG_COORDINATION_AUDIT_ACTIONS`.
- `apps/workspaces/models.py` + `apps/workspaces/migrations/0021_org_coordination_audit.py` (depends on `0020_free_busy_grant_audit`).
- `apps/workspaces/application/audit.py`: add `record_org_coordination_audit(...)` with PII-key rejection (`name`, `display_name`, `description`, `email`, `phone`, `token`, `notes`, `customer_name`).
- `apps/integrations/domain/webhooks.py`: add `"appointment.transferred"`, `"waitlist.updated"` to `ALLOWED_EVENT_TYPES`.

### 2. Catalog Read-Only Selectors
- `apps/catalog/application/resources.py`: add `list_active_resources_for_location(workspace_id, location_id, *, resource_id=None) -> list[BookableResourceInfo]`.
- `apps/catalog/application/locations.py`: add `LocationBookingInfo` dataclass + `get_active_location_info(workspace_id, location_id) -> LocationBookingInfo | None`.
- `apps/catalog/application/services.py`: add `active_service_exists(workspace_id, service_id) -> bool`.

### 3. Booking Domain, Persistence, Application & API
- `apps/booking/domain/org_coordination.py` *(new, stdlib-only)*:
  - `validate_transfer_body(data)`, `validate_waitlist_create(data)`, `validate_waitlist_promote(data)`
  - `can_transfer_status(status, approval_expires_at, now)`, `can_promote_waitlist(status)`, `can_cancel_waitlist(status)`
- `apps/booking/models.py` + `apps/booking/migrations/0014_appointment_waitlist.py` (depends on `0013_free_busy_grant`): `AppointmentWaitlistEntry`.
- `apps/booking/application/room_coordination.py` *(new)*: `RoomCoordinationService.read(...)` (O(1) SQL queries, `ActorScope`, optional active incoming resource `FreeBusyGrant`).
- `apps/booking/application/transfers.py` *(new)*: `TransferService.transfer(...)` (atomic cross-provider/location/room transfer with dual-side `ActorScope`, sorted shared-provider locks, self-exclusion, rollback on conflict, PII-free `appointment.transferred` outbox + audit).
- `apps/booking/application/waitlist.py` *(new)*: `WaitlistService` (`list_entries`, `get_entry`, `create_entry`, `promote_entry`, `cancel_entry`) with `SignedCursorCodec("booking.appointment_waitlist.cursor")`, `ActorScope`, `If-Match`, `Idempotency-Key`, atomic promote -> confirmed `Appointment`, PII-free `waitlist.updated` outbox + audit.
- `apps/booking/bootstrap.py`: wire `room_coordination_service()`, `transfer_service()`, `waitlist_service()`.
- `apps/booking/api/org_coordination_views.py` *(new)* + `apps/booking/api/urls.py`: wire all 6 new paths.
- `apps/identity/api/session_transport.py`, `deploy/staging/nginx.conf`, `modora/api/openapi.py` (`181` paths / `239` ops), `tests/test_openapi_contract.py`, `tests/test_staging_contract.py`.

---

## Frontend Layered Design (`frontend/src/`, `frontend/tests/`)

- `frontend/src/workspaces/orgCoordinationApi.ts` *(new)*: typed API client for `getRoomCoordination`, `transferAppointment`, `listWaitlistEntries`, `createWaitlistEntry`, `promoteWaitlistEntry`, `cancelWaitlistEntry`.
- `frontend/src/i18n/messages.ts`: EN/AR `orgCoordinationMessages` for Room Coordination, Appointment Transfer, and Appointment Waitlist (incl. `"Urgent"` / `"عاجل"`, `"Normal"` / `"عادي"`, `"Waiting"` / `"قيد الانتظار"`, `"Promoted"` / `"تمت الترقية"`, `"Cancelled"` / `"ملغى"`, Promote/Cancel dialogs, conflict/stale notices).
- `frontend/src/workspaces/WorkspaceOrgCoordination.tsx` *(new)* + mount in `frontend/src/workspaces/WorkspacePage.tsx` (for both owners and active staff, defensive loading so existing specs remain unaffected).
- `frontend/tests/workspace-org-coordination.spec.ts` *(new)*: Playwright E2E covering EN (LTR desktop) and AR (RTL 320px + 1280px) for room coordination (with opaque partner intervals), appointment transfer (with `409` conflict recovery), and waitlist add/promote/cancel (`If-Match` + `<dialog>`).

---

## Disjoint File Ownership Map (Zero Overlap)

### Backend Lane (`backend-impl`)
- `apps/workspaces/{domain/audit.py,models.py,migrations/0021_org_coordination_audit.py,application/audit.py}`
- `apps/integrations/domain/webhooks.py`
- `apps/catalog/application/{resources.py,locations.py,services.py}`
- `apps/booking/{domain/org_coordination.py,models.py,migrations/0014_appointment_waitlist.py,application/{room_coordination.py,transfers.py,waitlist.py},bootstrap.py,api/{org_coordination_views.py,urls.py},tests/{test_org_coordination_policy.py,test_rooms_transfers_waitlists.py,test_p13_exit_check.py}}`
- `apps/identity/api/session_transport.py`
- `deploy/staging/nginx.conf`
- `modora/api/openapi.py`
- `tests/{test_openapi_contract.py,test_staging_contract.py}`

### Frontend Lane (`frontend-impl`)
- `frontend/src/workspaces/{orgCoordinationApi.ts,WorkspaceOrgCoordination.tsx,WorkspacePage.tsx}`
- `frontend/src/i18n/messages.ts`
- `frontend/tests/workspace-org-coordination.spec.ts`
