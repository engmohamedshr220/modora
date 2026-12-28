# Tasks: Coordinate Schedules Across Authorized Locations (P6.03 & P6 Exit Check)

**Feature**: `051-multi-location-schedule-coordination`  
**Branch**: `feat/teams-and-locations`  
**Design references**: [spec.md](spec.md) · [data-model.md](data-model.md) · [contracts/schedule-coordination.md](contracts/schedule-coordination.md) · [plan.md](plan.md)

## Parallel Ownership Rules

- **Backend Implementer** owns ONLY files under `apps/`, `modora/`, `deploy/`, and `tests/` (`T001`–`T011`).
- **Frontend Implementer** owns ONLY files under `frontend/` (`T012`–`T015`).
- **Zero shared files** exist between Backend and Frontend tracks. Both tracks can run in parallel immediately because `GET /v1/schedule_coordination` and all schemas/errors are locked in [contracts/schedule-coordination.md](contracts/schedule-coordination.md).
- **Strict DDD Guardrails**:
  - `apps/booking/domain/coordination.py` MUST NOT import Django, DRF, Celery, or Redis.
  - `apps/booking/api/coordination_views.py` MUST NOT import `domain/`, ORM `models`, or `infrastructure/`.
  - `apps/*/application/` MUST NOT import `infrastructure/` directly (wire via `bootstrap.py`).
  - Zero cross-app ORM ForeignKeys (`catalog.Provider.linked_account_id` is a nullable UUIDField).

---

## Phase 1 — Pure Domain Logic, Persistence & Shared-Provider Linkage (Backend Track)

**Goal**: Implement pure coordination domain rules, `Provider.linked_account_id` + backfill migration, `Appointment` occupancy index, and transaction-scoped shared-provider advisory lock.

- [ ] **T001 [P]** Implement pure coordination domain rules in `apps/booking/domain/coordination.py`:
  - Pure Python only (stdlib `datetime`, `zoneinfo`, `typing`).
  - Define `MAX_COORDINATION_DAYS = 7`.
  - Implement `validate_coordination_range(start_date, end_date)`, `merge_half_open_intervals(intervals)`, `local_day_utc_windows(local_date, effective_hours, time_zone)`, `intervals_overlap(a_start, a_end, b_start, b_end)`, and `day_has_conflict(day_windows, external_intervals)`.
  - **Completion check**: `uv run python -c "import apps.booking.domain.coordination"` succeeds with zero Django imports.

- [ ] **T002 [P]** Add `Provider.linked_account_id` and `Appointment` provider-occupancy index with migrations in `apps/catalog/models.py`, `apps/catalog/migrations/0008_provider_linked_account.py`, `apps/booking/models.py`, and `apps/booking/migrations/0009_appointment_provider_occupancy_index.py`:
  - In `apps/catalog/models.py` + `0008_provider_linked_account.py` (depends on `("catalog", "0007_location_branch_department")` and `("workspaces", "0008_branches_departments_and_scopes")`): add `linked_account_id = models.UUIDField(null=True, blank=True)`, `RunPython` forward backfill from `workspaces.Membership.user_id` (reverse noop), check constraint `catalog_prov_linked_requires_member`, and partial index `catalog_prov_linked_acct_idx`.
  - In `apps/booking/models.py` + `0009_appointment_provider_occupancy_index.py` (depends on `("booking", "0008_appointment_notifications")`): add composite index `booking_appt_prov_occ_idx` on `("provider", "occupied_start")`.
  - **Completion check**: `uv run python manage.py makemigrations --check --dry-run` passes cleanly.

- [ ] **T003** Implement `membership_account_id`, `PostgresLocks.lock_shared_provider`, and `Provider` linkage sync in `apps/workspaces/application/permissions.py`, `apps/catalog/infrastructure/locks.py`, and `apps/catalog/application/providers.py` (depends on T002):
  - In `apps/workspaces/application/permissions.py`: add and export `membership_account_id(workspace_id, membership_id) -> UUID | None`.
  - In `apps/catalog/infrastructure/locks.py`: add `shared_provider_lock_id(account_id) -> int` (SHA-256 64-bit signed int of `modora:booking.shared_provider:<account_id>`) and `PostgresLocks.lock_shared_provider(self, account_id)` executing `SELECT pg_advisory_xact_lock(%s)`.
  - In `apps/catalog/application/providers.py`: resolve and persist `linked_account_id = membership_account_id(workspace_id, membership_id)` on create/update (clear to `None` when `membership_id` is cleared; never expose `linked_account_id` in `provider_body` or events); export public helper `shared_provider_context(workspace_id, provider_id) -> tuple[UUID | None, tuple[UUID, ...]]`.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/catalog/tests/test_providers.py` passes.

---

## Phase 2 — Cross-Tenant Conflict Prevention & Coordinated Schedule Service (Backend Track)

**Goal**: Prevent shared-provider double-booking across locations and workspaces atomically, and implement the bounded, N+1-free coordinated multi-location schedule read service.

- [ ] **T004 [US2]** Enforce cross-workspace shared-provider occupancy and deadlock-free locking in `apps/booking/application/availability.py`, `apps/booking/application/reservations.py`, `apps/booking/application/public_booking.py`, and `apps/booking/application/rescheduling.py` (depends on T003):
  - In `apps/booking/application/availability.py`: update `occupied_appointment_intervals` to resolve `_, shared_ids = shared_provider_context(workspace_id, provider_id)` and query `provider_id__in=shared_ids` when `len(shared_ids) > 1` (selecting ONLY `(occupied_start, occupied_end)`), keeping the exact single-workspace query for unlinked solo providers.
  - In `apps/booking/application/reservations.py`, `public_booking.py`, and `rescheduling.py`: inside each locked reservation/reschedule transaction (after `Workspace` / `Membership` / `IdempotencyRecord` lock, strictly BEFORE `reservation_slot(...)`), resolve `linked_account_id, _ = shared_provider_context(workspace_id, provider_id)` and call `locks.lock_shared_provider(linked_account_id)` when `linked_account_id is not None`.
  - Verify `409 booking_conflict` responses remain completely generic and leak zero other-tenant data.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/booking/tests/` passes with zero regressions.

- [ ] **T005 [US1]** Implement batched multi-location schedule query and `ScheduleCoordinationService` in `apps/catalog/application/schedule_exceptions.py`, `apps/booking/application/coordination.py`, and `apps/booking/bootstrap.py` (depends on T001, T003, T004):
  - In `apps/catalog/application/schedule_exceptions.py`: add `authorized_provider_location_schedules(workspace_id, provider_id, start_date, end_date, *, scope, location_id=None)` executing bounded O(1) queries (provider, scoped assigned active locations, batched `ProviderSchedule`, batched `ScheduleException`) and returning `None` when provider is missing, `location_id` is out of scope/unassigned, or a scoped actor has zero authorized locations for the provider.
  - In `apps/booking/application/coordination.py` (new): implement `CoordinationValidation`, `ScheduleCoordinationQuery`, and `ScheduleCoordinationService(authority).read(actor, workspace_id, query)`:
    - Validates 1–7 day range via `validate_coordination_range`.
    - Authorizes via `authority.authorize_scoped(..., READ_APPOINTMENTS)` + `require_module_access(workspace_id, APPOINTMENT_BOOKING)`.
    - Computes union UTC envelope across all authorized locations' time zones, queries authorized appointments in 1 query and remaining shared-provider occupied intervals (`exclude(pk__in=authorized_appt_ids)`, selecting ONLY `(occupied_start, occupied_end)`) in 1 query, merges them into `opaque_busy_intervals` (`{"occupied_start", "occupied_end", "reason": "unavailable"}`), computes per-day `has_conflict`, and formats exact JSON per [contracts/schedule-coordination.md](contracts/schedule-coordination.md).
  - In `apps/booking/bootstrap.py`: wire `schedule_coordination_service()`.
  - **Completion check**: `uv run python -c "from apps.booking.bootstrap import schedule_coordination_service; schedule_coordination_service()"` succeeds.

---

## Phase 3 — HTTP Endpoint, Session Transport, OpenAPI 3.1.0 & Staging Proxy (Backend Track)

**Goal**: Expose `GET /v1/schedule_coordination` and publish updated OpenAPI (`90` paths / `119` ops) and staging Nginx proxy contract.

- [ ] **T006 [US1]** Add thin HTTP endpoint, URL route, session transport, OpenAPI 3.1.0, and staging Nginx routing in `apps/booking/api/coordination_views.py`, `apps/booking/api/urls.py`, `apps/identity/api/session_transport.py`, `modora/api/openapi.py`, `deploy/staging/nginx.conf`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py` (depends on T005):
  - In `apps/booking/api/coordination_views.py` (new — import ONLY from `application/` & `api/`, NEVER `domain/` or ORM `models`!): implement `@csrf_exempt def schedule_coordination_endpoint(request):` enforcing `GET`, dual-channel `appointments:read`, empty GET body, strict allow-listed query params (`provider_id`, `start_date`, `end_date`, optional `location_id`), `Cache-Control: no-store`, and exact Problem Details error mapping.
  - In `apps/booking/api/urls.py`: add `path("schedule_coordination", schedule_coordination_endpoint)`.
  - In `apps/identity/api/session_transport.py`: add `"/v1/schedule_coordination"` to `is_catalog_path`.
  - In `modora/api/openapi.py` and `tests/test_openapi_contract.py`: register `OpaqueBusyInterval`, `CoordinatedAppointment`, `CoordinatedDay`, `CoordinatedLocation`, `ScheduleCoordination`, and `GET /v1/schedule_coordination` (`getScheduleCoordination`), updating expected totals to `90` paths / `119` operations.
  - In `deploy/staging/nginx.conf` and `tests/test_staging_contract.py`: include `schedule_coordination` in the private `/v1/...` regex location block behind staging basic auth and assert matching in `tests/test_staging_contract.py`.
  - **Completion check**: `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

---

## Phase 4 — Automated Tests & P6 Exit Check Suite (Backend Track)

**Goal**: Prove pure domain logic, coordinated schedule read security/performance, cross-tenant conflict prevention, and all three P6 Exit Check invariants on real PostgreSQL.

- [ ] **T007 [P] [US1]** Add pure domain policy unit tests in `apps/booking/tests/test_coordination_policy.py` (depends on T001):
  - Test `validate_coordination_range` (1-day, 7-day, 8-day error, inverted dates error, out-of-range years).
  - Test `merge_half_open_intervals` (unsorted, overlapping, adjacent, disjoint, empty).
  - Test `local_day_utc_windows` across DST / multi-time-zone (`Africa/Cairo`, `Asia/Dubai`, `UTC`) and `day_has_conflict`.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/booking/tests/test_coordination_policy.py` passes.

- [ ] **T008 [P] [US1][US2]** Add coordinated schedule API & privacy tests in `apps/booking/tests/test_schedule_coordination.py` (depends on T006):
  - Test owner and Bearer (`appointments:read`) reading a multi-location provider across `Africa/Cairo` and `Asia/Dubai`, verifying local effective hours, breaks/exceptions, authorized appointments, `has_conflict`, and opaque busy blocks.
  - Test branch-scoped and department-scoped `receptionist`/`provider` visibility: only authorized locations returned, unauthorized-location commitments appear ONLY as `{occupied_start, occupied_end, reason: "unavailable"}`, out-of-scope `location_id` or provider with zero authorized locations returns `404`.
  - Test `400` validation (>7 days, inverted dates, bad UUID, unknown param, GET body), `403 entitlement_required` (disabled `appointment_booking`), `403 permission_denied` (missing Bearer scope), `404` cross-tenant provider ID, `Cache-Control: no-store`.
  - Assert bounded SQL query count (`assertNumQueries` — O(1) bounded queries regardless of number of locations/days, zero N+1!).
  - Test `PATCH /v1/providers/{id}` clearing `membership_id: null` clears `linked_account_id` and stops cross-workspace occupancy sharing.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/booking/tests/test_schedule_coordination.py` passes.

- [ ] **T009 [US2][US3]** Add real PostgreSQL `TransactionTestCase` **P6 Exit Check** suite in `apps/booking/tests/test_p6_exit_check.py` (depends on T006):
  - **Exit Check 1 — Revoke receptionist during use + scoped deliveries**: Race receptionist confirming an appointment in Branch 1 against owner revoking that receptionist (`POST /v1/memberships/{id}/revoke`) with active webhook endpoints subscribed to `appointment.confirmed` and `membership.revoked`. Assert deterministic serialization: if revocation wins, zero `appointment.confirmed` events/webhook deliveries/email notifications exist; if confirm wins, `membership.revoked` commits immediately after and the receptionist's very next read/write (`GET /v1/appointments`, `GET /v1/schedule_coordination`, `POST /v1/appointments/{id}/confirm`) fails with `404` generating zero events/deliveries/notifications. Also assert out-of-scope Branch 2 mutation fails with `404` and zero deliveries/notifications.
  - **Exit Check 2 — Scoped coordination reveals zero out-of-scope or other-tenant details**: Provider linked to `PlatformAccount U1` holds bookings in Workspace A Branch 1, Workspace A Branch 2, and Workspace B. Assert Branch-1 receptionist's `GET /v1/schedule_coordination` response contains ONLY Branch 1 + opaque `{occupied_start, occupied_end, reason: "unavailable"}` blocks and contains ZERO strings matching Branch 2 location name/ID, Workspace B name/ID, or Workspace B location/provider/service/customer/appointment IDs.
  - **Exit Check 3 — Concurrent shared-provider cross-tenant bookings & reschedules**:
    - Race concurrent `POST /v1/appointments` in Workspace A and Workspace B for the same `10:00–10:30 UTC` slot of shared provider `U1` on PostgreSQL -> assert **exact 1 winner (`201`) and 1 loser (`409 booking_conflict`)**, zero deadlocks, zero double-booking!
    - Race concurrent public booking (`POST /v1/public/profiles/{slug}/appointments`) in Workspace A vs API/dashboard booking in Workspace B for shared provider `U1` -> exact 1 winner (`201`) and 1 loser (`409 booking_conflict`).
    - Assert rescheduling an appointment in Workspace B onto a slot occupied in Workspace A fails with `409 booking_conflict` and preserves Workspace B's original slot intact.
    - Assert the `409` Problem Details payload (EN and AR) is byte-for-byte identical (excluding `request_id`) to a same-workspace conflict and contains ZERO Workspace A/B metadata, and Workspace B's `GET /v1/appointment_availability` omits the occupied slot with zero Workspace A leakage.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/booking/tests/test_p6_exit_check.py` passes on PostgreSQL.

- [ ] **T010** Run targeted P6.03 + contract checks (depends on T007, T008, T009):
  - `uv run pytest -p no:cacheprovider apps/booking/tests/test_coordination_policy.py apps/booking/tests/test_schedule_coordination.py apps/booking/tests/test_p6_exit_check.py tests/test_openapi_contract.py tests/test_staging_contract.py`

- [ ] **T011** Run full backend verification gate (depends on T010):
  - `uv run ruff check . && uv run ruff format --check . && bash scripts/verify-backend.sh && gitleaks detect --no-git --source . --redact`

---

## Phase 5 — User Story 4: Bilingual Multi-Location Schedule Coordination UI & E2E (Frontend Track — Parallel with Backend)

**Goal**: Deliver the bilingual AR/EN RTL/LTR Coordinated Multi-Location Schedule UI in `WorkspacePage.tsx` and full Playwright E2E coverage.

- [ ] **T012 [P] [US4]** Add typed API client and bilingual messages in `frontend/src/workspaces/scheduleCoordinationApi.ts` and `frontend/src/i18n/messages.ts`:
  - In `frontend/src/workspaces/scheduleCoordinationApi.ts` (new): implement `getScheduleCoordination(locale, workspaceId, { provider_id, start_date, end_date, location_id? }, signal)` with defensive normalization (`locations: Array.isArray(...) ? ... : []`, `opaque_busy_intervals: Array.isArray(...) ? ... : []`) and `ScheduleCoordinationError`.
  - In `frontend/src/i18n/messages.ts`: add complete EN/AR `scheduleCoordinationMessages` (heading, provider select, start/end date inputs, optional location filter, load button, conflict badge, local hours label, appointments label, opaque unavailable commitments heading & generic `"Unavailable (external commitment)"` / `"غير متاح (التزام آخر)"` label, empty/range-error/entitlement/unavailable messages).
  - **Completion check**: `cd frontend && npm run typecheck` passes.

- [ ] **T013 [P] [US4]** Build `WorkspaceScheduleCoordination.tsx` in `frontend/src/workspaces/WorkspaceScheduleCoordination.tsx` (depends on T012):
  - Load providers defensively (handling empty/404 mocks cleanly without triggering loops).
  - Render provider selector, `start_date` and `end_date` inputs (default today -> today+6, client-side 1–7 day validation), optional location filter, and submit/refresh action.
  - Display each authorized location with localized name, IANA `time_zone` (`<bdi dir="ltr">`), per-day effective hours (`<bdi dir="ltr">`), conflict indicator badge (`has_conflict`), and authorized appointments in local time (`<bdi dir="ltr">`).
  - Display opaque unavailable commitments section showing ONLY `<bdi dir="ltr">` occupied start/end intervals with generic localized unavailable label (zero external tenant/location metadata).
  - Dispatch `window.dispatchEvent(new Event("workspace-authority-lost"))` on `401` / `404` responses.
  - **Completion check**: `cd frontend && npm run typecheck && npm run lint` passes.

- [ ] **T014 [US4]** Wire `WorkspaceScheduleCoordination` into `frontend/src/workspaces/WorkspacePage.tsx` (depends on T013):
  - Mount `<WorkspaceScheduleCoordination key={"coordination:" + workspace.id + ":" + session.account.email} locale={locale} workspace={workspace.id} />` for owners AND active staff (`receptionist` / `provider`).
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` passes.

- [ ] **T015 [US4]** Update schedule mock routes and add Playwright E2E suite in `frontend/tests/workspace-schedule.spec.ts` and `frontend/tests/workspace-schedule-coordination.spec.ts` (depends on T014):
  - In `frontend/tests/workspace-schedule.spec.ts`: add `case "/v1/schedule_coordination":` to the empty-page mock block so existing schedule tests stay green.
  - In `frontend/tests/workspace-schedule-coordination.spec.ts` (new): test:
    1. EN (LTR desktop): owner loads coordinated schedule for a provider across 2 locations (`Africa/Cairo` & `Asia/Dubai`), verifies local hours, appointments, conflict badge, and opaque unavailable block without leaking any external tenant/branch metadata.
    2. AR (RTL, 320px mobile with zero horizontal overflow + desktop): scoped receptionist sees only their authorized location + opaque unavailable block rendered cleanly in Arabic RTL.
    3. Authority loss (`404` after revocation): workspace conceals immediately.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes with **0 failed** across the entire Playwright suite.
