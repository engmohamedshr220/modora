# Feature Specification: Reserve Rooms, Courts or Equipment with Required Providers (P7.02)

**Feature Branch**: `feat/exclusive-resources`  
**Milestone**: P7.02 — Exclusive resources (includes **P7 Exit Check**)  
**Created**: 2026-12-26  
**Status**: Ready for implementation  
**Dependencies**: P7.01 (`052-bookable-resources`), P4.04–P4.13 (Availability, Atomic Reservation, Rescheduling, Cancellation, Calendar, Notifications), P6.02 (`ActorScope`), P6.03 (Shared-provider concurrency locking)

## Overview

Many Modora businesses must reserve one or more exclusive physical assets together with a required provider at a location: a sports venue booking `Pitch 1` + `Match Kit A` with a coach or referee, a coworking space booking `Meeting Room A` + `Projector 1` with a host, a medical center booking `Exam Room 1` + `Ultrasound Unit 1` with a doctor, a car workshop booking `Service Bay 2` with a technician, or a salon booking `Chair 3` with a stylist.

Building directly on the P7.01 `BookableResource` registry, this feature integrates exclusive multi-resource occupancy and conflict prevention into Modora's appointment availability, atomic reservation, rescheduling, cancellation, listing, and calendar workflows. Every reservation checks half-open `[start, end)` intervals (including service buffers) across BOTH the required provider (including P6.03 cross-tenant shared providers) AND every requested exclusive resource. **If any single requested resource or provider conflicts, is inactive/archived, out of scope, or invalid, the entire reservation or reschedule rolls back atomically with zero partial writes, zero outbox events, and zero notifications.**

This milestone completes **Phase 7 — Exclusive resources** and delivers the **P7 Exit Check**: *"A conflicting resource prevents the entire reservation. Verify a venue workflow."*

## User Scenarios & Testing

### User Story 1 — Query Availability & Atomically Reserve Exclusive Resources with a Required Provider (Priority: P1)

An authorized operator (dashboard session) or external integration (Bearer credential with `appointments:read`/`appointments:write`) queries available slots for a `(service_id, provider_id, location_id)` offering constrained by one or more active exclusive resources (`resource_ids`), and atomically reserves a slot locking both the required provider and all requested resources together.

**Why this priority**: Atomic multi-asset reservation and resource-aware availability are the core capabilities of P7.02 and the P7 Exit Check.

**Independent Test**: In a sports venue workspace (`appointment_booking` + `resource_management` enabled) with `Cairo Sports Club`, `1-Hour Match` (60m + 15m after-buffer), `Coach Kareem`, `Referee Tarek`, `Pitch 1`, `Pitch 2`, and `Match Kit A`: query availability for `(Coach Kareem, Pitch 1, Match Kit A)`, reserve `18:00–19:00` (`201`), verify `GET /v1/appointment_availability` for `(Referee Tarek, Pitch 1)` and `(Referee Tarek, Pitch 2, Match Kit A)` both exclude `18:00–19:00` and the `19:00–19:15` buffer window, attempt to reserve `18:00–19:00` with `Referee Tarek` + `[Pitch 2, Match Kit A]` (`409 booking_conflict` with zero partial rows/events/notifications — leaving `Referee Tarek` and `Pitch 2` free), then reserve `18:00–19:00` with `Referee Tarek` + `[Pitch 2]` (`201`).

**Acceptance Scenarios**:

1. **Given** an authorized workspace with both `appointment_booking` and `resource_management` enabled, an active offering `(service, provider, location)`, and active resources `R1`, `R2` at that same location, **When** a caller queries `GET /v1/appointment_availability?...&resource_ids=<R1>,<R2>`, **Then** returned slots exclude every interval overlapping either the provider's occupied intervals OR any active/pending-within-deadline appointment occupying `R1` or `R2` (including service buffers), and the response includes canonical sorted `resource_ids`.
2. **Given** an available slot for `(provider, R1, R2)`, **When** a caller submits `POST /v1/appointments` with `resource_ids: [R1, R2]` and an `Idempotency-Key`, **Then** the appointment and all `AppointmentResource` links commit atomically in one transaction, returning `201`, `ETag: "v1"`, `resource_ids`, and emitting one `appointment.created` event (containing `resource_ids`, zero PII) and one confirmation notification.
3. **Given** `R2` is already occupied during `[18:00, 19:15)` by another appointment while `Provider B` and `R1` are completely free, **When** a caller submits `POST /v1/appointments` for `(Provider B, [R1, R2])` at `18:00`, **Then** the entire request fails with `409 booking_conflict`, leaving zero `Appointment` rows, zero `AppointmentResource` rows (not even for free `R1`), zero outbox events, and zero notifications.
4. **Given** a caller requests a `resource_id` that is `inactive`, `archived`, belongs to a different location in the same workspace, belongs to another workspace, or does not exist, **When** they query availability or attempt reservation, **Then** the request fails uniformly with `404 not_found` without leaking existence across workspaces, locations, or scopes, and records zero partial state or events.
5. **Given** a workspace has `appointment_booking` enabled but `resource_management` disabled, **When** a caller submits `resource_ids: [R1]` on availability, reservation, or reschedule (or `resource_id` filter on list/calendar), **Then** the backend returns `403 entitlement_required` (strictly after actor/RBAC checks); omitting `resource_ids` (or passing `[]`) continues working with `appointment_booking` alone for 100% P4–P6 backward compatibility.

---

### User Story 2 — Concurrent Multi-Asset Conflict Prevention & Venue P7 Exit Check (Priority: P1)

When concurrent requests race on PostgreSQL for the same exclusive resource—even across two different free providers, overlapping resource subsets, or against a concurrent resource deactivation/archival—deterministic serialization guarantees at most one winner and zero double-booked resources, partial writes, or leaked events.

**Why this priority**: Exclusive resource conflict safety under real PostgreSQL contention is the exact release gate for Phase 7.

**Independent Test**: Run `apps/booking/tests/test_p7_exit_check.py` on real PostgreSQL `TransactionTestCase`:
1. Race two concurrent reservations at the same time slot for DIFFERENT free providers (`Coach Kareem` vs `Referee Tarek`) sharing `Pitch 1` (and separately sharing `[Pitch 1, Match Kit A]` vs `[Pitch 2, Match Kit A]`): assert exactly one `201` and one `409 booking_conflict`, one `Appointment`, exact `AppointmentResource` count, one `appointment.created` event, and one notification.
2. Race `POST /v1/appointments` requesting `Pitch 1` against `POST /v1/resources/{pitch1}/deactivate`: assert clean serialization with zero active appointment linked to a deactivated resource after deactivation won.
3. Verify the full Venue workflow end-to-end across dashboard session and external Bearer API (register venue resources -> check availability -> book court + equipment -> conflicting resource prevents entire reservation -> reschedule safely -> cancel releases court -> rebook court -> verify signed PII-free webhook events).

**Acceptance Scenarios**:

1. **Given** two concurrent `POST /v1/appointments` requests on real PostgreSQL targeting different free providers (`P1` and `P2`) and overlapping resource `R1` at the same `[start, end)` slot with distinct idempotency keys, **When** both execute simultaneously, **Then** exactly one succeeds (`201`) and one fails (`409 booking_conflict`) with zero partial `AppointmentResource` links, zero duplicate events, and zero duplicate notifications.
2. **Given** a concurrent race between an owner deactivating/archiving resource `R1` and a reservation requesting `R1`, **When** both execute simultaneously, **Then** deterministic workspace locking serializes them cleanly with zero split-brain writes.
3. **Given** a concurrent race between revoking an external `appointments:write` API credential and a Bearer resource-backed reservation, **When** both execute simultaneously, **Then** lock-time credential verification denies the reservation cleanly if revocation commits first.

---

### User Story 3 — Atomic Rescheduling, One-Time Cancellation Release & Scoped Calendar/Detail Views (Priority: P1)

Operators and API clients can inspect attached `resource_ids` on appointment detail, list, and calendar views (with O(1) query count and zero N+1), filter appointments/calendar by `resource_id`, atomically reschedule resource-backed appointments without losing the original slot or resources on conflict, and cancel appointments to release all attached resources immediately and once.

**Why this priority**: A reservation lifecycle is incomplete if rescheduling drops or ignores resource conflicts, or if cancelling fails to release rooms/courts for other bookings.

**Independent Test**: Reserve `Pitch 1` + `Match Kit A` at `18:00–19:00`; verify `GET /v1/appointments/{id}`, `GET /v1/appointments?resource_id=<pitch1>`, and `GET /v1/appointment_calendar?resource_id=<pitch1>` all return `resource_ids` (and calendar returns batched `resources[]` labels in O(1) queries); reschedule to `18:30–19:30` (self-excluding own occupancy -> `200`); attempt reschedule to `20:00–21:00` where `Pitch 1` is occupied by another booking -> `409 booking_conflict` preserving `18:30–19:30` and `[Pitch 1, Match Kit A]`; optionally swap to `[Pitch 2]` at `20:00–21:00` -> `200`; cancel the booking -> verify `Pitch 2` is immediately available again at `20:00–21:00`.

**Acceptance Scenarios**:

1. **Given** an appointment reserved with `[R1, R2]` at `18:00–19:00`, **When** an authorized actor reschedules it to `18:30–19:30` omitting `resource_ids`, **Then** conflict checking excludes the appointment's own occupancy on both provider and `[R1, R2]`, preserves `[R1, R2]`, advances `version`, and emits `appointment.rescheduled` with `resource_ids` and `previous_resource_ids`.
2. **Given** an appointment reserved with `[R1]` at `18:00–19:00`, **When** an actor attempts to reschedule it to a slot where `R1` conflicts with another booking (or after `R1` was deactivated/archived), **Then** the request fails with `409 booking_conflict`, keeping the original `[18:00, 19:00)` slot and `[R1]` completely unchanged and emitting zero events or notifications.
3. **Given** an actor reschedules a private appointment with an explicit new `resource_ids` list (e.g., swapping `[Pitch 1]` to `[Pitch 2]`), **When** the target slot and `[Pitch 2]` are available and active/in-scope, **Then** both the slot and `AppointmentResource` links update atomically; if `[Pitch 2]` conflicts, the entire reschedule rolls back keeping both the original slot and `[Pitch 1]`.
4. **Given** an appointment reserved with `[R1, R2]` is cancelled (`POST /v1/appointments/{id}/cancel`), declined, or its `requested` approval deadline expires, **When** availability or a new reservation for `R1` or `R2` is checked immediately afterward, **Then** the interval is released automatically and another provider can reserve `R1` and `R2`.
5. **Given** a branch- or department-scoped `receptionist` or `provider` (`ActorScope`), **When** they query availability or attempt to reserve/reschedule using a resource outside their authorized `(branch_id, department_id)`, **Then** the request fails uniformly with `404 not_found`; listing/calendar queries remain restricted by `ActorScope` and execute in constant O(1) queries regardless of page size (no N+1).

---

### User Story 4 — Bilingual AR/EN RTL/LTR Venue Booking, Conflict Recovery & Calendar UI (Priority: P2)

Operators using the dashboard in English (LTR) or Arabic (RTL, desktop and 320px mobile) can optionally select active exclusive resources at the offering's location while checking availability and recording an appointment, receive clear localized conflict guidance when a chosen resource is taken without creating a partial booking, see reserved resource badges in the calendar and filter the calendar by resource, and preserve resource awareness while rescheduling.

**Why this priority**: Completes the end-to-end venue workflow in both UI and API channels across Arabic and English.

**Independent Test**: Run Playwright E2E (`frontend/tests/workspace-resource-reservations.spec.ts`) in EN (LTR desktop) and AR (RTL 320px mobile + desktop): select venue offering + `Pitch 1` & `Match Kit A`, check availability with `resource_ids`, record booking, see resource badges in calendar and filter by `Pitch 1`, trigger a `409 booking_conflict` on a competing resource booking and verify conflict recovery banner + clean retry on `Pitch 2`, and verify reschedule queries availability with the appointment's `resource_ids`.

**Acceptance Scenarios**:

1. **Given** an operator selects an appointment offering at a location that has active bookable resources (and `resource_management` is enabled), **When** the availability panel loads, **Then** an optional bilingual resource multi-select checklist appears for that location, and checking/unchecking resources passes `resource_ids` to `/v1/appointment_availability` and `/v1/appointments`.
2. **Given** an operator's workspace does NOT have `resource_management` enabled (or has no active resources at the selected location), **When** they use the availability and booking panels, **Then** the optional resource selector stays hidden with zero errors and existing appointment booking works identically.
3. **Given** a selected resource conflicts on submission (`409 booking_conflict`), **When** the booking form handles the response, **Then** the UI displays a clear localized conflict notice (explaining the time or selected resource is unavailable) and lets the operator refresh availability or switch resources cleanly.
4. **Given** the appointment calendar loads appointments with attached resources, **When** entries render in English (LTR) or Arabic (RTL, 320px mobile with zero horizontal overflow), **Then** each entry shows localized resource badges (name + code), the calendar offers an optional resource filter, and clicking Reschedule checks availability preserving the appointment's `resource_ids`.

---

### Edge Cases

- **Duplicate or excessive `resource_ids`**: Passing duplicate UUIDs (e.g. `[R1, R1]`) or more than `10` resource IDs (`MAX_APPOINTMENT_RESOURCES = 10`) on availability, create, or reschedule fails with `400 validation_error` (`resource_ids`).
- **Overlapping multi-asset intervals**: Provider occupied `[10:00, 10:30)` and Resource occupied `[10:15, 11:00)` (or two resources with nested/overlapping intervals) coalesce cleanly into disjoint sorted intervals `[10:00, 11:00)` before filtering candidate slots.
- **Buffer enforcement on resources**: If Service A (60m + 15m after-buffer) books `Pitch 1` for `[18:00, 19:00)` (occupied `[18:00, 19:15)`), Service B (no buffer) trying to book `Pitch 1` at `19:00` conflicts (`19:00 < 19:15`); booking at `19:15` succeeds (half-open `[start, end)` boundary!).
- **Resource deactivated/archived AFTER booking**: Existing confirmed appointments keep their historical `AppointmentResource` links so detail/calendar/cancel/complete/check-in/no-show still work; attempting to reschedule that appointment while keeping the inactive/archived resource fails with `409 booking_conflict` (preserving original slot) unless the operator swaps to active resources or clears `resource_ids`.
- **Expired `requested` appointment**: Once `approval_expires_at <= now`, a pending appointment no longer consumes EITHER provider OR resource availability.
- **Public reschedule/cancel of a resource-bound appointment**: If an appointment has attached resources and is rescheduled or cancelled via public endpoints, `_apply_reschedule` checks its attached resources and `_apply_cancel` releases them automatically without exposing internal resource IDs in unauthenticated public payloads.
- **Cross-location resource rejection**: Passing a valid active resource from Location B while booking an offering at Location A in the same workspace fails with `404 not_found` (`BookingNotFound`).
- **Idempotency fingerprint includes canonical `resource_ids`**: Retrying `POST /v1/appointments` (or `reschedule`) with the same `Idempotency-Key` and identical sorted `resource_ids` replays the original response (`Idempotent-Replayed: true`); reusing the same key with different `resource_ids` returns `409 idempotency_key_reused`.

## Functional Requirements

- **FR-001 (`AppointmentResource` Persistence & Strict DDD Boundary)**: Add `AppointmentResource` (`id`, `workspace` FK `PROTECT`, `appointment` FK `PROTECT` `related_name="resource_links"`, `resource_id` `UUIDField`) to `apps/booking/models.py` (`apps/booking/migrations/0010_appointment_resources.py`) with `UniqueConstraint(fields=("appointment", "resource_id"))`, `Index(fields=("workspace", "resource_id", "appointment"))`, and `Index(fields=("workspace", "occupied_start", "id"))` on `Appointment`. `apps/booking` MUST NOT import `catalog.BookableResource` ORM model directly; all resource reads go through `apps/catalog/application/resources.py` DTO functions (`get_active_resources_for_booking` and new batched `get_resources_by_ids`).
- **FR-002 (Pure Domain Resource Validation & Interval Coalescing)**: Add `apps/booking/domain/resources.py` (pure Python, zero Django imports) defining `MAX_APPOINTMENT_RESOURCES = 10`, `validate_resource_id_list(raw)` (for JSON arrays), `parse_resource_ids_query(raw)` (for comma-separated query strings), and `merge_occupied_intervals(*streams)` (merges and coalesces arbitrary start-ordered half-open intervals into strictly disjoint sorted `(start, end)` intervals).
- **FR-003 (Dual Entitlement & `ActorScope` Enforcement)**: Require `APPOINTMENT_BOOKING` on all appointment operations as today; additionally require `RESOURCE_MANAGEMENT` whenever `resource_ids` is non-empty (availability, create, reschedule — including retaining non-empty attached resources on reschedule) or when `resource_id` filter is passed on list/calendar — always strictly AFTER actor/RBAC/credential checks. Verify every requested resource is `active`, at the offering's `location_id` in `workspace_id`, and allowed by `ActorScope` (`scope_allows_target`), failing uniformly with `404 not_found` otherwise.
- **FR-004 (Resource-Aware Availability & Atomic Reservation)**:
  - Extend `GET /v1/appointment_availability` with optional `resource_ids` comma-separated query param; merge provider + resource occupied intervals via `merge_occupied_intervals` and return canonical sorted `resource_ids` in the response.
  - Extend `POST /v1/appointments` with optional `resource_ids` JSON array; under deterministic `Workspace -> Membership/Credential -> (leaf shared_provider)` locking, validate active resources, verify slot availability across BOTH provider and all resources, atomically create `Appointment` + `AppointmentResource` rows, include canonical `resource_ids` in the idempotency fingerprint, response, and `appointment.created` event. Any conflict rolls back the entire transaction with `409 booking_conflict`, zero partial rows, zero events, and zero notifications.
- **FR-005 (Atomic Rescheduling & Automatic Release on Cancellation/Decline/Expiry)**:
  - Extend `POST /v1/appointments/{id}/reschedule` with optional `resource_ids` JSON array (when omitted, retain and re-validate existing attached resources; when provided, validate and atomically replace attached links). Self-exclude `appointment.pk` from BOTH provider and resource occupancy checks. Any conflict or inactive retained resource rolls back cleanly with `409 booking_conflict`, preserving original slot and resource links. Include `resource_ids` and `previous_resource_ids` in `appointment.rescheduled` event.
  - Ensure cancellation, decline, and approval expiry automatically release resource occupancy because occupancy queries filter on active statuses (`confirmed`, `checked_in`, `requested` with `approval_expires_at > now`). Include `resource_ids` in appointment snapshot and transition events.
- **FR-006 (N+1-Free Detail, List & Calendar Views with `resource_id` Filter)**:
  - Include canonical sorted `resource_ids` on `GET /v1/appointments/{id}`, `GET /v1/appointments`, and `GET /v1/appointment_calendar` using `.prefetch_related("resource_links")`.
  - Support optional `resource_id` UUID filter on `GET /v1/appointments` and `GET /v1/appointment_calendar`.
  - On `GET /v1/appointment_calendar`, enrich each entry with `"resources": [{"id", "code", "resource_type", "name"}]` fetched via one batched `get_resources_by_ids(workspace_id, page_resource_ids)` call (0 queries when page has no attached resources, 1 batched query when present -> `<= 6` total queries, O(1) constant count regardless of page size!).
- **FR-007 (OpenAPI 3.1.0 Contract Updates)**: Update `modora/api/openapi.py` and `tests/test_openapi_contract.py` with additive `resource_ids`/`resource_id`/`resources` parameters and schema properties across existing appointment endpoints (keeping `95` paths / `126` operations and zero breaking changes).
- **FR-008 (P7 Exit Check PostgreSQL Concurrency & Venue Workflow Suite)**: Add `apps/booking/tests/test_resource_reservations.py`, `apps/booking/tests/test_resource_reservation_policy.py`, and `apps/booking/tests/test_p7_exit_check.py` (real PostgreSQL `TransactionTestCase`) verifying the P7 Exit Check (*"A conflicting resource prevents the entire reservation. Verify a venue workflow."*), multi-provider shared-resource races, resource deactivation vs reservation races, credential revocation races, `ActorScope` isolation, and O(1) query-count N+1 prevention.
- **FR-009 (Bilingual AR/EN RTL/LTR Venue Booking UI & Playwright E2E)**: Update `appointmentAvailabilityApi.ts`, `appointmentReservationApi.ts`, `appointmentDecisionsApi.ts`, `appointmentCalendarApi.ts`, `WorkspaceAppointmentAvailability.tsx`, `WorkspaceAppointmentBooking.tsx`, `WorkspaceAppointmentReschedule.tsx`, `WorkspaceAppointmentCalendar.tsx`, and `frontend/src/i18n/messages.ts`, and add `frontend/tests/workspace-resource-reservations.spec.ts` covering EN (LTR desktop) and AR (RTL 320px mobile + desktop).

## Key Entities

- **AppointmentResource (`booking.AppointmentResource`)**: Join link inside `apps/booking` attaching an `Appointment` to a `catalog.BookableResource` by `resource_id` UUID (`id`, `workspace`, `appointment`, `resource_id`).
- **BookableResourceInfo (`catalog.application.ports`)**: Existing frozen DTO extended with batched lookup `get_resources_by_ids(workspace_id, resource_ids)` in `apps/catalog/application/resources.py`.

## Success Criteria

- **SC-001 (P7 Exit Check — Conflicting Resource Prevents Entire Reservation)**: Attempting to reserve or reschedule an appointment where ANY single requested resource conflicts (even with a free provider and other free resources) fails atomically with `409 booking_conflict`, committing zero `Appointment` rows, zero `AppointmentResource` rows, zero `Event` rows, and zero `AppointmentNotification` rows.
- **SC-002 (Real PostgreSQL Concurrency Safety)**: Concurrent PostgreSQL `TransactionTestCase` races between two different free providers requesting the same court/equipment, between a resource deactivation and a reservation, and between credential revocation and a Bearer reservation all serialize deterministically with exactly one winner and zero double-booking.
- **SC-003 (Full Venue Workflow Across Channels)**: End-to-end venue workflow (register courts/rooms/equipment -> query resource-constrained availability -> book court + equipment -> conflict rejects competing booking -> reschedule preserving/swapping resources -> cancel releases court -> rebook -> verify PII-free signed webhook events) passes across both Dashboard UI and External Bearer API in English (LTR) and Arabic (RTL, 320px mobile + desktop).
- **SC-004 (Backward Compatibility, Performance & Security)**: Existing P4–P6 bookings without `resource_ids` require only `appointment_booking` and pass with zero regressions; calendar and list endpoints maintain O(1) query count (`<= 6` queries on calendar); `ActorScope` and cross-tenant isolation return uniform `404 not_found`; OpenAPI (`95` paths / `126` ops), `ruff`, `gitleaks`, PostgreSQL suite, and full Playwright E2E suite pass with zero failures.

## Assumptions & Scope Boundaries

- **Included in P7.02**: Exclusive multi-resource reservation (`0..10` resources per appointment) alongside a required provider, merged coalesced occupancy interval checking (including service buffers), atomic create/reschedule/cancel lifecycle, O(1) N+1-free calendar/list/detail enrichment, dual entitlement & `ActorScope` enforcement, bilingual UI, and the P7 Exit Check venue workflow.
- **Out of Scope**: Service-level mandatory resource-type pools or automatic resource auto-assignment (avoiding speculative schema before commercial demand), public unauthenticated direct selection of internal `BookableResource` IDs (public visitors see derived availability only per `docs/domain-model.md`), and finite-capacity quantity/seat inventory (P8 Capacity Reservations).
