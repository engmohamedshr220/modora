# Feature Specification: Confirm, Expire or Release Seats Atomically & P8 Exit Check (P8.03)

**Feature Branch**: `feat/capacity-reservations`  
**Milestone**: P8.03 — Capacity reservations (includes P8 Exit Check)  
**Created**: 2026-12-26  
**Status**: Ready for implementation  
**Dependencies**: P8.01 (`specs/054-capacity-occurrences/`), P8.02 (`specs/055-capacity-holds/` — `CapacityBooking`, `Occurrence`, `capacity_booking` entitlement, `capacity:read`/`capacity:write` scopes, `booking_cap_due_expiry_idx`)

## Overview

Expiring seat holds created in P8.02 temporarily consume finite capacity on an `Occurrence`. To complete Modora's Capacity Reservations engine, operators, staff, external integrations, and background workers must transition holds cleanly and atomically:

1. **Confirm an active hold (`held -> confirmed`)**: Locks seats permanently before `hold_expires_at` passes without double-counting `Occurrence.reserved_quantity`, strictly rejecting past-due holds (`hold_expires_at <= now`) so expired holds can never be confirmed.
2. **Cancel / release a hold or confirmed booking (`held -> cancelled` or `confirmed -> cancelled`)**: Releases `booking.quantity` back to `Occurrence.reserved_quantity` **exactly once**, rejecting already-cancelled or expired bookings so seats can never be double-released or driven negative.
3. **Expire past-due holds atomically (`held -> expired`)**: Releases seats from holds where `hold_expires_at <= now` via both **lazy per-occurrence expiry** (under the `Occurrence` row lock during new hold creation, occurrence cancellation, and capacity reductions) and a **bounded Celery Beat sweep** (every 30s, short per-occurrence transactions using `booking_cap_due_expiry_idx`), emitting minimal PII-free `capacity_booking.expired` outbox events and audit entries with `actor_type = "system"`.
4. **P8 Exit Check verification**: Proves on real PostgreSQL that concurrent requests cannot oversell the final seats, concurrent confirm-vs-expire and double-cancel races serialize cleanly with exact `reserved_quantity`, expired holds free seats for subsequent holds, and a complete bilingual Event / Training Session workflow passes end to end across Dashboard UI, Bearer API, and signed webhook outbox.

## User Scenarios & Testing

### User Story 1 — Confirm an Active Hold Before Expiry (Priority: P1)

An authorized workspace owner, operational staff member (`receptionist`/`provider` within P6.02 `ActorScope`), or Bearer API client (`capacity:write`) confirms an unexpired `held` capacity booking (`hold_expires_at > now`), transitioning it atomically to `confirmed` without double-counting seats and rejecting any attempt to confirm a past-due, already-confirmed, cancelled, or expired booking.

**Why this priority**: Converting valid holds into confirmed seat reservations while strictly rejecting expired holds is essential for accurate attendance and revenue integrity.

**Independent Test**: Hold `3` seats on an occurrence (`total_capacity = 10`, `reserved_quantity = 3`). Call `POST /v1/capacity_bookings/{id}/confirm` -> returns `200` with `status = "confirmed"`, `confirmed_at` populated, `version = 2`, `ETag: "v2"`, `occurrence_reserved_quantity` STILL `3` (not `6`), and atomically records `capacity_booking.confirmed` in outbox and audit. Confirming again with a new key fails with `409 invalid_state_transition`. Creating a hold whose `hold_expires_at <= now` and attempting `POST /confirm` fails with `409 invalid_state_transition` with zero events or mutations.

**Acceptance Scenarios**:

1. **Given** an active `held` capacity booking `B1` with `hold_expires_at > now` on an in-scope occurrence `O1` (`reserved_quantity = 3`), **When** an authorized actor posts `POST /v1/capacity_bookings/{B1}/confirm` with body `{}` (and optional `If-Match` / `Idempotency-Key`), **Then** `B1` transitions to `status = "confirmed"`, sets `confirmed_at = now`, increments `B1.version`, leaves `O1.reserved_quantity = 3` unchanged, returns `200` + updated `ETag`, and atomically records `capacity_booking.confirmed` (`previous_status: "held"`) in both outbox and workspace audit history.
2. **Given** a `held` booking whose `hold_expires_at <= now` (even if the background sweep has not yet run), **When** an actor invokes `POST /v1/capacity_bookings/{id}/confirm`, **Then** the request is rejected with `409 invalid_state_transition` and leaves zero committed state changes or events.
3. **Given** a booking already in `confirmed`, `cancelled`, or `expired` status, **When** an actor invokes `POST /v1/capacity_bookings/{id}/confirm` (with a new or no idempotency key), **Then** the request fails with `409 invalid_state_transition` and emits zero events.
4. **Given** a stale `If-Match` header on `POST /confirm`, **When** checked under lock, **Then** the request fails with `412 precondition_failed`.

---

### User Story 2 — Cancel / Release Seats Exactly Once (Priority: P1)

An authorized owner, scoped staff member, or Bearer API client (`capacity:write`) cancels an active `held` booking (manual hold release) or a `confirmed` booking, atomically decrementing `Occurrence.reserved_quantity` by `booking.quantity` **once**, bumping both `CapacityBooking.version` and `Occurrence.version`, and rejecting duplicate or invalid cancellation attempts.

**Why this priority**: Releasing cancelled holds and bookings accurately restores sellable inventory without ever allowing double-release corruption (`reserved_quantity < 0` or phantom extra seats).

**Independent Test**: On an occurrence (`total_capacity = 10`), hold `4` seats (`B1`) and hold+confirm `3` seats (`B2`, so `reserved_quantity = 7`). Cancel `B1` (`held -> cancelled`) -> returns `200`, `cancelled_at` set, `occurrence_reserved_quantity` drops to `3`, `occurrence_remaining_capacity` rises to `7`, and `capacity_booking.cancelled` (`previous_status: "held"`) is recorded. Cancel `B1` again -> `409 invalid_state_transition`, `reserved_quantity` stays `3`. Cancel `B2` (`confirmed -> cancelled`) -> returns `200`, `reserved_quantity` drops to `0`, `capacity_booking.cancelled` (`previous_status: "confirmed"`) is recorded. Attempting to cancel an `expired` or past-due `held` booking (`hold_expires_at <= now`) fails with `409 invalid_state_transition`.

**Acceptance Scenarios**:

1. **Given** an active unexpired `held` booking `B1` (`quantity = 4`) on `O1` (`reserved_quantity = 7`), **When** an authorized actor posts `POST /v1/capacity_bookings/{B1}/cancel`, **Then** `B1` transitions to `cancelled` with `cancelled_at = now` and `version += 1`, `O1.reserved_quantity` decrements atomically to `3` (`O1.version += 1`), returns `200` with updated `ETag` and `occurrence_remaining_capacity`, and records `capacity_booking.cancelled` (`previous_status: "held"`) in outbox and audit.
2. **Given** a `confirmed` booking `B2` (`quantity = 3`) on `O1` (`reserved_quantity = 3`), **When** an authorized actor posts `POST /v1/capacity_bookings/{B2}/cancel`, **Then** `B2` transitions to `cancelled`, `O1.reserved_quantity` decrements atomically to `0`, and `capacity_booking.cancelled` (`previous_status: "confirmed"`) is recorded.
3. **Given** a booking already in `cancelled` or `expired` status (or a `held` booking with `hold_expires_at <= now`), **When** an actor invokes `POST /v1/capacity_bookings/{id}/cancel`, **Then** the request fails with `409 invalid_state_transition`, leaving `Occurrence.reserved_quantity` untouched and recording zero events.

---

### User Story 3 — Atomic Expiry of Past-Due Holds (Lazy + Bounded Celery Beat Sweep) (Priority: P1)

Past-due holds (`status = "held"` and `hold_expires_at <= now`) release their seats atomically and exactly once through both lazy per-occurrence expiry during conflicting capacity writes and a bounded periodic Celery Beat sweep every 30 seconds, recording minimal PII-free `capacity_booking.expired` events and audit entries under `actor_type = "system"`.

**Why this priority**: Unconfirmed holds must never lock up seats indefinitely; lazy expiry ensures immediate seat availability under demand while the Celery Beat sweep guarantees timely cleanup even on quiet occurrences.

**Independent Test**: Create an occurrence (`total_capacity = 5`) and hold `4` seats (`B1`) with `hold_expires_at` in the past. (a) Verify a new hold request for `3` seats triggers lazy expiry of `B1` inside the same occurrence lock, records `capacity_booking.expired` (`actor_type = "system"`) + `capacity_booking.held`, and succeeds with `reserved_quantity = 3`. (b) Separately, create an expired hold on another occurrence and invoke `POST /v1/occurrences/{id}/cancel` -> lazy expiry releases the expired hold first so occurrence cancellation succeeds. (c) Separately, create 3 expired holds across 2 occurrences and run `sweep_expired_capacity_holds` -> all 3 transition to `expired`, `reserved_quantity` returns to `0` on both occurrences, 3 `capacity_booking.expired` events (`request_id = null`, `actor_type = "system"`) and 3 audit entries are recorded, and re-running the sweep is a zero-op.

**Acceptance Scenarios**:

1. **Given** an occurrence `O1` (`total_capacity = 5`) with an expired hold `B1` (`quantity = 4`, `hold_expires_at <= now`), **When** a caller submits a valid `POST /v1/capacity_bookings` for `3` seats on `O1`, **Then** `B1` expires atomically under `O1`'s row lock (`status = "expired"`, `expired_at` set, `capacity_booking.expired` event + audit recorded), `O1.reserved_quantity` releases `4` and reserves `3` (`final reserved_quantity = 3`), and the new hold returns `201`.
2. **Given** an occurrence `O1` whose only active holds have all passed `hold_expires_at`, **When** the owner invokes `POST /v1/occurrences/{O1}/cancel` (or reduces `total_capacity` via `PATCH`), **Then** lazy expiry releases the past-due holds under lock first so valid cancellation / capacity adjustment succeeds cleanly.
3. **Given** multiple past-due `held` bookings across workspaces, **When** `booking.sweep_expired_capacity_holds` executes (scheduled every 30s in `CELERY_BEAT_SCHEDULE`), **Then** it processes bounded batches using short per-occurrence transactions (locking `Occurrence` then `CapacityBooking`), expires each due hold once, decrements `Occurrence.reserved_quantity`, records `capacity_booking.expired` (`actor_type = "system"`, `actor_id = 00000000-0000-0000-0000-000000000000`, `request_id = null`) + audit entries, and leaves non-expired holds and confirmed bookings untouched.
4. **Given** `GET /v1/occurrences` or `GET /v1/capacity_bookings` is called while a hold is past due, **When** the read executes, **Then** it performs zero writes and emits zero events (strictly obeying Modora's read-only event rule).

---

### User Story 4 — Real PostgreSQL Concurrency & P8 Exit Check (Event / Training Session) (Priority: P1)

Under real PostgreSQL contention, simultaneous hold requests cannot oversell the final seats, simultaneous confirm-vs-expire races and double-cancel races serialize cleanly with exactly one winner and accurate `reserved_quantity`, and a complete bilingual Event / Training Session workflow passes end to end through Dashboard UI, Bearer API, and signed webhook outbox.

**Why this priority**: Satisfies the P8 Exit Check release gate in `docs/roadmap.md`.

**Independent Test**: Run `apps/booking/tests/test_capacity_hold_lifecycle_concurrency.py` and `apps/booking/tests/test_p8_exit_check.py` on PostgreSQL 17 + Redis: prove (1) 5-way final-seat contention on 3 remaining seats yields 1 winner + 4 `409 capacity_exhausted` (`reserved_quantity == 4 <= 5`), (2) concurrent `confirm` vs `sweep_expired_capacity_holds` produces strictly one state transition and matching `reserved_quantity`, (3) concurrent double `cancel` produces 1 `200` + 1 `409 invalid_state_transition` releasing seats exactly once, (4) concurrent credential revocation blocks confirm/cancel and replay, and (5) full Event / Training Session workflow passes across Session + Bearer + Webhook Outbox + Audit.

**Acceptance Scenarios**:

1. **Given** a training session (`total_capacity = 5`, `2` confirmed seats, `3` remaining), **When** 5 concurrent requests (Session + Bearer) each request `2` seats with distinct keys, **Then** exactly 1 succeeds (`201`), 4 fail (`409 capacity_exhausted`), and `Occurrence.reserved_quantity == 4`.
2. **Given** a confirmed (or active held) booking `B1` (`quantity = 3`), **When** two concurrent `POST /v1/capacity_bookings/{B1}/cancel` requests race with distinct keys, **Then** exactly 1 succeeds (`200`), 1 fails (`409 invalid_state_transition`), `Occurrence.reserved_quantity` decrements by `3` exactly once, and exactly 1 `capacity_booking.cancelled` event is recorded.
3. **Given** a hold `B1` racing between `confirm` and `expire`, **When** both execute concurrently on PostgreSQL, **Then** lock ordering (`Occurrence` -> `CapacityBooking`) prevents deadlocks, produces either `confirmed` (seats retained) or `expired` (seats released once, `confirm` gets `409`), and never produces inconsistent counts.

---

### User Story 5 — Bilingual Arabic/English RTL/LTR Confirm & Release/Cancel UI (Priority: P2)

Workspace owners and scoped staff confirm active holds, release holds, and cancel confirmed bookings (with accessible native `<dialog>` confirmation for confirmed bookings) in Arabic (RTL, 320px mobile + desktop) and English (LTR desktop), seeing remaining capacity update live across both `WorkspaceCapacityHolds` and `WorkspaceOccurrences` and recovering cleanly from `409` expired/invalid transitions and `412` stale version conflicts.

**Why this priority**: Completes the operator workflow in the bilingual dashboard so staff can take a training/event booking from hold to confirmation or cancellation without leaving the UI.

**Independent Test**: Run Playwright E2E in EN (LTR desktop) and AR (RTL 320px mobile zero overflow): hold seats -> confirm hold (`200`, `If-Match` & `Idempotency-Key` sent, seats retained, `confirmed` badge + `confirmed_at` displayed) -> hold seats -> release hold (`200`, `cancelled` badge, remaining seats restored in both panels) -> cancel confirmed booking via `<dialog>` confirmation (restores seats, zero action buttons on terminal row) -> verify `409 invalid_state_transition` (expired hold) and `412 precondition_failed` render localized recovery alerts and reload live state.

**Acceptance Scenarios**:

1. **Given** a `held` row in `WorkspaceCapacityHolds`, **When** the owner or staff clicks **Confirm**, **Then** the UI sends `POST /v1/capacity_bookings/{id}/confirm` with `X-CSRFToken`, `Modora-Workspace`, `If-Match`, and a per-action `Idempotency-Key`, updates the row to `confirmed` (showing `confirmed_at`), and keeps remaining capacity intact.
2. **Given** a `held` row (or `confirmed` row), **When** the actor clicks **Release hold** (or **Cancel booking** and confirms in the accessible native `<dialog>`), **Then** the UI sends `POST /v1/capacity_bookings/{id}/cancel`, marks the row `cancelled` (removing action buttons), refreshes occurrences, and dispatches `modora-capacity-updated` so `WorkspaceOccurrences` shows the released seats live.
3. **Given** a confirm or cancel request returns `409 invalid_state_transition` or `412 precondition_failed`, **When** the error arrives, **Then** the UI displays localized recovery guidance and refreshes holds and occurrences.

---

### Edge Cases

- **No double-counting on `confirm`**: Confirming a `held` booking keeps `Occurrence.reserved_quantity` unchanged (seats were already reserved when the hold was created in P8.02).
- **Expiry backlog accounting**: `Occurrence.capacity_released_through` marks the cutoff through which due but still held rows have released their seats. `reserved_quantity` counts confirmed bookings plus held bookings whose expiry is after this cutoff. A nullable cutoff preserves existing counters during migration. A scoped partial index supports bounded expiry writes and aggregation of newly due rows.
- **Pre-transaction admission ordering**: Both `POST /v1/capacity_bookings/{id}/confirm` and `POST /v1/capacity_bookings/{id}/cancel` enforce `_admit_write` (auth, RBAC `capacity_bookings:write` / Bearer `capacity:write`, Redis session write rate limiting, and `capacity_booking` entitlement) **before** `If-Match` or body validation (`{}`), and re-verify locked authority **before** `IdempotencyService.run_atomic`.
- **Optional `If-Match` & `Idempotency-Key`**: Both `confirm` and `cancel` accept optional `If-Match: "v<version>"` (`412` if stale, `400` if malformed/`"*"`) and optional `Idempotency-Key` (replaying `200` + `ETag` + `Idempotent-Replayed: true`, or `409 idempotency_key_reused` on mismatch).
- **System actor identity for expiry**: `capacity_booking.expired` events and audit entries always use `actor_type = "system"`, `actor_id = UUID("00000000-0000-0000-0000-000000000000")`, and `request_id = None` (whether triggered by Celery Beat sweep or lazily inside a capacity mutation).
- **Failed admission**: A valid request that exceeds the capacity remaining after expiry returns `409 capacity_exhausted`. System expiry commits, and the rejected hold leaves no booking, hold event, audit entry, or consumed idempotency key. Unexpected write failures roll back system expiry and the attempted hold together.

## Functional Requirements

- **FR-001 (Pure Lifecycle Transition Rules)**: Extend `apps/booking/domain/capacity_bookings.py` (stdlib-only) with `CAPACITY_BOOKING_ACTIONS = ("confirm", "cancel")`, `SYSTEM_ACTOR_ID = UUID(int=0)`, `parse_etag`, `can_confirm_hold(status, hold_expires_at, now)`, `can_cancel_booking(status, hold_expires_at, now)`, and `is_hold_expired(status, hold_expires_at, now)`.
- **FR-002 (Atomic Confirm & Cancel Use Cases)**: Extend `CapacityBookingService` in `apps/booking/application/capacity_bookings.py` with `confirm(actor, workspace_id, booking_id, request_id, *, expected_etag=None, idempotency_key=None)` and `cancel(actor, workspace_id, booking_id, request_id, *, expected_etag=None, idempotency_key=None)` enforcing:
  - Pre-transaction `_admit_write` before `If-Match` and body validation;
  - Lock order `Workspace` -> `Membership`/`ApiCredential` -> `IdempotencyRecord` -> `Occurrence` (`SELECT ... FOR UPDATE`) -> `ActorScope` (`404`) -> `CapacityBooking` (`SELECT ... FOR UPDATE`);
  - Guarded updates preventing confirmation of expired holds (`hold_expires_at <= now` -> `409 invalid_state_transition`) and preventing double-release on cancel (decrementing `Occurrence.reserved_quantity` exactly once and bumping `Occurrence.version`);
  - Transactional PII-free `capacity_booking.confirmed` / `capacity_booking.cancelled` outbox event + workspace audit entry.
- **FR-003 (Atomic Lazy Expiry & Bounded Celery Beat Sweep)**:
  - `expire_due_holds_for_occurrence(occurrence, *, now=None, batch_size=100) -> int` in `apps/booking/application/capacity_expiry.py` requires an active transaction and locked `Occurrence`. It releases the seats of all newly due holds once, bumps `Occurrence.version` when seats are released, and persists up to `batch_size` expiry transitions with one outbox event and audit entry each (`actor_type="system"`, `actor_id=SYSTEM_ACTOR_ID`, `request_id=None`). When due rows remain, the cutoff prevents duplicate release and prevents confirmation or cancellation of an already accounted hold. The sweep completes the remaining transitions and clears the cutoff once the backlog is drained.
  - Invoke `expire_due_holds_for_occurrence` lazily inside `CapacityBookingService.create_hold`, `OccurrenceService.transition(..., action="cancel")`, and `OccurrenceService.update` (when reducing `total_capacity` below current `reserved_quantity`).
  - Add `CapacityHoldExpiryService(locks)` with bounded `sweep(now=None, *, batch_size=50, max_batches=10) -> int` running short per-occurrence transactions using `booking_cap_due_expiry_idx`, wired via `capacity_hold_expiry_service()` in `apps/booking/bootstrap.py`, exposed as `@shared_task(name="booking.sweep_expired_capacity_holds")` in `apps/booking/tasks.py`, and scheduled every `30.0`s (`expires: 28`) in `modora/settings.py` (`CELERY_BEAT_SCHEDULE`).
- **FR-004 (Events & Audit Capture)**:
  - Register `"capacity_booking.confirmed"`, `"capacity_booking.cancelled"`, and `"capacity_booking.expired"` in `apps/integrations/domain/webhooks.py`, extend `record_capacity_booking_event(...)` in `apps/integrations/application/events.py` with optional `previous_status`, `confirmed_at`, `cancelled_at`, `expired_at`.
  - Register `CAPACITY_BOOKING_CONFIRMED`, `CAPACITY_BOOKING_CANCELLED`, and `CAPACITY_BOOKING_EXPIRED` in `apps/workspaces/domain/audit.py`, `support_access.py`, and `apps/workspaces/models.py` (`apps/workspaces/migrations/0012_capacity_booking_lifecycle_audit.py`).
- **FR-005 (HTTP Endpoints, OpenAPI 3.1.0 & Staging Contract)**:
  - Add thin `capacity_booking_action_endpoint` in `apps/booking/api/capacity_booking_views.py` and register `capacity_bookings/<uuid:booking_id>/confirm` and `capacity_bookings/<uuid:booking_id>/cancel` in `apps/booking/api/urls.py` (`POST`, body `{}`, optional `If-Match`, optional `Idempotency-Key`, dual-channel Session + Bearer `capacity:write`).
  - Register both paths / 2 operations (`confirmCapacityBooking`, `cancelCapacityBooking`) in `modora/api/openapi.py` (`102 -> 104` paths, `136 -> 138` operations) and assert both paths match `deploy/staging/nginx.conf` in `tests/test_staging_contract.py`.
- **FR-006 (P8 Exit Check & Concurrency Test Suites)**: Add `apps/booking/tests/test_capacity_hold_lifecycle_concurrency.py` and `apps/booking/tests/test_p8_exit_check.py` (real PostgreSQL `TransactionTestCase`) verifying final-seat oversell prevention, confirm-vs-expire race, double-cancel race, revocation race, lazy + Celery sweep expiry, and the complete dual-channel Event / Training Session workflow.
- **FR-007 (Bilingual AR/EN RTL/LTR Confirm & Release/Cancel UI)**: Extend `frontend/src/workspaces/capacityBookingApi.ts`, `frontend/src/workspaces/WorkspaceCapacityHolds.tsx`, `frontend/src/i18n/messages.ts`, and `frontend/tests/workspace-capacity-holds.spec.ts` with Confirm, Release/Cancel (native `<dialog>` for confirmed bookings), live `modora-capacity-updated` seat sync, `409`/`412` recovery, and full bilingual EN/AR (320px + desktop) Training Session Playwright E2E coverage.

## Key Entities

- **CapacityBooking (`booking.CapacityBooking`)**: Existing P8.02 entity (zero schema changes) now transitioning across all 4 states (`held -> confirmed`, `held -> cancelled`, `confirmed -> cancelled`, `held -> expired`).
- **Occurrence (`booking.Occurrence`)**: Existing P8.01 entity (zero schema changes) whose `reserved_quantity` and `version` update atomically on cancellation and expiry, and remain intact on confirmation.
- **WorkspaceAuditEntry (`workspaces.WorkspaceAuditEntry`)**: Extended with `capacity_booking.confirmed`, `capacity_booking.cancelled`, and `capacity_booking.expired`.

## Success Criteria

- **SC-001 (Atomic Confirm, Cancel & Expiry)**: Active holds confirm without double-counting seats; past-due holds cannot be confirmed (`409`); cancellations release seats exactly once; lazy expiry and the 30s bounded Celery Beat sweep atomically expire due holds and emit PII-free `capacity_booking.{confirmed,cancelled,expired}` events and audit entries.
- **SC-002 (P8 Exit Check — Real PostgreSQL Concurrency & Event/Training Scenario)**: Concurrent holds cannot oversell the final seats; concurrent confirm-vs-expire and double-cancel races serialize deterministically with exact `Occurrence.reserved_quantity`; end-to-end Event / Training Session workflow passes across Dashboard UI, Bearer API, and signed webhook outbox.
- **SC-003 (Security, Scope & Admission Integrity)**: Pre-transaction `_admit_write`, lock-time authority recheck before idempotency replay, fail-closed `ActorScope` `404` concealment, and PII-free events/audits hold across all confirm/cancel/expiry paths.
- **SC-004 (Contract, Quality & Regression Gates)**: OpenAPI (`104` paths / `138` operations), staging Nginx contract, zero `apps/booking` model drift, full PostgreSQL + Redis backend test suite (including P8 Exit Check), Ruff, Gitleaks, frontend format/lint/typecheck/build, and full Playwright E2E suite all pass with zero failures.

## Assumptions & Scope Boundaries

- **Included in P8.03**: Atomic `confirm`, atomic `cancel` (covering both `held -> cancelled` release and `confirmed -> cancelled` cancellation), lazy per-occurrence expiry, bounded 30s Celery Beat expiry sweep, `capacity_booking.{confirmed,cancelled,expired}` events & audits, bilingual UI Confirm/Release/Cancel controls, and the P8 Exit Check verification suite.
- **Out of Scope**: Payment gateway settlement / refunds (P10 — per `docs/domain-model.md`, a late payment callback never automatically confirms an expired hold), unauthenticated public booking portal for capacity occurrences (deferred additive extension), and bulk occurrence-cancel cascading over confirmed bookings (owners cancel bookings explicitly before cancelling an occurrence with confirmed seats).
