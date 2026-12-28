# Feature Specification: Coordinate Schedules Across Authorized Locations (P6.03 & P6 Exit Check)

**Feature Branch**: `feat/teams-and-locations`  
**Milestone**: P6.03 — Teams and locations (+ P6 Exit Check)  
**Created**: 2026-12-26  
**Status**: Ready for implementation  
**Dependencies**: P6.01 (Invite and revoke staff), P6.02 (Scope roles by branch and department), P4.01–P4.13 (Schedules, Availability, Reservations, Rescheduling, Notifications)

## Overview

Service providers frequently work across multiple locations inside one business (for example, morning hours at a Cairo branch and evening hours at a Giza branch) and may also deliver services in more than one Modora workspace using the same platform account. Operators need a coordinated view of a provider's effective schedule and occupancy across their authorized locations, while the booking engine must strictly prevent double-booking that provider across locations within a workspace AND across workspaces—without ever disclosing details about unauthorized branches, departments, or other tenants.

This feature delivers multi-location schedule coordination, atomic cross-location and cross-tenant shared-provider conflict prevention, and the automated P6 Exit Check verifying revocation during use, scope-respecting access and deliveries, and zero-leakage shared-provider conflict handling.

## User Scenarios & Testing

### User Story 1 — View Coordinated Multi-Location Schedule Across Authorized Locations (Priority: P1)

An authorized workspace operator (owner, scoped or unscoped receptionist/provider, or external API client) inspects a provider's coordinated schedule across a bounded date range (up to 7 days). The response presents each authorized location's effective working hours and appointments in that location's own time zone, alongside opaque unavailable blocks for any overlapping commitments at unauthorized locations or in other workspaces.

**Why this priority**: Coordinating a multi-location provider requires one accurate, time-zone-aware view that strictly respects branch/department scope and tenant privacy.

**Independent Test**: Assign Provider P to Location 1 (Branch A, `Africa/Cairo`) and Location 2 (Branch B, `Asia/Dubai`), with bookings at both locations and a third booking in Workspace B (via the same linked platform account). Verify an owner sees both Location 1 and Location 2 with local hours/appointments plus an opaque unavailable block for Workspace B's booking, while a Branch-A-scoped receptionist sees ONLY Location 1 plus opaque unavailable blocks for both Location 2 and Workspace B—with zero Location 2 or Workspace B identifiers, names, or metadata anywhere in the response.

**Acceptance Scenarios**:

1. **Given** an authenticated workspace owner (or `appointments:read` Bearer credential) requesting a provider's coordinated schedule for a 1–7 day date range, **When** the provider is assigned to multiple active locations in the workspace, **Then** the response returns every authorized location with its IANA `time_zone`, per-day effective working hours (incorporating weekly hours, breaks, holidays, and date overrides), active appointments in local and UTC timestamps, conflict indicators, and any opaque external busy intervals.
2. **Given** a `receptionist` or `provider` scoped to Branch A (or Branch A / Dept 1), **When** they query a provider's coordinated schedule, **Then** only locations inside their authorized scope appear in `locations`, while appointments at unauthorized locations (e.g., Branch B) or external workspaces appear strictly as opaque `{occupied_start, occupied_end, reason: "unavailable"}` blocks with zero location, branch, department, service, customer, or other-tenant details.
3. **Given** a scoped staff member queries a provider who has zero active assignments inside the caller's authorized scope (or passes an out-of-scope `location_id` filter), **When** the request is evaluated, **Then** the request returns uniform `404 not_found` without revealing whether the provider works at other branches.
4. **Given** a caller requests a date range exceeding 7 days (`end_date - start_date >= 7`), inverted dates (`end_date < start_date`), or an invalid UUID, **When** the request is validated, **Then** it fails cleanly with `400 validation_error`.
5. **Given** a workspace whose `appointment_booking` entitlement is disabled, **When** an operator queries coordinated schedules, **Then** the request fails with `403 entitlement_required`.

---

### User Story 2 — Prevent Shared-Provider Double-Booking Across Locations and Across Workspaces (Priority: P1)

When a provider is linked to a verified platform account via active workspace memberships across two workspaces (or assigned to multiple locations within one workspace), both availability queries and atomic booking/rescheduling mutations consider all active occupied intervals of that shared provider. Concurrent booking attempts for the same shared provider across two tenants serialize atomically with zero deadlocks so at most one succeeds, and any conflict reveals zero information about the other tenant.

**Why this priority**: Preventing double-booking of real people across locations and tenants without leaking other-tenant details is a core Modora invariant and an explicit P6 Exit Check requirement.

**Independent Test**: Link Platform Account U1 to Provider P1 in Workspace A (via active membership M1) and Provider P2 in Workspace B (via active membership M2). Race concurrent `POST /v1/appointments` requests (and public booking + reschedule races) for `10:00–10:30 UTC` in Workspace A and Workspace B on real PostgreSQL. Verify exactly one succeeds (`201`) and the other receives `409 booking_conflict` with a generic bilingual error revealing zero identifiers, names, or metadata from the winning workspace, and verify availability queries in the losing workspace omit the occupied slot cleanly.

**Acceptance Scenarios**:

1. **Given** Provider P1 in Workspace A and Provider P2 in Workspace B are linked to the same platform account via their workspace memberships, **When** an appointment is confirmed (or unexpired requested / checked-in) for P1 in Workspace A covering `[10:00Z, 10:30Z)` (including service buffers), **Then** `GET /v1/appointment_availability` (private and public) for P2 in Workspace B omits all overlapping slots without revealing any Workspace A metadata.
2. **Given** the same shared provider across Workspace A and Workspace B, **When** two concurrent reservation requests (dashboard, external API, or public booking) target overlapping slots in Workspace A and Workspace B simultaneously on PostgreSQL, **Then** deterministic transaction locking serializes both requests with zero deadlocks: exactly one succeeds (`201`) and the other fails with `409 booking_conflict` recording zero appointments, zero events, and zero notifications.
3. **Given** an existing appointment for P2 in Workspace B, **When** an operator or customer attempts to reschedule it (`POST /v1/appointments/{id}/reschedule` or public reschedule) onto a slot occupied by P1 in Workspace A, **Then** the reschedule fails with `409 booking_conflict`, preserves P2's original slot intact, and reveals zero Workspace A details.
4. **Given** a `409 booking_conflict` caused by another tenant's booking (or an out-of-scope branch's booking), **When** comparing its RFC 9457 Problem Details payload in English and Arabic against a normal same-location booking conflict, **Then** the payloads are identical (ignoring `request_id`) and contain zero cross-tenant or out-of-scope identifiers, names, or reason distinctions.
5. **Given** a solo provider with no linked platform account (`membership_id = null`), **When** booking or querying availability, **Then** cross-workspace conflict checks are skipped cleanly with zero regression to solo P4–P6.02 workflows.

---

### User Story 3 — Verify Complete P6 Exit Check End-to-End (Priority: P1)

Automated PostgreSQL concurrency and integration tests prove all three invariants of the P6 milestone Exit Check together:
1. Revoking a receptionist during active use immediately terminates subsequent operational access and ensures future webhook deliveries and email notifications respect scope.
2. Branch- and department-scoped roles see only authorized locations and receive only opaque conflict indicators without out-of-scope metadata.
3. Shared-provider conflicts across two tenants prevent double-booking atomically and reveal zero other-tenant details.

**Why this priority**: Milestone P6 cannot close until the roadmap's Exit Check is proven with automated PostgreSQL evidence.

**Independent Test**: Run `apps/booking/tests/test_p6_exit_check.py` on real PostgreSQL exercising all three Exit Check scenarios end-to-end and confirming zero regressions across the entire backend suite.

**Acceptance Scenarios**:

1. **Given** an active receptionist scoped to Branch 1 confirming an appointment concurrently with the owner revoking the receptionist's membership, **When** both execute simultaneously on PostgreSQL, **Then** revocation either blocks the confirm (zero `appointment.confirmed` events/webhook deliveries/emails) or commits immediately after so the very next request fails (`404`) with zero unauthorized events or deliveries.
2. **Given** a scoped receptionist attempting to read or mutate an appointment in Branch 2, **When** the request executes, **Then** it fails with `404 not_found` and generates zero webhook deliveries and zero email notifications.
3. **Given** concurrent cross-tenant reservations for a shared provider, **When** both execute on PostgreSQL, **Then** exactly one commits and the loser receives a generic `409 booking_conflict` with zero other-tenant data in HTTP responses, audit entries, or outbox events.

---

### User Story 4 — Bilingual Arabic/English RTL/LTR Multi-Location Schedule Coordination UI (Priority: P2)

Authorized workspace operators (owners and active `receptionist`/`provider` staff) open the Coordinated Schedule panel in the dashboard in English (LTR) or Arabic (RTL) on desktop and mobile (320px), select a provider and bounded date range (up to 7 days), inspect per-location working hours and appointments in each location's local time zone, see clear conflict badges and opaque unavailable blocks, and experience immediate concealment upon authority loss.

**Why this priority**: Operators managing multi-location providers need an accessible, bidirectional visual view of schedule coordination without manually switching between individual locations.

**Independent Test**: Run Playwright E2E in English (LTR desktop) and Arabic (RTL, 320px mobile + desktop): inspect a provider across two locations in different time zones with an opaque external busy block, verify zero horizontal overflow at 320px RTL, verify localized conflict badges and privacy-safe opaque block rendering, and verify immediate UI concealment on `404` authority loss.

**Acceptance Scenarios**:

1. **Given** an owner viewing the Coordinated Schedule panel in English (LTR), **When** they choose a provider and 7-day range, **Then** each authorized location displays its localized name, IANA time zone, daily effective hours, authorized appointments in local time, conflict indicator badges, and a separate opaque unavailable-commitments section containing zero external tenant/location details.
2. **Given** a scoped receptionist viewing the panel in Arabic (RTL) on a 320px mobile viewport, **When** the schedule loads, **Then** only their authorized location(s) and opaque unavailable blocks render cleanly in RTL with bidirectional `<bdi dir="ltr">` timestamps and zero horizontal overflow.
3. **Given** the operator's membership is revoked or narrowed while the panel is open, **When** a query returns `401` or `404`, **Then** the UI immediately dispatches `workspace-authority-lost` and conceals all workspace data.

---

### Edge Cases

- **Multi-time-zone locations for the same provider**: A provider assigned to `Africa/Cairo` (UTC+2) and `Asia/Dubai` (UTC+4) on the same calendar date has different UTC envelopes per location; the coordination service computes the union UTC window (`[min_utc_start, max_utc_end)`) so no boundary-straddling booking or buffer is missed!
- **Service buffers on shared-provider conflicts**: Buffers are already baked into `Appointment.occupied_start` / `Appointment.occupied_end`, so cross-location and cross-tenant conflict checks compare `[occupied_start, occupied_end)` half-open intervals seamlessly.
- **Cancelled, declined, expired, or no-show appointments**: Non-occupancy statuses (`cancelled`, `declined`, `expired`, `no_show`, `completed`) NEVER create cross-tenant conflicts or opaque busy intervals. Unexpired `requested` appointments (`approval_expires_at > now`), `confirmed`, and `checked_in` appointments DO participate in occupancy.
- **Unlinking a provider's `membership_id`**: Updating a provider via `PATCH /v1/providers/{id}` to set `membership_id: null` clears `linked_account_id = None` atomically, stopping cross-workspace conflict sharing for that provider.
- **Revoked membership vs existing committed bookings**: If a provider already has a committed active appointment in Workspace B, that appointment continues to occupy their time until cancelled/completed so they cannot be double-booked elsewhere; no Workspace B details are ever disclosed.
- **Same-workspace provider without `membership_id`**: Still coordinates across ALL of their assigned locations inside the same workspace and enforces intra-workspace cross-location conflict prevention identically!
- **No overlapping opaque intervals**: When a provider has no commitments outside the caller's authorized locations, `opaque_busy_intervals` is `[]` and `has_conflict` accurately reflects only intra-workspace multi-location overlaps (if any).
- **Date range bounds**: `start_date == end_date` (1 day) and `(end_date - start_date).days == 6` (7 days) succeed; `(end_date - start_date).days >= 7` (8+ days) or `end_date < start_date` fail with `400 validation_error`.

## Functional Requirements

- **FR-001 (Shared Provider Platform Linkage Without Cross-App FKs)**: Add nullable `linked_account_id = UUIDField(null=True, blank=True)` with a partial PostgreSQL index to `catalog.Provider` (backfilled via migration for existing linked providers). Populate/clear `linked_account_id` automatically via `apps/workspaces/application/permissions.py:membership_account_id(workspace_id, membership_id)` whenever `Provider.membership_id` is created or updated. Never expose `linked_account_id` in public/workspace API responses or errors.
- **FR-002 (Cross-Location & Cross-Tenant Occupied Interval Resolution)**: Extend `apps/booking/application/availability.py:occupied_appointment_intervals` to resolve all active provider IDs sharing the same `linked_account_id` (via `apps/catalog/application/providers.py:shared_provider_context`) and query ONLY `(occupied_start, occupied_end)` tuples using an indexed lookup (`booking_appt_prov_occ_idx`) without fetching any cross-tenant metadata.
- **FR-003 (Deadlock-Free Cross-Tenant Shared-Provider Locking)**: Add transaction-scoped PostgreSQL advisory locking (`pg_advisory_xact_lock` keyed by SHA-256 of `modora:booking.shared_provider:<linked_account_id>`) in `apps/catalog/infrastructure/locks.py:PostgresLocks.lock_shared_provider(account_id)`. Acquire this lock strictly AFTER `Workspace` / `Membership` / `IdempotencyRecord` locks and BEFORE checking `reservation_slot` in `ReservationService.create`, `PublicBookingService.create`, `RescheduleService.reschedule`, and `PublicRescheduleService.reschedule`. Map lock timeouts cleanly to `503 service_unavailable`.
- **FR-004 (Zero-Leakage Conflict Responses)**: Guarantee that every `409 booking_conflict` (private or public, EN or AR) caused by an external tenant or out-of-scope location uses the exact standard generic Problem Details response with zero other-tenant workspace, location, provider, service, customer, or appointment data in responses, logs, audit entries, or outbox events.
- **FR-005 (Coordinated Multi-Location Schedule Read Endpoint)**: Expose `GET /v1/schedule_coordination` (`provider_id`, `start_date`, `end_date`, optional `location_id`) for dual-channel session (`appointments:read`, `Modora-Workspace`) and Bearer (`appointments:read`), requiring `appointment_booking` entitlement, enforcing `1 <= days <= 7`, respecting `ActorScope` (`404 not_found` if provider has zero authorized locations in scope or `location_id` is out of scope), returning per-authorized-location effective daily hours, conflict flags, and appointments in location local time, plus merged opaque `opaque_busy_intervals` (`{occupied_start, occupied_end, reason: "unavailable"}`) with bounded O(1) SQL queries (zero N+1).
- **FR-006 (Pure Domain Coordination Logic)**: Keep date-range validation, interval merging, half-open overlap detection (`has_conflict`), and opaque busy-block projection in pure Python (`apps/booking/domain/coordination.py`) with zero Django/DB imports.
- **FR-007 (OpenAPI 3.1.0, Session Transport & Staging Proxy)**: Publish `GET /v1/schedule_coordination` (`getScheduleCoordination`) and its schemas in `/v1/openapi.json` (updating totals from `89` paths / `118` ops to `90` paths / `119` ops), add `/v1/schedule_coordination` to `apps/identity/api/session_transport.py`, and route `schedule_coordination` behind staging auth in `deploy/staging/nginx.conf`.
- **FR-008 (P6 Exit Check Automated Proof)**: Implement real PostgreSQL `TransactionTestCase` integration & concurrency tests in `apps/booking/tests/test_p6_exit_check.py` proving all three P6 Exit Check invariants (receptionist revocation during use + scoped deliveries, scoped multi-location coordination + opaque blocks, and concurrent cross-tenant shared-provider booking race with zero other-tenant leakage).
- **FR-009 (Bilingual Multi-Location Coordination UI & E2E)**: Build `WorkspaceScheduleCoordination.tsx` + `scheduleCoordinationApi.ts`, mount in `WorkspacePage.tsx` for owners and active staff, add EN/AR `scheduleCoordinationMessages`, update `workspace-schedule.spec.ts` mocks, and add Playwright E2E tests in `frontend/tests/workspace-schedule-coordination.spec.ts` covering EN (LTR desktop), AR (RTL 320px + desktop), opaque conflict rendering, and authority-loss concealment.

## Key Entities

- **Provider (`catalog.Provider`)**: Extended with internal nullable `linked_account_id` UUID (populated from active `workspaces.Membership.user_id` via application interface; indexed via partial index `catalog_prov_linked_acct_idx`).
- **Appointment (`booking.Appointment`)**: Extended with index `booking_appt_prov_occ_idx` on `(provider, occupied_start)` to make cross-workspace shared-provider occupancy checks fast and bounded.
- **ScheduleCoordinationView (read projection)**: Derived per-request view combining authorized locations' schedules/exceptions/appointments with merged opaque unavailable intervals (`{occupied_start, occupied_end, reason: "unavailable"}`).

## Success Criteria

- **SC-001 (Coordinated Multi-Location Read)**: `GET /v1/schedule_coordination` returns accurate per-location local effective hours, conflict flags, authorized appointments, and opaque unavailable blocks in bounded O(1) SQL queries while strictly obeying `ActorScope` (`404` for out-of-scope targets) and revealing zero unauthorized/other-tenant metadata.
- **SC-002 (Shared-Provider Conflict Prevention Under Contention)**: Concurrent cross-tenant bookings (private, API, public, and reschedule) for a shared provider on real PostgreSQL produce zero deadlocks, zero double-bookings (exactly 1 winner, 1 `409 booking_conflict`), and zero other-tenant details in any response, log, audit entry, or event.
- **SC-003 (P6 Exit Check Pass)**: All three P6 Exit Check invariants pass deterministically on real PostgreSQL in `apps/booking/tests/test_p6_exit_check.py`.
- **SC-004 (Backward Compatibility & Contracts)**: OpenAPI (`90` paths / `119` ops), staging Nginx contract, full backend suite (`bash scripts/verify-backend.sh`), Ruff, Gitleaks, frontend format/lint/typecheck/build, and full Playwright E2E suite (including `workspace-schedule-coordination.spec.ts` in EN LTR & AR RTL 320px) all pass with zero regressions.

## Assumptions & Scope Boundaries

- **Included in P6.03**: Multi-location schedule coordination read API, automatic shared-provider conflict prevention across workspaces via `Provider.membership_id -> linked_account_id`, opaque busy indicators, bilingual coordination UI, and full P6 Exit Check verification.
- **Deferred to P13.02**: Explicit opt-in cross-workspace free/busy sharing configuration with partner organizations (in P6.03, cross-workspace conflict protection applies strictly and automatically only to the SAME real person's own verified platform account linked via active workspace memberships, and exposes ONLY opaque unavailability with zero other-tenant metadata).
- **Out of Scope**: Writing/editing schedules in bulk across multiple locations in one request (individual schedule edits continue using `PATCH /v1/schedules/{provider_id}/{location_id}` and `PATCH /v1/schedule_exceptions/{location_id}/{local_date}`), and cross-workspace appointment transfers.
