# Feature Specification: Coordinate Rooms, Transfers and Waitlists (P13.03 & P13 Exit Check)

**Feature Branch**: `057-lead-capture` (shared working tree; do not switch branches)  
**Milestone**: P13.03 — Organization scheduling (+ **P13 Exit Check**)  
**Created**: 2026-12-27  
**Status**: Ready for implementation  
**Dependencies**: P6.02 (`050`), P6.03 (`051`), P7.01 (`052`), P7.02 (`053`), P13.01 (`070`), P13.02 (`071`)

## Overview

Multi-department organizations and collaborating medical/service centers need three final scheduling coordination capabilities to complete Phase 13 ("Organization scheduling"):
1. **Room / Resource Schedule Coordination** across authorized rooms/equipment at a location (optionally incorporating opaque partner busy intervals via an active P13.02 `FreeBusyGrant`),
2. **Atomic Appointment Transfers** moving an existing appointment across providers, locations/departments, times, and rooms without losing the original slot on conflict, and
3. **Operational Appointment Waitlists** queueing waiting customers by priority and atomically promoting them into confirmed appointments (with optional rooms) when slots open—plus the **P13 Exit Check** proving simultaneous requests across organizations without disclosing private booking details.

### What P13.03 Adds Beyond P6.03, P7.01, P7.02, P13.01, and P13.02

- **Already delivered (reused, not duplicated)**:
  - `BookableResource` registry (`P7.01`) and atomic exclusive `AppointmentResource` reservation/rescheduling (`P7.02`).
  - Provider multi-location coordination (`P6.03`), `DepartmentProviderAssignment` (`P13.01`), and bilateral `FreeBusyGrant` + opaque `GET /v1/cross_workspace_free_busy` (`P13.02`).
  - Marketing landing-page waitlist `workspaces.WaitlistEntry` (`P5.04` — completely separate from operational appointment waitlists).
- **Added by P13.03**:
  1. **Coordinated Room Schedule Read (`GET /v1/room_coordination`)**: Returns a bounded 1–7 day room-level occupancy & appointment view for authorized `BookableResource`s at a `location_id` (enforcing `ActorScope`, `appointment_booking` + `resource_management` entitlements, and O(1) SQL queries), with optional partner opaque busy intervals when an active incoming `FreeBusyGrant` (`subject_type: "resource"`) `grant_id` is supplied.
  2. **Atomic Appointment Transfer (`POST /v1/appointments/{id}/transfer`)**: Atomically transfers an active (`requested` or `confirmed`) appointment to a new `(provider_id, location_id, starts_at, resource_ids?)`, enforcing `ActorScope` on **both** source and destination locations, deadlock-free lock ordering across old & new shared providers, self-exclusion on occupancy checks, full rollback on `409 booking_conflict`, and PII-free `appointment.transferred` outbox event + audit entry.
  3. **Operational Appointment Waitlist (`booking.AppointmentWaitlistEntry`)**: Dual-channel `/v1/appointment_waitlist` (`GET`, `POST`), `/v1/appointment_waitlist/{id}` (`GET`), `/v1/appointment_waitlist/{id}/promote` (`POST`, atomic reservation + `waiting -> promoted`), and `/v1/appointment_waitlist/{id}/cancel` (`POST`, `waiting -> cancelled`), with `ActorScope`, `If-Match`, `Idempotency-Key`, and PII-free `waitlist.updated` outbox events + audit entries.
  4. **P13 Exit Check (`apps/booking/tests/test_p13_exit_check.py`)**: Real PostgreSQL `TransactionTestCase` verifying simultaneous cross-organization booking, transfer, waitlist-promotion, and free/busy revocation requests with zero deadlocks, zero double-bookings, and zero private booking disclosure across organizations.

## Privacy Review & Mandatory Invariants

1. **Zero Cross-Organization Disclosure**: Simultaneous booking/transfer/waitlist-promotion conflicts across organizations return the exact generic `409 booking_conflict` RFC 9457 Problem Details payload with zero other-tenant workspace, provider, resource, customer, service, or appointment details.
2. **Opaque Partner Intervals in Room Coordination**: When `grant_id` is supplied to `GET /v1/room_coordination`, partner busy intervals come strictly from an `active`, unexpired incoming resource `FreeBusyGrant` and expose ONLY `{occupied_start, occupied_end, reason: "unavailable"}`.
3. **Dual-Side ActorScope on Transfer**: Branch/department-scoped staff can transfer an appointment ONLY when BOTH the current `appointment.location` AND the destination `location_id` fall inside their `ActorScope`; otherwise uniform `404 not_found`.
4. **PII-Free Events & Audit**: `appointment.transferred` and `waitlist.updated` contain strictly UUIDs, statuses, priorities, and UTC timestamps — zero customer names/emails/phones, provider names, or notes.

## Clarifications (Resolved Autonomously)

1. **Transfer vs Reschedule**: *Decision*: `POST /v1/appointments/{id}/transfer` is a dedicated endpoint for changing `provider_id` and/or `location_id` (alongside `starts_at` and optional `resource_ids`) while keeping the same `service_id` and `customer_id`. Existing `POST /v1/appointments/{id}/reschedule` stays 100% unchanged.
2. **Transfer allowed statuses**: *Decision*: `requested` (unexpired) and `confirmed` appointments can be transferred; `checked_in`, `completed`, `cancelled`, `declined`, `no_show`, and expired `requested` appointments fail with `409 invalid_state_transition`.
3. **Waitlist promotion atomicity**: *Decision*: `POST /v1/appointment_waitlist/{id}/promote` creates a `confirmed` `Appointment` (plus optional `AppointmentResource` links) and transitions the waitlist entry `waiting -> promoted` (recording `promoted_appointment_id`) in ONE `transaction.atomic(durable=True)`. If the chosen slot/provider/resource conflicts (`409 booking_conflict`), the entire transaction rolls back and the waitlist entry remains `waiting`.
4. **RBAC & Credential Scopes**: *Decision*: Reuse `READ_APPOINTMENTS` / `WRITE_APPOINTMENTS` (session) and `appointments:read` / `appointments:write` (Bearer). `GET /v1/room_coordination` requires `appointment_booking` + `resource_management`; `transfer` and `waitlist promote` require `appointment_booking` (plus `resource_management` when `resource_ids` is non-empty).
5. **Audit & Webhook Events**: *Decision*: Add `"appointment.transferred"` and `"waitlist.updated"` (matching `docs/roadmap.md`!) to `ALLOWED_EVENT_TYPES` and `WorkspaceAuditEntry` (`apps/workspaces/migrations/0021_org_coordination_audit.py`).

## User Scenarios & Testing

### User Story 1 — Coordinate Rooms Across Authorized Locations (Priority: P1)

An authorized operator queries `GET /v1/room_coordination` for a location and 1–7 day window to inspect authorized active room/resource bookings in location local time and optional opaque partner busy intervals (when a valid active incoming resource `FreeBusyGrant` `grant_id` is passed). Requests exceeding 100 rooms, 1,000 local appointments, or 1,000 coalesced partner intervals fail with a validation error and return no partial schedule; the operator narrows the query.

**Independent Test**: Create Location 1 with `Exam Room A` and `Exam Room B`, create appointments on `Exam Room A`, query `GET /v1/room_coordination?location_id=...&start_date=...&end_date=...` and verify O(1) SQL queries, local timestamps, `ActorScope` isolation (`404` out-of-scope), and optional active resource `grant_id` returning strictly 3-key opaque busy intervals.

---

### User Story 2 — Atomically Transfer Appointments Across Providers, Departments & Rooms (Priority: P1)

An operator transfers a confirmed appointment from Dr. Salma (Cardiology / Room A) to Dr. Omar (Internal Medicine / Room B) at a new time. If Dr. Omar or Room B is already occupied (including by a cross-organization shared-provider booking), the transfer fails with `409 booking_conflict` and preserves the original appointment untouched.

**Independent Test**: Transfer a confirmed appointment across two locations/providers/rooms with `Idempotency-Key`; verify replay returns `200` + `Idempotent-Replayed: true`, verify `appointment.transferred` outbox event + audit entry are PII-free, verify conflict rollback preserves original `(provider, location, starts_at, resources)`, and verify scoped staff receives `404` when either source or destination location is out of scope.

---

### User Story 3 — Manage Operational Appointment Waitlists and Atomic Promotion (Priority: P1)

Operators add waiting customers to `AppointmentWaitlistEntry` (`normal` or `urgent` priority), filter the waitlist within their `ActorScope`, promote a waiting customer atomically into a confirmed appointment (with optional room) when a slot opens, or cancel a waitlist entry with `If-Match`.

**Independent Test**: Add customer to waitlist (`201`, `status: "waiting"`), attempt to promote into an occupied slot (`409 booking_conflict`, customer stays `waiting` with zero partial appointment), cancel conflicting booking, promote again (`200`, `status: "promoted"`, `promoted_appointment_id` set, `appointment.created` + `waitlist.updated` emitted atomically), and test `cancel` (`waiting -> cancelled`).

---

### User Story 4 — P13 Exit Check: Simultaneous Cross-Organization Requests Without Private Disclosure (Priority: P1)

Real PostgreSQL `TransactionTestCase` (`apps/booking/tests/test_p13_exit_check.py`) proves simultaneous booking, transfer, waitlist-promotion, and free/busy sharing/revocation across two organizations with zero deadlocks, zero double-bookings, and zero private booking details disclosed.

---

### User Story 5 — Bilingual AR/EN RTL/LTR Room Coordination, Transfer & Waitlist UI (Priority: P2)

Operators use `WorkspaceOrgCoordination.tsx` (mounted in `WorkspacePage.tsx`) to view room coordination schedules, transfer appointments, and manage/promote/cancel waitlists in English (LTR) and Arabic (RTL) on desktop and 320px mobile.

## Functional Requirements

- **FR-001 (Waitlist Persistence)**: Add `AppointmentWaitlistEntry` to `apps/booking/models.py` (`apps/booking/migrations/0014_appointment_waitlist.py`) with strict-DDD UUID links (`customer_id`, `service_id`, `location_id`, nullable `provider_id`, `branch_id`, `department_id`, `promoted_appointment_id`), check constraints (`status in waiting/promoted/cancelled/expired`, `priority in normal/urgent`, `preferred_end > preferred_start`, `version >= 1`, `updated_at >= created_at`), and cursor/filter indexes.
- **FR-002 (Pure Domain Logic)**: Add `apps/booking/domain/org_coordination.py` (stdlib-only) with `validate_transfer_body`, `validate_waitlist_create`, `validate_waitlist_promote`, `can_transfer_status`, `can_promote_waitlist`, `can_cancel_waitlist`.
- **FR-003 (Audit & Webhook Registry)**: Add `APPOINTMENT_TRANSFERRED = "appointment.transferred"` and `WAITLIST_UPDATED = "waitlist.updated"` to `apps/workspaces/domain/audit.py`, `apps/workspaces/models.py`, `apps/workspaces/migrations/0021_org_coordination_audit.py`, `apps/workspaces/application/audit.py:record_org_coordination_audit`, and `apps/integrations/domain/webhooks.py:ALLOWED_EVENT_TYPES`.
- **FR-004 (Application Services & Deadlock-Free Lock Order)**:
  - `RoomCoordinationService` (`apps/booking/application/room_coordination.py`): bounded 1–7 day room coordination read with `ActorScope`, O(1) SQL queries, and optional active incoming resource `FreeBusyGrant` opaque busy intervals.
  - `TransferService` (`apps/booking/application/transfers.py`): atomic appointment transfer locking `Workspace -> Membership -> IdempotencyRecord -> Appointment -> SharedProvider(sorted distinct account_ids)`, enforcing `ActorScope` on both source & destination locations, self-excluding `appointment.pk`, syncing `AppointmentResource` links, emitting PII-free `appointment.transferred` + audit.
  - `WaitlistService` (`apps/booking/application/waitlist.py`): `list_entries`, `get_entry`, `create_entry`, `promote_entry` (atomic confirmed reservation + `waiting -> promoted`), `cancel_entry` (`waiting -> cancelled`), enforcing `ActorScope`, `If-Match`, `Idempotency-Key`, and PII-free `waitlist.updated` + audit.
- **FR-005 (HTTP Views, Transport, Staging Proxy & OpenAPI 3.1.0)**:
  - Endpoints (`+6` paths -> `181` total paths, `+7` ops -> `239` total ops):
    - `GET /v1/room_coordination`
    - `POST /v1/appointments/{id}/transfer`
    - `GET/POST /v1/appointment_waitlist`
    - `GET /v1/appointment_waitlist/{id}`
    - `POST /v1/appointment_waitlist/{id}/promote`
    - `POST /v1/appointment_waitlist/{id}/cancel`
  - Register in `apps/booking/api/urls.py`, `apps/identity/api/session_transport.py`, `deploy/staging/nginx.conf`, `modora/api/openapi.py`, `tests/test_openapi_contract.py`, `tests/test_staging_contract.py`.
- **FR-006 (P13 Exit Check & Verification)**: Implement `apps/booking/tests/test_org_coordination_policy.py`, `apps/booking/tests/test_rooms_transfers_waitlists.py`, and `apps/booking/tests/test_p13_exit_check.py`.
- **FR-007 (Bilingual UI & Playwright E2E)**: Create `frontend/src/workspaces/orgCoordinationApi.ts`, `frontend/src/workspaces/WorkspaceOrgCoordination.tsx`, mount in `WorkspacePage.tsx`, add EN/AR messages in `frontend/src/i18n/messages.ts`, and add `frontend/tests/workspace-org-coordination.spec.ts`.

## Success Criteria

- **SC-001**: Room coordination, atomic appointment transfer, and waitlist add/list/promote/cancel work via Session and Bearer API with strict `ActorScope`, `If-Match`, `Idempotency-Key`, O(1) queries, and PII-free outbox/audit.
- **SC-002 (P13 Exit Check)**: Simultaneous cross-organization booking, transfer, waitlist-promotion, and free/busy revocation requests serialize cleanly on real PostgreSQL with zero deadlocks, zero double-bookings, and zero private booking disclosure.
- **SC-003**: All quality gates pass (`makemigrations --check`, `ruff`, `gitleaks`, OpenAPI `181` paths / `239` ops, staging contract, PostgreSQL+Redis tests, frontend format/lint/typecheck/build + Playwright E2E in EN LTR & AR RTL 320px).
