# Implementation Plan: Reserve Rooms, Courts or Equipment with Required Providers (P7.02)

**Branch**: `feat/exclusive-resources`  
**Milestone**: P7.02 (completes Phase 7 + **P7 Exit Check**)  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md) · **Contracts**: [contracts/exclusive-resource-reservations.md](contracts/exclusive-resource-reservations.md) · **Tasks**: [tasks.md](tasks.md)

## Technical Context

- **Backend**: Python 3.12, Django, PostgreSQL, Redis, Celery
- **Frontend**: React 19, TypeScript, Vite, Playwright E2E (EN/AR, LTR/RTL)
- **Architectural style**: Modora Modular Monolith with strict layered DDD (`domain/` pure Python, `application/` use cases & transactions & scoped selectors, `api/` thin HTTP transport, `models.py`/`migrations/` persistence).
- **Zero unresolved ambiguities**: Every model, index, domain validator, interval coalescing algorithm, entitlement rule, scope check, lock order, endpoint extension, event payload, OpenAPI schema update, and file owner is locked across this plan, [data-model.md](data-model.md), and [contracts/exclusive-resource-reservations.md](contracts/exclusive-resource-reservations.md).

## Architectural & Security Guardrails

- **Strict DDD boundaries (zero violations)**:
  - `apps/booking/domain/resources.py` imports ONLY Python stdlib (`heapq`, `uuid`).
  - `apps/booking/models.py`, `apps/booking/application/*`, and `apps/booking/api/*` NEVER import `apps.catalog.models.BookableResource`. All resource lookups cross the `booking -> catalog` boundary strictly via `apps/catalog/application/resources.py` (`get_active_resources_for_booking`, `get_resources_by_ids`) returning immutable `BookableResourceInfo` DTOs.
  - `apps/booking/api/*` NEVER imports `domain/` or ORM `models` directly (re-export any needed validation helpers from `apps/booking/application/`).
- **Authority before entitlement**: Actor auth + RBAC + scope checks ALWAYS precede `require_module_access(workspace_id, APPOINTMENT_BOOKING)` and `require_module_access(workspace_id, RESOURCE_MANAGEMENT)`.
- **Backward compatibility**:
  - Omitting `resource_ids` (or passing `[]`) requires ONLY `appointment_booking` entitlement (preserving 100% of P4–P6 workspaces and tests).
  - Existing `test_calendar.py` query budget (`len(small_ctx) == len(large_ctx)` and `<= 6` queries) is strictly preserved via `.prefetch_related("resource_links")` + conditional batched `get_resources_by_ids` (0 extra queries when no appointments on the page have resources; 1 batched query when present -> `<= 6` total).
  - Public booking endpoints do NOT expose internal `BookableResource` IDs unauthenticated.

---

## Backend Layered Design (`apps/catalog`, `apps/booking`, `modora`, `tests`)

### 1. Catalog Batched Read Selector (`apps/catalog/`)

- **`apps/catalog/application/resources.py`**:
  - Add `get_resources_by_ids(workspace_id: UUID, resource_ids: Sequence[UUID]) -> dict[UUID, BookableResourceInfo]` returning a mapping of `id -> BookableResourceInfo` for all matching workspace resources (any status: `active`, `inactive`, `archived`) in a single query (`if not resource_ids: return {}`).

### 2. Booking Pure Domain Layer (`apps/booking/domain/`)

- **`apps/booking/domain/resources.py` (new, pure Python)**:
  - Constant `MAX_APPOINTMENT_RESOURCES = 10`.
  - `validate_resource_id_list(raw) -> tuple[UUID, ...]`: validates a JSON array of `0..10` distinct canonical lowercase UUID strings, returning a deterministically sorted `tuple[UUID, ...]` (sorted by `str(uid)`), or raises `ValueError("resource_ids")`.
  - `parse_resource_ids_query(raw: str | None) -> tuple[UUID, ...]`: parses optional comma-separated `resource_ids` query param (`1..10` distinct canonical lowercase UUIDs, rejecting empty string, empty segments, duplicates, or `> 10` IDs), returning sorted `tuple[UUID, ...]`, or raises `ValueError("resource_ids")`.
  - `merge_occupied_intervals(*streams)`: merges and coalesces arbitrary start-ordered half-open `(start, end)` iterables into strictly disjoint, monotonically sorted `(start, end)` tuples using `heapq.merge`.

### 3. Booking Persistence (`apps/booking/models.py` & Migration)

- **`apps/booking/models.py`** + **`apps/booking/migrations/0010_appointment_resources.py`**:
  - Add `AppointmentResource(id, workspace, appointment, resource_id)` with `UniqueConstraint(fields=("appointment", "resource_id"), name="booking_appt_res_unique")` and `Index(fields=("workspace", "resource_id", "appointment"), name="booking_appt_res_ws_res_idx")`.
  - Add `Index(fields=("workspace", "occupied_start", "id"), name="booking_appt_ws_occ_idx")` to `Appointment.Meta.indexes`.

### 4. Booking Application Layer (`apps/booking/application/`)

- **`apps/booking/application/availability.py`**:
  - Extend `AvailabilityQuery` with `resource_ids: tuple[UUID, ...] = ()`.
  - Add helper `validate_booking_resources(workspace_id, location_id, resource_ids, *, auth_scope=WORKSPACE_WIDE_SCOPE, missing_error=BookingNotFound)`:
    - If `not resource_ids`: return `()`.
    - Fetch `resources = get_active_resources_for_booking(workspace_id, location_id, resource_ids)`.
    - If `len(resources) != len(resource_ids)`: raise `missing_error`.
    - If any `not scope_allows_target(auth_scope, branch_id=res.branch_id, department_id=res.department_id)`: raise `missing_error`.
    - Return `resources`.
  - Add `occupied_resource_intervals(workspace_id, resource_ids, start, end, now, *, exclude_appointment_id=None)` querying active/pending-within-deadline `Appointment`s linked to `resource_ids`.
  - Update `_available_candidates`, `appointment_slots`, `available_slot_for_start`, and `availability_snapshot` to accept `resource_ids: tuple[UUID, ...] = ()`. When `resource_ids` is non-empty, merge `occupied_appointment_intervals` and `occupied_resource_intervals` via `merge_occupied_intervals` (closing both iterators in a `finally:` block!).
  - Include `"resource_ids": [str(uid) for uid in resource_ids]` in `availability_snapshot`.
  - In `AvailabilityService.availability`: if `query.resource_ids` is non-empty, call `require_module_access(workspace_id, RESOURCE_MANAGEMENT)` (after `self._authorize`) and `validate_booking_resources(workspace_id, offering.location_id, query.resource_ids, auth_scope=scope)`.
  - Re-export `parse_resource_ids_query` and `validate_resource_id_list` from `application/` so `api/` never imports `domain/` directly!
- **`apps/booking/application/reservations.py`**:
  - Extend `ReservationCommand` with `resource_ids: tuple[UUID, ...] = ()`.
  - Update `appointment_snapshot(appointment, *, resource_ids=None)` to include `"resource_ids": [str(uid) for uid in sorted_ids]` (reading from `resource_ids` arg if provided, else prefetched `resource_links` cache, else `values_list`).
  - Update `reservation_slot(..., resource_ids=())` to pass `resource_ids` through to `available_slot_for_start`.
  - Update `_reserve_confirmed`:
    - If `command.resource_ids`: validate via `validate_booking_resources(workspace_id, offering.location_id, command.resource_ids, auth_scope=scope)`.
    - Compute `slot = reservation_slot(workspace_id, offering, starts_at, now, resource_ids=command.resource_ids)`.
    - Create `Appointment`, then if `command.resource_ids`: `AppointmentResource.objects.bulk_create([AppointmentResource(workspace_id=workspace_id, appointment=appointment, resource_id=rid) for rid in command.resource_ids])`.
    - Pass `resource_ids=command.resource_ids` to `record_appointment_created` and `appointment_snapshot`.
  - Update `record_appointment_created` to include `"resource_ids": snapshot["resource_ids"]` in `event.data`.
  - Update `ReservationService.create`:
    - Include `"resource_ids": [str(uid) for uid in command.resource_ids]` in idempotency `payload` when `command.resource_ids` is non-empty.
    - Under lock, after `require_module_access(workspace_id, APPOINTMENT_BOOKING)`, if `command.resource_ids`: call `require_module_access(workspace_id, RESOURCE_MANAGEMENT)`.
  - Update `ReservationService.detail`: `.select_related("location").prefetch_related("resource_links")`.
- **`apps/booking/application/rescheduling.py`**:
  - Update `_apply_reschedule(..., resource_ids=None, auth_scope=WORKSPACE_WIDE_SCOPE)`:
    - Fetch `existing_resource_ids = tuple(sorted(appointment.resource_links.values_list("resource_id", flat=True), key=str))`.
    - Determine `target_resource_ids = existing_resource_ids if resource_ids is None else resource_ids`.
    - If `target_resource_ids`:
      - Call `require_module_access(workspace_id, RESOURCE_MANAGEMENT)` (when `public=True`, catch `EntitlementRequired` and raise `BookingNotFound` to match `_visible_booking_policy`; when `public=False`, let `EntitlementRequired` propagate as `403 entitlement_required`).
      - Validate `target_resource_ids`: if `resource_ids is None` (retaining existing attached resources), call `validate_booking_resources(workspace_id, appointment.location_id, target_resource_ids, auth_scope=WORKSPACE_WIDE_SCOPE, missing_error=BookingConflict)` so an inactive/archived retained resource fails with `409 booking_conflict`; if `resource_ids is not None` (caller explicitly specified new resources), call `validate_booking_resources(workspace_id, appointment.location_id, target_resource_ids, auth_scope=auth_scope, missing_error=BookingNotFound)`.
    - Compute `slot = reservation_slot(workspace_id, offering, new_starts_at, now, exclude_appointment_id=appointment.pk, resource_ids=target_resource_ids)`.
    - If `resource_ids is not None` and `target_resource_ids != existing_resource_ids`: delete removed links and `bulk_create` added links inside the same transaction!
    - Include `"previous_resource_ids": [str(u) for u in existing_resource_ids]` and `"resource_ids": [str(u) for u in target_resource_ids]` in `_record_rescheduled_event`.
    - Return `appointment_snapshot(appointment, resource_ids=target_resource_ids)` for private callers (and `_public_snapshot(appointment)` unchanged for public callers!).
  - Update `RescheduleService.reschedule` to accept optional `resource_ids: tuple[UUID, ...] | None = None` and include canonical `resource_ids` in idempotency payload when explicitly provided.
- **`apps/booking/application/calendar.py`, `decisions.py`, `cancellations.py`, `outcomes.py`**:
  - In `apply_appointment_filters`: add optional `resource_id=None` filter (`queryset = queryset.filter(resource_links__resource_id=resource_id)`).
  - In `DecisionService.list_appointments` and `CalendarService.calendar`:
    - Accept `resource_id=None`; when `resource_id is not None`, call `require_module_access(workspace_id, RESOURCE_MANAGEMENT)` after `APPOINTMENT_BOOKING`.
    - Add `.prefetch_related("resource_links")` to the queryset!
  - In `CalendarService.calendar`:
    - Collect `all_rids = sorted({link.resource_id for row in rows for link in row.resource_links.all()}, key=str)`.
    - Call `resource_map = get_resources_by_ids(workspace_id, all_rids) if all_rids else {}` (0 queries when empty, 1 batched query when non-empty!).
    - In `_calendar_item(row, resource_map)`: include `"resources": [{"id": str(info.id), "code": info.code, "resource_type": info.resource_type, "name": dict(info.name)} for rid in row_rids if (info := resource_map.get(rid)) is not None]` alongside `resource_ids`.
  - In `DecisionService._record_decision_event`, `CancellationService._record_cancelled_event`, `OutcomeService._record_outcome_event`: include `"resource_ids": snapshot["resource_ids"]` in `event.data`.

### 5. Booking API Views & OpenAPI (`apps/booking/api/`, `modora/api/openapi.py`)

- **`apps/booking/api/availability_views.py`**:
  - Allow optional `resource_ids` query param in `_parse_availability`, validated via application-re-exported `parse_resource_ids_query`.
- **`apps/booking/api/reservation_views.py`**:
  - In `_parse_reservation_body`: accept optional `"resource_ids"` validated via application-re-exported `validate_resource_id_list`.
  - In `_parse_reschedule_body`: accept optional `"resource_ids"` validated via `validate_resource_id_list`, returning `(starts_at, resource_ids)`.
  - In `_parse_list_query`: accept optional `"resource_id"` UUID filter (for both `GET /v1/appointments` and `GET /v1/appointment_calendar`).
  - Update `_reservation_problem` `"booking_conflict"` bilingual detail to mention time or selected resource.
- **`modora/api/openapi.py`** & **`tests/test_openapi_contract.py`**:
  - Add `CalendarResourceSummary` schema and extend `Appointment`, `AppointmentCreateRequest`, `AppointmentRescheduleRequest`, `AppointmentAvailability`, `AppointmentCalendarItem`, and query parameters (`resource_ids` on `/v1/appointment_availability`, `resource_id` on `/v1/appointments` and `/v1/appointment_calendar`). Keep `95` paths / `126` operations and assert the new schema properties in `tests/test_openapi_contract.py`.

---

## Frontend Layered Design (`frontend/src/` + `frontend/tests/`)

- **`frontend/src/workspaces/appointmentAvailabilityApi.ts`**:
  - Add optional `resource_ids?: string[]` to `AppointmentAvailability`.
  - Add optional `resourceIds: string[] = []` parameter to `appointmentAvailability(...)`, appending `resource_ids` comma-separated query param only when `resourceIds.length > 0`.
- **`frontend/src/workspaces/appointmentReservationApi.ts`**:
  - Add optional `resource_ids?: string[]` to `ReservationIntent` and `RecordedAppointment`.
  - Include `resource_ids` in JSON body only when non-empty; validate returned `resource_ids` when present.
- **`frontend/src/workspaces/appointmentDecisionsApi.ts`**:
  - Add optional `resource_ids?: string[]` to `AppointmentItem` and optional `resourceId?: string` to `listAppointments`.
  - Extend `rescheduleAppointment` with optional `resourceIds?: string[]` parameter (sent in JSON body only when explicitly defined).
- **`frontend/src/workspaces/appointmentCalendarApi.ts`**:
  - Add `CalendarResourceSummary`, optional `resource_ids?: string[]` & `resources?: CalendarResourceSummary[]` to `AppointmentCalendarItem`, and optional `resourceId?: string` to `CalendarQuery`.
- **`frontend/src/workspaces/WorkspaceAppointmentAvailability.tsx`** & **`WorkspaceAppointmentBooking.tsx`**:
  - When an offering is selected, defensively load active resources for `selected.location_id` via `listResources` (ignoring `403 entitlement_required` or `transport_error` cleanly so non-entitled workspaces and existing Playwright tests stay 100% unaffected!).
  - Render an accessible bilingual multi-select checkbox group for available location resources; pass `selectedResourceIds` to `appointmentAvailability` and `WorkspaceAppointmentBooking`.
  - In `WorkspaceAppointmentBooking.tsx`: submit `resource_ids` when non-empty, reset `intentKey` when `resourceIds` changes, display selected resources in the summary, and surface clear bilingual conflict recovery messaging on `409 booking_conflict`.
- **`frontend/src/workspaces/WorkspaceAppointmentReschedule.tsx`**:
  - Pass `item.resource_ids ?? []` into `appointmentAvailability` when checking new times so slots reflect attached resource availability, and display a compact localized badge when attached resources move with the appointment.
- **`frontend/src/workspaces/WorkspaceAppointmentCalendar.tsx`**:
  - Render localized resource badges (`name` + `code`) on calendar items when `resources` (or `resource_ids`) is non-empty.
  - Defensively load active workspace resources to offer an optional `resource_id` filter dropdown (hidden when unavailable or empty).
- **`frontend/src/i18n/messages.ts`**:
  - Add bilingual EN/AR strings for resource selection during booking, resource conflict notice, reschedule attached-resource hint, and calendar resource filter/badges.
- **`frontend/tests/workspace-resource-reservations.spec.ts` (new)**:
  - Bilingual Playwright E2E venue workflow test in EN (LTR desktop) and AR (RTL 320px mobile + desktop):
    1. Owner selects venue offering (`Cairo Sports Club`), picks `Pitch 1` + `Match Kit A`, checks availability with `resource_ids`, reserves slot, verifies confirmation & calendar resource badges + resource filter.
    2. Competing reservation for `Referee Tarek` + `Pitch 1` returns `409 booking_conflict` -> localized conflict alert shown with zero partial booking; switching to `Pitch 2` succeeds.
    3. Rescheduling a resource-bound booking queries availability with `resource_ids`, recovers cleanly from `409`, and succeeds on a free slot.
    4. Arabic RTL at 320px mobile width renders with zero horizontal overflow.

---

## Disjoint Parallel File Ownership Map (Zero Overlap)

### Backend Track (`backend-impl`)
- `apps/catalog/application/resources.py`
- `apps/booking/domain/resources.py` *(new)*
- `apps/booking/models.py`
- `apps/booking/migrations/0010_appointment_resources.py` *(new)*
- `apps/booking/application/availability.py`
- `apps/booking/application/reservations.py`
- `apps/booking/application/rescheduling.py`
- `apps/booking/application/calendar.py`
- `apps/booking/application/decisions.py`
- `apps/booking/application/cancellations.py`
- `apps/booking/application/outcomes.py`
- `apps/booking/api/availability_views.py`
- `apps/booking/api/reservation_views.py`
- `modora/api/openapi.py`
- `tests/test_openapi_contract.py`
- `apps/booking/tests/test_reservations.py`
- `apps/booking/tests/test_resource_reservation_policy.py` *(new)*
- `apps/booking/tests/test_resource_reservations.py` *(new)*
- `apps/booking/tests/test_p7_exit_check.py` *(new)*

### Frontend Track (`frontend-impl`)
- `frontend/src/workspaces/appointmentAvailabilityApi.ts`
- `frontend/src/workspaces/appointmentReservationApi.ts`
- `frontend/src/workspaces/appointmentDecisionsApi.ts`
- `frontend/src/workspaces/appointmentCalendarApi.ts`
- `frontend/src/workspaces/WorkspaceAppointmentAvailability.tsx`
- `frontend/src/workspaces/WorkspaceAppointmentBooking.tsx`
- `frontend/src/workspaces/WorkspaceAppointmentReschedule.tsx`
- `frontend/src/workspaces/WorkspaceAppointmentCalendar.tsx`
- `frontend/src/i18n/messages.ts`
- `frontend/tests/workspace-resource-reservations.spec.ts` *(new)*

---

## Verification Commands

1. **Migrations & Model Drift**:
   - `uv run python manage.py makemigrations --check --dry-run`
2. **Targeted P7.02 & P7 Exit Check Backend Tests (Real PostgreSQL + Redis)**:
   - `uv run pytest -p no:cacheprovider apps/booking/tests/test_resource_reservation_policy.py tests/test_openapi_contract.py tests/test_staging_contract.py`
   - Real PostgreSQL test runner across `apps/booking/tests/test_resource_reservations.py`, `apps/booking/tests/test_p7_exit_check.py`, `apps/booking/tests/test_availability.py`, `apps/booking/tests/test_reservations.py`, `apps/booking/tests/test_rescheduling.py`, `apps/booking/tests/test_cancellations.py`, `apps/booking/tests/test_decisions.py`, `apps/booking/tests/test_calendar.py`, `apps/booking/tests/test_outcomes.py`
3. **Lint, Format & Secret Scan**:
   - `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`
4. **Frontend Quality & Full Playwright E2E Gate**:
   - `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e`
