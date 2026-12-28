# Tasks: Reserve Rooms, Courts or Equipment with Required Providers (P7.02)

**Feature**: `053-exclusive-resource-reservations`  
**Branch**: `feat/exclusive-resources`  
**Design references**: [spec.md](spec.md) · [data-model.md](data-model.md) · [contracts/exclusive-resource-reservations.md](contracts/exclusive-resource-reservations.md) · [plan.md](plan.md)

## Parallel Ownership Rules

- **Backend Track (`backend-impl`)** owns ONLY files under `apps/`, `modora/`, and `tests/` (`T001`–`T010`).
- **Frontend Track (`frontend-impl`)** owns ONLY files under `frontend/` (`T011`–`T014`).
- **Zero shared files** exist between Backend and Frontend tracks. Both tracks can execute in parallel immediately because every query parameter, request/response field, and error code is locked in [contracts/exclusive-resource-reservations.md](contracts/exclusive-resource-reservations.md).
- **Strict DDD Guardrails**:
  - `apps/booking/domain/resources.py` MUST NOT import Django, DRF, Celery, or Redis.
  - `apps/booking/` MUST NOT import `apps.catalog.models.BookableResource` anywhere — use ONLY `apps/catalog/application/resources.py` (`get_active_resources_for_booking`, `get_resources_by_ids`).
  - `apps/booking/api/` MUST NOT import `domain/` or ORM `models` directly (import validation helpers re-exported from `apps/booking/application/`).

---

## Phase 1 — Pure Domain Rules, Catalog Batched Selector & Persistence (Backend Track)

**Goal**: Implement pure multi-resource validation and interval coalescing, add batched catalog read DTO lookup, and add `AppointmentResource` + occupancy index migration.

- [ ] **T001 [P]** Implement pure resource reservation domain rules in `apps/booking/domain/resources.py` and add batched catalog selector in `apps/catalog/application/resources.py`:
  - In `apps/booking/domain/resources.py` (new, pure Python — stdlib only): define `MAX_APPOINTMENT_RESOURCES = 10`, `validate_resource_id_list(raw) -> tuple[UUID, ...]` (0..10 distinct canonical UUID strings sorted by `str(uid)`), `parse_resource_ids_query(raw: str | None) -> tuple[UUID, ...]` (comma-separated 1..10 distinct canonical UUIDs, rejecting empty string/segments/duplicates/`> 10`), and `merge_occupied_intervals(*streams)` (merges and coalesces arbitrary start-ordered half-open intervals into strictly disjoint sorted `(start, end)` tuples using `heapq.merge`).
  - In `apps/catalog/application/resources.py`: add `get_resources_by_ids(workspace_id: UUID, resource_ids: Sequence[UUID]) -> dict[UUID, BookableResourceInfo]` returning all matching workspace resources (any status) in one query (`if not resource_ids: return {}`).
  - **Completion check**: `uv run python -c "import apps.booking.domain.resources; from apps.catalog.application.resources import get_resources_by_ids"` succeeds with zero Django imports in `apps/booking/domain/resources.py`.

- [ ] **T002** Add `AppointmentResource` model, `Appointment` occupancy index, and migration in `apps/booking/models.py` and `apps/booking/migrations/0010_appointment_resources.py` (depends on T001):
  - In `apps/booking/models.py`: add `AppointmentResource` (`id`, `workspace` FK `PROTECT`, `appointment` FK `PROTECT` `related_name="resource_links"`, `resource_id` `UUIDField`) with `UniqueConstraint(fields=("appointment", "resource_id"), name="booking_appt_res_unique")` and `Index(fields=("workspace", "resource_id", "appointment"), name="booking_appt_res_ws_res_idx")`. Add `Index(fields=("workspace", "occupied_start", "id"), name="booking_appt_ws_occ_idx")` to `Appointment.Meta.indexes`.
  - Generate `apps/booking/migrations/0010_appointment_resources.py`.
  - **Completion check**: `uv run python manage.py makemigrations --check --dry-run` passes with zero drift.

**Checkpoint (Phase 1)**: Pure interval coalescing, batched catalog DTO selector, and `AppointmentResource` schema are ready.

---

## Phase 2 — Resource-Aware Availability, Atomic Reservation, Rescheduling & Calendar Services (Backend Track)

**Goal**: Integrate exclusive multi-resource occupancy, dual entitlements, fail-closed `ActorScope`, atomic rollback, and O(1) N+1-free reads across `apps/booking/application/`.

- [ ] **T003 [US1][US3]** Extend availability and occupancy calculation in `apps/booking/application/availability.py` (depends on T001, T002):
  - Re-export `parse_resource_ids_query` and `validate_resource_id_list` for `apps/booking/api/`.
  - Extend `AvailabilityQuery` with `resource_ids: tuple[UUID, ...] = ()`.
  - Add `validate_booking_resources(workspace_id, location_id, resource_ids, *, auth_scope=WORKSPACE_WIDE_SCOPE, missing_error=BookingNotFound)` calling `get_active_resources_for_booking` and checking `len(resources) == len(resource_ids)` + `scope_allows_target` on every resource.
  - Add `occupied_resource_intervals(workspace_id, resource_ids, start, end, now, *, exclude_appointment_id=None)`.
  - Update `_available_candidates`, `appointment_slots`, `available_slot_for_start`, and `availability_snapshot` to accept `resource_ids: tuple[UUID, ...] = ()`, coalescing provider + resource intervals via `merge_occupied_intervals` (properly closing iterators in `finally:`) and returning `"resource_ids": [str(uid) for uid in resource_ids]` in `availability_snapshot`.
  - In `AvailabilityService.availability`: if `query.resource_ids` is non-empty, enforce `require_module_access(workspace_id, RESOURCE_MANAGEMENT)` after `self._authorize` and validate via `validate_booking_resources`.
  - **Completion check**: `uv run python -c "import apps.booking.application.availability"` succeeds.

- [ ] **T004 [US1][US2]** Extend atomic reservation and detail services in `apps/booking/application/reservations.py` (depends on T003):
  - Extend `ReservationCommand` with `resource_ids: tuple[UUID, ...] = ()`.
  - Update `appointment_snapshot(appointment, *, resource_ids=None)` to always include `"resource_ids": [...]` (using passed `resource_ids`, or prefetched `resource_links`, or `values_list`).
  - Update `reservation_slot(..., resource_ids=())` to pass `resource_ids` into `available_slot_for_start`.
  - Update `_reserve_confirmed` to validate `command.resource_ids` via `validate_booking_resources`, check coalesced slot availability, create `Appointment` + `AppointmentResource.objects.bulk_create(...)` atomically inside the same transaction, and pass `resource_ids` to `record_appointment_created` (which includes `"resource_ids"` in `event.data`) and `appointment_snapshot`.
  - Update `ReservationService.create`: include `"resource_ids"` in idempotency payload when non-empty; under lock, enforce `require_module_access(workspace_id, RESOURCE_MANAGEMENT)` when `command.resource_ids` is non-empty (after `APPOINTMENT_BOOKING`).
  - Update `ReservationService.detail` to add `.prefetch_related("resource_links")`.
  - **Completion check**: `uv run python -c "import apps.booking.application.reservations"` succeeds.

- [ ] **T005 [US3]** Extend rescheduling, decisions, cancellations, outcomes, and calendar services in `apps/booking/application/rescheduling.py`, `apps/booking/application/calendar.py`, `apps/booking/application/decisions.py`, `apps/booking/application/cancellations.py`, and `apps/booking/application/outcomes.py` (depends on T004):
  - In `rescheduling.py`: update `_apply_reschedule` and `RescheduleService.reschedule` to accept optional `resource_ids: tuple[UUID, ...] | None = None` and `auth_scope`. Retain existing attached `resource_ids` when omitted (re-checking `RESOURCE_MANAGEMENT` and re-verifying all retained resources are still `active` -> `BookingConflict` if deactivated/archived); when explicitly provided, require `RESOURCE_MANAGEMENT` (if non-empty), validate via `validate_booking_resources(..., missing_error=BookingNotFound)`, check coalesced occupancy excluding `appointment.pk`, and atomically sync `AppointmentResource` links. Include `"previous_resource_ids"` and `"resource_ids"` in `appointment.rescheduled` event. Update idempotency payload when `resource_ids is not None`.
  - In `calendar.py`: add optional `resource_id=None` filter to `apply_appointment_filters` and `CalendarService.calendar` (requiring `RESOURCE_MANAGEMENT` when provided). Add `.prefetch_related("resource_links")`, batch-fetch `get_resources_by_ids(workspace_id, page_rids)` ONLY when `page_rids` is non-empty (0 extra queries when page has no resources, 1 batched query when present -> `<= 6` total queries!), and return `"resources": [...]` alongside `"resource_ids"` in `_calendar_item`.
  - In `decisions.py`: add optional `resource_id=None` filter to `DecisionService.list_appointments` (requiring `RESOURCE_MANAGEMENT` when provided) and `.prefetch_related("resource_links")`; include `"resource_ids"` in `_record_decision_event`.
  - In `cancellations.py` and `outcomes.py`: include `"resource_ids"` in `_record_cancelled_event` and `_record_outcome_event`.
  - **Completion check**: `uv run python -c "import apps.booking.application.rescheduling, apps.booking.application.calendar, apps.booking.application.decisions, apps.booking.application.cancellations, apps.booking.application.outcomes"` succeeds.

---

## Phase 3 — HTTP Views & OpenAPI 3.1.0 Contract Updates (Backend Track)

**Goal**: Wire optional `resource_ids`/`resource_id` request parsing cleanly in thin API views and publish updated OpenAPI 3.1.0 schemas.

- [ ] **T006 [US1][US3]** Update thin booking API views and OpenAPI in `apps/booking/api/availability_views.py`, `apps/booking/api/reservation_views.py`, `modora/api/openapi.py`, and `tests/test_openapi_contract.py` (depends on T005):
  - In `apps/booking/api/availability_views.py`: allow optional `resource_ids` query param parsed via application-re-exported `parse_resource_ids_query`.
  - In `apps/booking/api/reservation_views.py`:
    - In `_parse_reservation_body`: accept optional `"resource_ids"` validated via application-re-exported `validate_resource_id_list`.
    - In `_parse_reschedule_body`: accept optional `"resource_ids"` validated via `validate_resource_id_list`, returning `(starts_at, resource_ids)`.
    - In `_parse_list_query`: accept optional `"resource_id"` canonical UUID filter (wired to both `GET /v1/appointments` and `GET /v1/appointment_calendar` and included in pagination links).
    - Update `"booking_conflict"` bilingual detail text per [contracts/exclusive-resource-reservations.md](contracts/exclusive-resource-reservations.md) §2.2.
  - In `modora/api/openapi.py` and `tests/test_openapi_contract.py`: add `CalendarResourceSummary` schema and additive `resource_ids`/`resource_id`/`resources` fields/params on existing appointment schemas/endpoints (retaining `95` paths / `126` ops and asserting the new properties in `tests/test_openapi_contract.py`).
  - **Completion check**: `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

---

## Phase 4 — Backend Verification & P7 Exit Check Suite (Backend Track)

**Goal**: Verify pure domain policies, full resource reservation lifecycle, N+1 query bounds, backward compatibility, and real PostgreSQL P7 Exit Check concurrency & venue workflow.

- [ ] **T007 [P] [US1][US3]** Add pure domain policy tests in `apps/booking/tests/test_resource_reservation_policy.py` (depends on T001):
  - Test `validate_resource_id_list` (empty, single, multiple sorted, duplicates, `> 10`, non-canonical UUID, wrong type), `parse_resource_ids_query` (single, comma-separated sorted, empty string, empty segment, duplicates, `> 10`, malformed UUID), and `merge_occupied_intervals` (empty, single stream, disjoint multi-stream, overlapping, adjacent, nested/contained, identical-start differing-end intervals).
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/booking/tests/test_resource_reservation_policy.py` passes.

- [ ] **T008 [P] [US1][US3]** Update `apps/booking/tests/test_reservations.py` and add comprehensive API/RBAC/entitlement/scope/N+1 tests in `apps/booking/tests/test_resource_reservations.py` (depends on T006):
  - In `apps/booking/tests/test_reservations.py`: add `"resource_ids"` to the expected `event.data` key tuple at line 161 (confirming `[]` on bookings without resources).
  - In `apps/booking/tests/test_resource_reservations.py` (new):
    - Availability filtering with `resource_ids` (single & multi-resource, buffer overlap, half-open boundary `[start, end)`, expired `requested` deadline release).
    - Atomic reservation via Session AND Bearer (`appointments:write`): `201` with sorted `resource_ids`, `appointment.created` event (PII-free), idempotency replay (`201` + `Idempotent-Replayed: true`) and different-`resource_ids` mismatch (`409 idempotency_key_reused`).
    - Conflicting resource with free provider & free second resource -> `409 booking_conflict`, zero `Appointment`, zero `AppointmentResource`, zero `Event`, zero `AppointmentNotification`.
    - Invalid/inactive/archived/wrong-location/cross-tenant/out-of-`ActorScope` resource -> uniform `404 not_found`.
    - Dual entitlement gating: `403 entitlement_required` when `resource_management` disabled and `resource_ids` non-empty (or `resource_id` filter used); authority-before-entitlement ordering; backward compatibility when `resource_ids` omitted.
    - Rescheduling: self-exclusion on overlapping new time, conflict rollback preserving original slot & resources, retained inactive/archived resource -> `409`, explicit resource swap (`[Pitch 1] -> [Pitch 2]`) & detach (`[]`), `appointment.rescheduled` event with `previous_resource_ids` and `resource_ids`.
    - Cancellation releasing resource occupancy once so another provider can book immediately.
    - Calendar & list `resource_id` filtering, batched `resources[]` labels (even after a resource is archived), and `CaptureQueriesContext` O(1) N+1 guard (`len(small_ctx) == len(large_ctx)` and `<= 6` queries).
  - **Completion check**: Real PostgreSQL test run on `apps/booking/tests/test_resource_reservations.py`, `test_reservations.py`, `test_availability.py`, `test_rescheduling.py`, `test_cancellations.py`, `test_decisions.py`, `test_calendar.py`, and `test_outcomes.py` passes with 0 failures.

- [ ] **T009 [US2]** Add real PostgreSQL `TransactionTestCase` P7 Exit Check suite in `apps/booking/tests/test_p7_exit_check.py` (depends on T006):
  - **Exit Check 1 (Multi-provider shared-resource race)**: Two threads simultaneously reserve the same slot for DIFFERENT free providers (`Coach Kareem` vs `Referee Tarek`) both requesting `Pitch 1` (and a second race with overlapping `[Pitch 1, Match Kit A]` vs `[Pitch 2, Match Kit A]`). Assert exactly one `201`, one `409 booking_conflict`, 1 `Appointment`, exact `AppointmentResource` rows (zero orphans), 1 `appointment.created` event, and 1 notification.
  - **Exit Check 2 (Resource deactivation/archive vs reservation race)**: Race `POST /v1/resources/{pitch1}/deactivate` against `POST /v1/appointments` requesting `Pitch 1`. Assert deterministic serialization with zero active appointment created after deactivation commits.
  - **Exit Check 3 (Bearer credential revocation vs resource reservation race)**: Race revoking `appointments:write` credential against Bearer resource reservation. Assert clean serialization and zero post-revocation commits.
  - **Exit Check 4 (End-to-end Venue Workflow across Session + Bearer API + Webhook Outbox)**: Register `Cairo Sports Club`, `Pitch 1`, `Pitch 2`, `Match Kit A`, `Coach Kareem`, `Referee Tarek` -> check availability -> reserve `Pitch 1` + `Match Kit A` via Session -> verify competing Bearer API booking with `Referee Tarek` + `[Pitch 2, Match Kit A]` fails with `409` and zero partial state -> book `Referee Tarek` + `[Pitch 2]` via Bearer API -> reschedule `Pitch 1` booking cleanly -> cancel `Pitch 1` booking -> rebook `Pitch 1` -> verify all committed PII-free events in outbox match API state.
  - **Completion check**: Real PostgreSQL test run on `apps/booking/tests/test_p7_exit_check.py` passes with 0 failures.

- [ ] **T010** Run full backend verification gate (depends on T007, T008, T009):
  - Run `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`, `manage.py makemigrations --check --dry-run`, OpenAPI/staging/policy pytest suite, and real PostgreSQL full booking/catalog/workspaces test suite.

---

## Phase 5 — User Story 4: Bilingual AR/EN RTL/LTR Venue Booking & Calendar UI (Frontend Track — Parallel with Backend)

**Goal**: Integrate optional exclusive resource selection into availability, booking, rescheduling, and calendar views with full EN/AR RTL/LTR support and Playwright E2E venue workflow coverage.

- [ ] **T011 [P] [US4]** Extend frontend booking API clients and bilingual messages in `frontend/src/workspaces/appointmentAvailabilityApi.ts`, `frontend/src/workspaces/appointmentReservationApi.ts`, `frontend/src/workspaces/appointmentDecisionsApi.ts`, `frontend/src/workspaces/appointmentCalendarApi.ts`, and `frontend/src/i18n/messages.ts`:
  - In `appointmentAvailabilityApi.ts`: add optional `resource_ids?: string[]` to `AppointmentAvailability` and optional `resourceIds: string[] = []` arg to `appointmentAvailability` (appending `resource_ids` comma-separated query param only when non-empty).
  - In `appointmentReservationApi.ts`: add optional `resource_ids?: string[]` to `ReservationIntent` and `RecordedAppointment`; include `resource_ids` in JSON body only when non-empty; validate returned `resource_ids` when present.
  - In `appointmentDecisionsApi.ts`: add optional `resource_ids?: string[]` to `AppointmentItem`, optional `resourceId?: string` to `listAppointments`, and optional `resourceIds?: string[]` to `rescheduleAppointment`.
  - In `appointmentCalendarApi.ts`: add `CalendarResourceSummary`, optional `resource_ids?: string[]` and `resources?: CalendarResourceSummary[]` to `AppointmentCalendarItem`, and optional `resourceId?: string` to `CalendarQuery`.
  - In `frontend/src/i18n/messages.ts`: add complete EN/AR strings for optional resource selection during availability/booking, resource conflict recovery messaging, reschedule attached-resource indicator, and calendar resource filter/badges.
  - **Completion check**: `cd frontend && npm run typecheck` passes.

- [ ] **T012 [P] [US4]** Integrate optional resource selection and conflict recovery in `frontend/src/workspaces/WorkspaceAppointmentAvailability.tsx` and `frontend/src/workspaces/WorkspaceAppointmentBooking.tsx` (depends on T011):
  - In `WorkspaceAppointmentAvailability.tsx`: when an offering is selected, defensively load active resources for `selected.location_id` via `listResources` (silently hiding selector on `403 entitlement_required` or `transport_error` — never dispatching authority-loss on entitlement/transport errors!). Render an accessible bilingual checkbox group of active location resources, reset stale results when resource selection changes, pass `selectedResourceIds` to `appointmentAvailability` and `WorkspaceAppointmentBooking`, and display localized conflict alert mentioning time or selected resource.
  - In `WorkspaceAppointmentBooking.tsx`: accept optional `resourceIds?: string[]` and `resourceLabels?: string[]`, pass `resource_ids` to `reserveAppointment` when non-empty, reset `intentKey` when `resourceIds` changes, and show selected resources in the booking confirmation summary.
  - **Completion check**: `cd frontend && npm run typecheck && npm run lint` passes.

- [ ] **T013 [US4]** Integrate resource awareness into rescheduling and calendar views in `frontend/src/workspaces/WorkspaceAppointmentReschedule.tsx` and `frontend/src/workspaces/WorkspaceAppointmentCalendar.tsx` (depends on T011):
  - In `WorkspaceAppointmentReschedule.tsx`: pass `item.resource_ids ?? []` into `appointmentAvailability(...)` when checking new times, and display a compact localized badge when attached resources will move with the rescheduled appointment.
  - In `WorkspaceAppointmentCalendar.tsx`: render localized resource badges (`name` + `code`) on each calendar entry with `resources` (or fallback count for `resource_ids`), and defensively load active workspace resources to provide an optional `resource_id` filter select (hidden if unavailable or empty).
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` passes.

- [ ] **T014 [US4]** Add bilingual Playwright E2E venue workflow suite in `frontend/tests/workspace-resource-reservations.spec.ts` (depends on T012, T013):
  - Cover EN (LTR desktop) and AR (RTL, 320px mobile with zero horizontal overflow + desktop):
    1. Venue workflow: select `Cairo Sports Club` offering -> select `Pitch 1` & `Match Kit A` -> verify `GET /v1/appointment_availability` sends `resource_ids` -> reserve slot -> verify `POST /v1/appointments` sends `resource_ids` -> verify calendar displays localized resource badges and filters by `Pitch 1`.
    2. Conflicting resource: select `Referee Tarek` + `Pitch 1` -> mock `409 booking_conflict` -> verify localized conflict banner appears with zero partial booking -> switch to `Pitch 2` and succeed.
    3. Reschedule: click Reschedule on a resource-bound appointment -> verify availability check includes `resource_ids` -> handle `409` preserving original slot -> succeed on free slot.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes with **0 failed** across the entire Playwright suite.
