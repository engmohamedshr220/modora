# Implementation Plan: Coordinate Schedules Across Authorized Locations (P6.03 & P6 Exit Check)

**Branch**: `feat/teams-and-locations`  
**Milestone**: P6.03 (+ P6 Exit Check)  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md) · **Contracts**: [contracts/schedule-coordination.md](contracts/schedule-coordination.md) · **Tasks**: [tasks.md](tasks.md)

## Technical Context

- **Backend**: Python 3.12, Django, PostgreSQL, Redis, Celery
- **Frontend**: React 19, TypeScript, Vite, Playwright E2E (EN/AR, LTR/RTL)
- **Architectural style**: Modora Modular Monolith with strict layered DDD (`domain/` pure Python, `application/` use cases & transactions & scoped selectors, `infrastructure/` PostgreSQL lock adapters, `api/` thin HTTP transport, `bootstrap.py` wiring, `models.py`/`migrations/` persistence).
- **Zero unresolved ambiguities**: Provider linkage, shared-provider locking, opaque busy-block projection, coordinated schedule API, OpenAPI 3.1.0 delta (`89 -> 90` paths, `118 -> 119` ops), P6 Exit Check test scenarios, and disjoint Backend/Frontend file ownership are completely specified.

## Architectural & Security Guardrails

- **Strict DDD imports (zero violations)**:
  - `apps/booking/domain/coordination.py` imports ONLY Python stdlib (zero Django/DRF/Celery/Redis).
  - `apps/booking/api/` NEVER imports `domain/`, ORM `models`, or `infrastructure/`.
  - `apps/*/application/` NEVER imports `infrastructure/` (inject `PostgresLocks` via `apps/booking/bootstrap.py`).
  - Cross-module calls use public application interfaces only:
    - `apps/catalog/application/providers.py` calls `apps/workspaces/application/permissions.py:membership_account_id`.
    - `apps/booking/application/` calls `apps/catalog/application/providers.py:shared_provider_context` and `apps/catalog/application/schedule_exceptions.py:batch_provider_schedule_days` (or per-location batched helper in `catalog`).
  - Zero cross-app ORM ForeignKeys (`catalog.Provider.linked_account_id` is a nullable UUIDField).
- **Deadlock-free cross-tenant serialization**:
  - Lock acquisition is strictly acyclic: `auth_user` -> `Workspace` -> `Membership` -> `IdempotencyRecord` -> `pg_advisory_xact_lock(shared_provider_lock_id(linked_account_id))`.
  - No second `Workspace` or `auth_user` lock is ever acquired while holding the shared-provider advisory lock.
- **Zero cross-tenant & out-of-scope leakage**:
  - `occupied_appointment_intervals` selects ONLY `(occupied_start, occupied_end)` across shared provider IDs.
  - `opaque_busy_intervals` exposes ONLY `{occupied_start, occupied_end, reason: "unavailable"}` — identical for unauthorized same-workspace branches and external workspaces.
  - `409 booking_conflict` responses are byte-for-byte identical (ignoring `request_id`) regardless of whether the conflict originated in the same location, an unauthorized branch, or another tenant workspace.

---

## Backend Layered Design (`apps/workspaces`, `apps/catalog`, `apps/booking`, `apps/identity`, `modora`)

### 1. Domain Layer (`apps/booking/domain/coordination.py`)

- **`apps/booking/domain/coordination.py` (new, pure Python)**:
  - Constant `MAX_COORDINATION_DAYS = 7`.
  - `validate_coordination_range(start_date: date, end_date: date) -> tuple[date, date]` (validates years 0002–9998, `start_date <= end_date`, `(end_date - start_date).days < MAX_COORDINATION_DAYS`).
  - `merge_half_open_intervals(intervals: Iterable[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]` (sorts and merges overlapping or adjacent `[start, end)` intervals deterministically).
  - `local_day_utc_windows(local_date: date, effective_hours: list[dict], time_zone: str) -> list[tuple[datetime, datetime]]` (converts each `{"start": "HH:MM", "end": "HH:MM"}` local window in `ZoneInfo(time_zone)` to UTC half-open `[start, end)`).
  - `intervals_overlap(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool` (`a_start < b_end and b_start < a_end`).
  - `day_has_conflict(day_windows: list[tuple[datetime, datetime]], external_intervals: list[tuple[datetime, datetime]]) -> bool`.

### 2. Persistence & Migrations

- **`apps/catalog/models.py`** + **`apps/catalog/migrations/0008_provider_linked_account.py`**:
  - Add nullable `linked_account_id = models.UUIDField(null=True, blank=True)` on `Provider`, `catalog_prov_linked_requires_member` check constraint, and partial index `catalog_prov_linked_acct_idx`.
  - Include `RunPython` forward backfill populating `linked_account_id` from `workspaces.Membership.user_id` for any existing `Provider` with non-null `membership_id`.
- **`apps/booking/models.py`** + **`apps/booking/migrations/0009_appointment_provider_occupancy_index.py`**:
  - Add composite index `booking_appt_prov_occ_idx` on `Appointment(provider, occupied_start)`.

### 3. Shared-Provider Linkage, Occupancy & Atomic Locking

- **`apps/workspaces/application/permissions.py`**:
  - Add `membership_account_id(workspace_id, membership_id) -> UUID | None`: returns `Membership.objects.filter(pk=membership_id, workspace_id=workspace_id, status="active").values_list("user_id", flat=True).first()`. Export in `__all__`.
- **`apps/catalog/application/providers.py`**:
  - In `_create_provider_record` and `_update_provider_record`: resolve `linked_account_id = membership_account_id(workspace_id, membership_id)` when `membership_id is not None` (raising `ProviderValidation([("membership_id", "invalid")])` if `None`), and clear `linked_account_id = None` when `membership_id` is cleared. Persist `linked_account_id` on `Provider`. Never add `linked_account_id` to `provider_body` or events!
  - Add public helper `shared_provider_context(workspace_id, provider_id) -> tuple[UUID | None, tuple[UUID, ...]]`:
    - Fetches `linked_account_id` for `(workspace_id, provider_id)`.
    - If `None`: returns `(None, (provider_id,))`.
    - Else: queries `Provider.objects.filter(linked_account_id=linked_account_id, is_active=True).values_list("id", flat=True)`, includes `provider_id`, returns `(linked_account_id, tuple(sorted(ids)))`.
- **`apps/catalog/application/schedule_exceptions.py`**:
  - Add batched helper `authorized_provider_location_schedules(workspace_id, provider_id, start_date, end_date, *, scope, location_id=None)`:
    - Performs bounded O(1) queries (1 query for provider, 1 query for active assigned locations matching `scope_location_filter(scope)` + optional `location_id`, 1 query for `ProviderSchedule`, 1 query for `ScheduleException` across all authorized locations in `[start_date, end_date]`).
    - Returns `(provider_summary, location_schedule_entries)` or `None` if provider missing / zero authorized locations for scoped actor / requested `location_id` not authorized.
- **`apps/catalog/infrastructure/locks.py`**:
  - Add `shared_provider_lock_id(account_id) -> int` and `PostgresLocks.lock_shared_provider(self, account_id) -> None` executing `SELECT pg_advisory_xact_lock(%s)`.
- **`apps/booking/application/availability.py`**:
  - Update `occupied_appointment_intervals(workspace_id, provider_id, start, end, now, *, exclude_appointment_id=None)`:
    - Calls `_, shared_ids = shared_provider_context(workspace_id, provider_id)`.
    - When `len(shared_ids) == 1`: uses existing single-workspace `(workspace_id, provider_id)` filter (zero overhead for unlinked solo providers).
    - When `len(shared_ids) > 1`: filters `provider_id__in=shared_ids` (selecting ONLY `(occupied_start, occupied_end)` — zero other-tenant fields!).
- **`apps/booking/application/reservations.py`**, **`public_booking.py`**, **`rescheduling.py`**:
  - Inside the locked reservation/reschedule transaction (after `Workspace` / `Membership` / `IdempotencyRecord` lock, right BEFORE `reservation_slot(...)`):
    - Resolve `linked_account_id, _ = shared_provider_context(workspace_id, provider_id)`.
    - If `linked_account_id is not None`: call `locks.lock_shared_provider(linked_account_id)`.
  - Ensure `ReservationService.create`, `PublicBookingService.create`, `RescheduleService.reschedule`, and `PublicRescheduleService.reschedule` ALL pass `self.locks` into their inner `_reserve*` / `_apply_reschedule` helpers!

### 4. Coordinated Multi-Location Schedule Service & HTTP Endpoint

- **`apps/booking/application/coordination.py` (new)**:
  - Re-export `CoordinationValidation`, `ScheduleCoordinationQuery(provider_id, start_date, end_date, location_id=None)`.
  - **`ScheduleCoordinationService(authority)`**:
    - `read(actor, workspace_id, query)`:
      1. Validate date range via `validate_coordination_range(query.start_date, query.end_date)`.
      2. Authorize via `_, _, scope = self.authority.authorize_scoped(actor, workspace_id, READ_APPOINTMENTS)` + `require_module_access(workspace_id, APPOINTMENT_BOOKING)`.
      3. Fetch `(provider_summary, location_entries)` via `authorized_provider_location_schedules(workspace_id, query.provider_id, query.start_date, query.end_date, scope=scope, location_id=query.location_id)` -> raise `BookingNotFound` if `None`.
      4. Compute union UTC envelope across all authorized locations' time zones (`[min_utc_start - 1d, max_utc_end + 1d]`; if `location_entries` is empty for an owner/workspace-wide caller, use UTC `[start_date 00:00Z, end_date+1 00:00Z)`).
      5. Fetch authorized appointments in ONE query (`Appointment.objects.filter(active_status_q, workspace_id=workspace_id, provider_id=query.provider_id, location_id__in=authorized_loc_ids, occupied_start__lt=env_end, occupied_end__gt=env_start).order_by("starts_at", "id")`).
      6. Fetch ALL shared-provider occupied intervals in ONE query (`Appointment.objects.filter(active_status_q, provider_id__in=shared_ids, occupied_start__lt=env_end, occupied_end__gt=env_start).exclude(pk__in=authorized_appt_ids).values_list("occupied_start", "occupied_end")`) — strictly excluding already-visible authorized appointments and selecting ONLY `(occupied_start, occupied_end)`!
      7. Merge opaque intervals with `merge_half_open_intervals` -> `[{"occupied_start": ..., "occupied_end": ..., "reason": "unavailable"}, ...]`.
      8. For each authorized location and day, compute `has_conflict` against `opaque_intervals + other_authorized_location_appointments`.
      9. Return exact JSON dict matching [contracts/schedule-coordination.md](contracts/schedule-coordination.md).
- **`apps/booking/bootstrap.py`**:
  - Add `schedule_coordination_service()`.
- **`apps/booking/api/coordination_views.py` (new)** & **`apps/booking/api/urls.py`**:
  - Thin HTTP view `schedule_coordination_endpoint` (`GET /v1/schedule_coordination`) reusing `_resolve_actor(..., allowed_methods=("GET",), required_scope="appointments:read")`, empty-body check, strict allow-listed query parsing, `Cache-Control: no-store`, and Problem Details error mapping.
- **`apps/identity/api/session_transport.py`**, **`modora/api/openapi.py`**, **`deploy/staging/nginx.conf`**, **`tests/test_openapi_contract.py`**, **`tests/test_staging_contract.py`**:
  - Add `"/v1/schedule_coordination"` to `is_catalog_path` in `session_transport.py`.
  - Publish `ScheduleCoordination`, `CoordinatedLocation`, `CoordinatedDay`, `CoordinatedAppointment`, `OpaqueBusyInterval`, and `GET /v1/schedule_coordination` (`getScheduleCoordination`) in `modora/api/openapi.py` (`90` paths / `119` ops).
  - Add `schedule_coordination` to `deploy/staging/nginx.conf` and verify in `tests/test_staging_contract.py`.

---

## Frontend Layered Design (`frontend/src/` + `frontend/tests/`)

- **`frontend/src/workspaces/scheduleCoordinationApi.ts` (new)**:
  - Typed client `getScheduleCoordination(locale, workspaceId, params, signal)` returning `ScheduleCoordinationResponse` with defensive normalization and `ScheduleCoordinationError`.
- **`frontend/src/workspaces/WorkspaceScheduleCoordination.tsx` (new)**:
  - Bilingual EN/AR RTL/LTR panel for owners AND active staff (`receptionist`/`provider`):
    - Loads available providers defensively (from `/v1/providers` or `/v1/appointment_offerings`, tolerating empty/404 mocks).
    - Controls: provider select, `start_date` and `end_date` inputs (default today -> today+6, client validation for 1–7 days), optional location filter select, refresh/load button.
    - Displays per-authorized-location cards: localized name, IANA `time_zone` (`<bdi dir="ltr">`), daily effective hours (`HH:MM–HH:MM` in `<bdi dir="ltr">`), conflict badge when `has_conflict`, and authorized appointments in local time (`<bdi dir="ltr">`).
    - Displays dedicated "Unavailable commitments" / "التزامات غير متاحة" section rendering `opaque_busy_intervals` (`occupied_start`–`occupied_end` in `<bdi dir="ltr">`) with generic localized label and zero external details.
    - Dispatches `workspace-authority-lost` on `401`/`404` for immediate concealment.
- **`frontend/src/workspaces/WorkspacePage.tsx`**:
  - Mount `<WorkspaceScheduleCoordination locale={locale} workspace={workspace.id} />` for owners AND active staff (`receptionist` / `provider`).
- **`frontend/src/i18n/messages.ts`**:
  - Add bilingual EN/AR `scheduleCoordinationMessages`.
- **`frontend/tests/workspace-schedule.spec.ts`** & **`frontend/tests/workspace-schedule-coordination.spec.ts` (new)**:
  - Add `case "/v1/schedule_coordination":` to `frontend/tests/workspace-schedule.spec.ts` mock router so existing schedule tests stay green.
  - Add Playwright E2E tests in `frontend/tests/workspace-schedule-coordination.spec.ts` covering EN (LTR desktop multi-location + multi-TZ + opaque busy block), AR (RTL 320px zero-overflow + desktop scoped receptionist), and authority-loss concealment (`404`).

---

## Disjoint Parallel File Ownership Map (Zero Overlap)

### Backend Track (Owner: Backend Implementer)
- `apps/workspaces/application/permissions.py`
- `apps/catalog/models.py`
- `apps/catalog/migrations/0008_provider_linked_account.py` *(new)*
- `apps/catalog/infrastructure/locks.py`
- `apps/catalog/application/providers.py`
- `apps/catalog/application/schedule_exceptions.py`
- `apps/booking/domain/coordination.py` *(new)*
- `apps/booking/models.py`
- `apps/booking/migrations/0009_appointment_provider_occupancy_index.py` *(new)*
- `apps/booking/application/availability.py`
- `apps/booking/application/reservations.py`
- `apps/booking/application/public_booking.py`
- `apps/booking/application/rescheduling.py`
- `apps/booking/application/coordination.py` *(new)*
- `apps/booking/bootstrap.py`
- `apps/booking/api/coordination_views.py` *(new)*
- `apps/booking/api/urls.py`
- `apps/identity/api/session_transport.py`
- `modora/api/openapi.py`
- `deploy/staging/nginx.conf`
- `apps/booking/tests/test_coordination_policy.py` *(new)*
- `apps/booking/tests/test_schedule_coordination.py` *(new)*
- `apps/booking/tests/test_p6_exit_check.py` *(new)*
- `tests/test_openapi_contract.py`
- `tests/test_staging_contract.py`

### Frontend Track (Owner: Frontend Implementer)
- `frontend/src/workspaces/scheduleCoordinationApi.ts` *(new)*
- `frontend/src/workspaces/WorkspaceScheduleCoordination.tsx` *(new)*
- `frontend/src/workspaces/WorkspacePage.tsx`
- `frontend/src/i18n/messages.ts`
- `frontend/tests/workspace-schedule.spec.ts`
- `frontend/tests/workspace-schedule-coordination.spec.ts` *(new)*

---

## Verification Commands

1. **Backend migrations & full PostgreSQL suite**:
   - `uv run python manage.py makemigrations --check --dry-run`
   - `bash scripts/verify-backend.sh`
2. **Targeted P6.03 & P6 Exit Check tests**:
   - `uv run pytest -p no:cacheprovider apps/booking/tests/test_coordination_policy.py apps/booking/tests/test_schedule_coordination.py apps/booking/tests/test_p6_exit_check.py tests/test_openapi_contract.py tests/test_staging_contract.py`
3. **Lint, format & secret scan**:
   - `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`
4. **Frontend full verification & E2E**:
   - `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e`
