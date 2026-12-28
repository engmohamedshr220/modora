# Tasks: Coordinate Rooms, Transfers and Waitlists (P13.03 & P13 Exit Check)

**Feature**: `072-rooms-transfers-waitlists`  
**Branch**: `057-lead-capture` (shared working tree; do not switch branches or create worktrees)  
**Design references**: [spec.md](spec.md) · [data-model.md](data-model.md) · [contracts/rooms-transfers-waitlists.md](contracts/rooms-transfers-waitlists.md) · [plan.md](plan.md)

## Lane Split & Disjoint File Ownership

- **BACKEND Lane (`backend-impl`)**: Owns `T001`–`T010` — ONLY files under `apps/`, `modora/`, `deploy/`, and `tests/`.
- **FRONTEND Lane (`frontend-impl`)**: Owns `T011`–`T014` — ONLY files under `frontend/`.
- **Zero shared files** between lanes. Both lanes build strictly against [contracts/rooms-transfers-waitlists.md](contracts/rooms-transfers-waitlists.md).
- **Mandatory DDD & Privacy Guardrails**:
  - `apps/booking/domain/org_coordination.py` MUST NOT import Django, DRF, ORM models, Celery, or Redis.
  - `apps/booking/application/{room_coordination,transfers,waitlist}.py` MUST NOT import `apps.catalog.models`, `apps.customers.models`, or `apps.workspaces.models`.
  - `apps/booking/api/org_coordination_views.py` MUST NOT import `domain/` or ORM `models` directly.
  - Cross-organization conflicts MUST return generic `409 booking_conflict` with zero other-tenant details; partner busy intervals MUST have strictly 3 keys (`occupied_start`, `occupied_end`, `reason: "unavailable"`).

---

## BACKEND LANE (`T001`–`T010`)

### Phase 1 — Audit/Event Registry, Catalog Selectors, Domain Rules & Waitlist Model

- [X] **T001 [P]** Register `appointment.transferred` and `waitlist.updated` in `apps/workspaces/domain/audit.py`, `apps/workspaces/models.py`, `apps/workspaces/migrations/0021_org_coordination_audit.py`, `apps/workspaces/application/audit.py`, and `apps/integrations/domain/webhooks.py`:
  - Add `APPOINTMENT_TRANSFERRED = "appointment.transferred"`, `WAITLIST_UPDATED = "waitlist.updated"`, and `ORG_COORDINATION_AUDIT_ACTIONS` in `apps/workspaces/domain/audit.py`.
  - Update `WorkspaceAuditEntry` constraint in `apps/workspaces/models.py` + migration `apps/workspaces/migrations/0021_org_coordination_audit.py` (depends on `0020_free_busy_grant_audit`).
  - Add `record_org_coordination_audit(...)` in `apps/workspaces/application/audit.py` rejecting PII keys `("name", "display_name", "description", "email", "phone", "token", "notes", "customer_name")`.
  - Add `"appointment.transferred"` and `"waitlist.updated"` to `ALLOWED_EVENT_TYPES` in `apps/integrations/domain/webhooks.py`.
  - **Completion check**: `uv run python -c "from apps.workspaces.application.audit import record_org_coordination_audit; from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES; assert {'appointment.transferred', 'waitlist.updated'} <= set(ALLOWED_EVENT_TYPES)"` succeeds.

- [X] **T002 [P]** Add read-only catalog selectors in `apps/catalog/application/resources.py`, `apps/catalog/application/locations.py`, and `apps/catalog/application/services.py`:
  - In `apps/catalog/application/resources.py`: add `list_active_resources_for_location(workspace_id, location_id, *, resource_id=None, scope, limit=100) -> list[BookableResourceInfo]` returning at most `limit + 1` active, scope-filtered resources at `location_id` (optionally filtered to `resource_id`), ordered by `("code", "id")`; the extra row signals overflow.
  - In `apps/catalog/application/locations.py`: add frozen dataclass `LocationBookingInfo(id, workspace_id, name, time_zone, branch_id, department_id)` and `get_active_location_info(workspace_id, location_id) -> LocationBookingInfo | None` (returning `None` if missing or inactive).
  - In `apps/catalog/application/services.py`: add `active_service_exists(workspace_id, service_id) -> bool`.
  - **Completion check**: `uv run python -c "from apps.catalog.application.resources import list_active_resources_for_location; from apps.catalog.application.locations import get_active_location_info; from apps.catalog.application.services import active_service_exists"` succeeds.

- [X] **T003 [P]** Implement pure domain rules in `apps/booking/domain/org_coordination.py` and add `AppointmentWaitlistEntry` model + migration in `apps/booking/models.py` and `apps/booking/migrations/0014_appointment_waitlist.py`:
  - In `apps/booking/domain/org_coordination.py` (stdlib-only):
    - `validate_transfer_body(data)` -> validates canonical UUIDs `provider_id`, `location_id`, ISO-8601 UTC aware `starts_at`, optional `resource_ids` (`0..10` distinct canonical UUIDs via `validate_resource_id_list`).
    - `validate_waitlist_create(data)` -> validates canonical UUIDs `customer_id`, `service_id`, `location_id`, optional `provider_id`, UTC aware `preferred_start < preferred_end` (span `<= 30` days), optional `priority` (`"normal"` | `"urgent"`, default `"normal"`).
    - `validate_waitlist_promote(data)` -> validates canonical UUID `provider_id`, UTC aware `starts_at`, optional `resource_ids`.
    - `can_transfer_status(status, approval_expires_at, now) -> bool`: `status == "confirmed"` or (`status == "requested"` and `approval_expires_at is not None and approval_expires_at > now`).
    - `can_promote_waitlist(status) -> bool` and `can_cancel_waitlist(status) -> bool`: `status == "waiting"`.
  - In `apps/booking/models.py` + `apps/booking/migrations/0014_appointment_waitlist.py` (depends on `0013_free_busy_grant`): add `AppointmentWaitlistEntry` with all 6 constraints and 3 indexes from [data-model.md](data-model.md).
  - **Completion check**: `uv run python manage.py makemigrations --check --dry-run` passes with zero drift.

**Checkpoint (Phase 1)**: Schema, migrations, audit/webhook registries, catalog selectors, and pure domain validators are ready.

---

### Phase 2 — Application Services: Room Coordination, Atomic Transfer & Waitlist (US1, US2, US3)

- [X] **T004 [US1]** Implement `RoomCoordinationService` in `apps/booking/application/room_coordination.py` (depends on T002, T003):
  - `read(actor, workspace_id, query)`: validates 1–7 day range (`validate_coordination_range`), authorizes `READ_APPOINTMENTS` (`appointments:read`) with `ActorScope`, requires `APPOINTMENT_BOOKING` + `RESOURCE_MANAGEMENT`.
  - Fetches `LocationBookingInfo` via `get_active_location_info`; verifies `scope_allows_target(scope, branch_id=loc.branch_id, department_id=loc.department_id)` (`BookingNotFound` if out of scope).
  - Fetches active resources via `list_active_resources_for_location` (filtering by `scope_allows_target`; if `query.resource_id` is specified and missing/out-of-scope -> `BookingNotFound`).
  - Queries appointment fields and their resource links together in one bounded joined SQL snapshot for the location's UTC window `[start_date 00:00 local, (end_date+1) 00:00 local)`, returning local + UTC timestamps per room without mixing states during a concurrent transfer.
  - Return `400 validation_error` without partial results if more than 100 scoped rooms, 1,000 appointments, or 1,000 coalesced opaque partner intervals match; stream partner occupancy before coalescing so raw partner booking counts are not disclosed. The caller must select one resource or narrow the dates.
  - If `query.grant_id` is supplied: fetches `FreeBusyGrant(pk=grant_id, target_workspace_id=workspace_id, resource_id__isnull=False)` verifying `is_grant_effective` (`BookingNotFound` otherwise), queries ONLY `(occupied_start, occupied_end)` for that partner resource, merges via `merge_half_open_intervals`, and attaches strictly 3-key `opaque_partner_busy_intervals`.
  - **Completion check**: `uv run python -c "import apps.booking.application.room_coordination"` succeeds.

- [X] **T005 [US2]** Implement `TransferService` in `apps/booking/application/transfers.py` (depends on T001, T002, T003):
  - `transfer(actor, workspace_id, appointment_id, values, request_id, *, idempotency_key=None)`:
    - Validates body via `validate_transfer_body`; authorizes `WRITE_APPOINTMENTS` (`appointments:write`) with `ActorScope`; requires `APPOINTMENT_BOOKING` (plus `RESOURCE_MANAGEMENT` if `resource_ids` non-empty).
    - Under lock order: `Workspace` (+ `Membership`) -> `IdempotencyRecord` -> `Appointment.objects.select_for_update().select_related("location")` -> `locks.lock_shared_provider(acct_id)` for sorted distinct non-null `linked_account_id`s of `(old_provider, new_provider)`!
    - Checks `ActorScope` on BOTH `appointment.location` AND destination `offering.location` (`BookingNotFound` if either is out of scope).
    - Checks `can_transfer_status(appointment.status, appointment.approval_expires_at, now)` (`InvalidTransferState -> 409 invalid_state_transition`).
    - Resolves destination offering `(new_provider_id, appointment.service_id, new_location_id)` via `get_appointment_offering` (`BookingNotFound` if missing); validates `resource_ids` via `validate_booking_resources(..., auth_scope=scope)`.
    - Computes `slot = reservation_slot(workspace_id, offering, starts_at, now, exclude_appointment_id=appointment.pk, resource_ids=resource_ids)` (`BookingConflict` rolls back completely leaving original appointment untouched!).
    - Updates `appointment.provider_id`, `location_id`, `starts_at`, `ends_at`, `occupied_start`, `occupied_end`, `updated_at`; syncs `AppointmentResource` links; emits PII-free `appointment.transferred` outbox event + `record_org_coordination_audit` atomically.
  - **Completion check**: `uv run python -c "import apps.booking.application.transfers"` succeeds.

- [X] **T006 [US3]** Implement `WaitlistService` in `apps/booking/application/waitlist.py` and wire all 3 services in `apps/booking/bootstrap.py` (depends on T001, T002, T003):
  - `list_entries`: cursor-paginated (`SignedCursorCodec("booking.appointment_waitlist.cursor")`), filters `location_id`, `service_id`, `provider_id`, `status`, `priority`, enforces current location `ActorScope` (`scope_location_filter(scope)`), including inactive locations for history and cancellation. Creation and promotion still require an active location.
  - `get_entry`: enforces `ActorScope` (`BookingNotFound` if out of scope), returns snapshot with `ETag: "v<version>"`.
  - `create_entry`: optional `Idempotency-Key`, validates customer (`get_active_capacity_customer`), active appointment service (`is_active_appointment_service`), location (`get_active_location_info` + `ActorScope`), optional active provider (`provider_status_in_workspace == "active"`), creates `waiting` entry with location's `branch_id`/`department_id`, emits `waitlist.updated` (`action="added"`) + audit.
  - `promote_entry`: requires `If-Match` (`428`/`412`), optional `Idempotency-Key`; locks `Workspace` (+ `Membership`) -> `IdempotencyRecord` -> `AppointmentWaitlistEntry.objects.select_for_update()` -> `locks.lock_shared_provider(linked_account_id)`; checks `ActorScope`, `can_promote_waitlist`, resolves offering `(provider_id, entry.service_id, entry.location_id)`, validates `resource_ids` (`RESOURCE_MANAGEMENT` if non-empty), creates confirmed `Appointment` + `AppointmentResource` links via `reservation_slot` (on `BookingConflict` entire transaction rolls back so entry stays `waiting`!), updates entry `status="promoted"`, `promoted_appointment_id=appointment.pk`, `version += 1`, emits `appointment.created` AND `waitlist.updated` (`action="promoted"`) + audit atomically.
  - `cancel_entry`: requires `If-Match`, optional `Idempotency-Key`; locks `Workspace` (+ `Membership`) -> `IdempotencyRecord` -> `AppointmentWaitlistEntry.objects.select_for_update()`; checks `ActorScope` and `can_cancel_waitlist`; sets `status="cancelled"`, `version += 1`; emits `waitlist.updated` (`action="cancelled"`) + audit.
  - Wire `room_coordination_service()`, `transfer_service()`, `waitlist_service()` in `apps/booking/bootstrap.py`.
  - **Completion check**: `uv run python -c "from apps.booking.bootstrap import room_coordination_service, transfer_service, waitlist_service; room_coordination_service(); transfer_service(); waitlist_service()"` succeeds.

---

### Phase 3 — HTTP Views, Transport, Staging Proxy & OpenAPI 3.1.0 (US1, US2, US3)

- [X] **T007 [US1][US2][US3]** Implement thin views in `apps/booking/api/org_coordination_views.py` and register routes in `apps/booking/api/urls.py` (depends on T004, T005, T006):
  - Wire `GET /v1/room_coordination`, `POST /v1/appointments/{id}/transfer`, `GET/POST /v1/appointment_waitlist`, `GET /v1/appointment_waitlist/{id}`, `POST /v1/appointment_waitlist/{id}/promote`, and `POST /v1/appointment_waitlist/{id}/cancel` with dual-channel auth, `Cache-Control: no-store`, `ETag`, `Idempotent-Replayed`, and bilingual RFC 9457 Problem Details mapping.
  - **Completion check**: `uv run python -c "import apps.booking.api.urls"` succeeds.

- [X] **T008 [US1][US2][US3]** Update session transport, staging Nginx, OpenAPI 3.1.0, and contract tests in `apps/identity/api/session_transport.py`, `deploy/staging/nginx.conf`, `modora/api/openapi.py`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py` (depends on T007):
  - Register `/v1/room_coordination`, `/v1/appointment_waitlist`, `/v1/appointment_waitlist/` in `apps/identity/api/session_transport.py`.
  - Add `room_coordination|appointment_waitlist` to `deploy/staging/nginx.conf`.
  - Publish all 6 new paths / 7 new operations in `modora/api/openapi.py` (`181` total paths / `239` total operations) and update `tests/test_openapi_contract.py` & `tests/test_staging_contract.py`.
  - **Completion check**: `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

---

### Phase 4 — Domain Tests, P13.03 Integration Tests & P13 Exit Check (US1–US4)

- [X] **T009 [P] [US1][US2][US3]** Add pure domain tests in `apps/booking/tests/test_org_coordination_policy.py` and P13.03 integration/scope/N+1 tests in `apps/booking/tests/test_rooms_transfers_waitlists.py` and `apps/booking/tests/test_room_coordination.py` (depends on T008):
  - `test_org_coordination_policy.py`: validate transfer/waitlist create/promote validators and status transitions.
  - `test_rooms_transfers_waitlists.py`:
    - `GET /v1/room_coordination`: authorized rooms, local timestamps, `ActorScope` `404`, `RESOURCE_MANAGEMENT` `403`, optional active resource `grant_id` opaque intervals (3 keys only, zero partner metadata), O(1) `CaptureQueriesContext` guard.
    - `POST /v1/appointments/{id}/transfer`: Session & Bearer transfer across providers/locations/rooms, `Idempotency-Key` replay & mismatch, conflict rollback preserving original appointment, dual-side `ActorScope` `404`, invalid state `409`, PII-free `appointment.transferred` outbox + audit.
    - `/v1/appointment_waitlist*`: Session & Bearer add, list/filter with `ActorScope`, `If-Match` `428`/`412`, promote rollback on conflict (entry stays `waiting`), promote success (atomic `Appointment` + `promoted` + `appointment.created` + `waitlist.updated`), cancel (`waiting -> cancelled`), PII-free outbox + audit.
  - **Completion check**: `uv run python manage.py test apps.booking.tests.test_rooms_transfers_waitlists` passes with 0 failures.

- [X] **T010 [US4]** Add real PostgreSQL `TransactionTestCase` **P13 Exit Check** in `apps/booking/tests/test_p13_exit_check.py` and run full P13 backend gate (depends on T008):
  - **Exit Check 1 (Simultaneous Cross-Organization Booking + Transfer Race)**: Two organizations (`Org A` & `Org B`) with departments, `DepartmentProviderAssignment`, shared provider (linked account), and bilateral `FreeBusyGrant` (`active`). Race Org A transferring an appointment onto a shared-provider slot against Org B promoting a waitlisted customer (or reserving) into the exact same UTC window on real PostgreSQL. Assert zero deadlocks, exactly 1 winner, 1 generic `409 booking_conflict` whose EN/AR body contains ZERO substrings of the winning organization's workspace/customer/service/location/provider/appointment IDs, and the losing transfer/waitlist entry rolled back cleanly!
  - **Exit Check 2 (Simultaneous Waitlist Promotions for Same Slot + Room)**: Race two operators promoting two different waitlisted customers into the same `(provider, starts_at, room)` on real PostgreSQL. Assert exactly 1 `200` (`promoted`) and 1 `409 booking_conflict` (remains `waiting` with zero orphan appointment).
  - **Exit Check 3 (Cross-Organization Free/Busy & Room Coordination Under Concurrent Revocation)**: Race Grantor revoking a resource `FreeBusyGrant` against Grantee querying `GET /v1/room_coordination?grant_id=...` and `GET /v1/cross_workspace_free_busy?grant_id=...`. Assert strictly opaque 3-key intervals before revocation and immediate `404` after revocation with zero private booking details leaked.
  - Run full backend verification gate: `makemigrations --check --dry-run`, `ruff check .`, `gitleaks`, `pytest` policy+OpenAPI+staging, and PostgreSQL+Redis `manage.py test` on `test_rooms_transfers_waitlists`, `test_p13_exit_check`, `test_free_busy_sharing`, and `test_department_provider_assignments`.

---

## FRONTEND LANE (`T011`–`T014`) — Parallel with Backend

**API Contract**: Implement strictly against [contracts/rooms-transfers-waitlists.md](contracts/rooms-transfers-waitlists.md).

- [X] **T011 [P] [US5]** Create `frontend/src/workspaces/orgCoordinationApi.ts` and add EN/AR `orgCoordinationMessages` in `frontend/src/i18n/messages.ts`:
  - Implement `getRoomCoordination`, `transferAppointment` (`Idempotency-Key`), `listWaitlistEntries`, `createWaitlistEntry` (`Idempotency-Key`), `promoteWaitlistEntry` (`If-Match`, `Idempotency-Key`), and `cancelWaitlistEntry` (`If-Match`, `Idempotency-Key`).
  - Add complete EN/AR labels for Room Coordination (including `"Unavailable"` / `"غير متاح"` partner busy blocks), Appointment Transfer form & `409` conflict alert, and Operational Waitlist (add form, priority/status badges, Promote `<dialog>`, Cancel `<dialog>`, `409`/`412` alerts).
  - **Completion check**: `cd frontend && npm run typecheck` passes.

- [X] **T012 [US5]** Create `frontend/src/workspaces/WorkspaceOrgCoordination.tsx` and mount it in `frontend/src/workspaces/WorkspacePage.tsx` (depends on T011):
  - Mount in `WorkspacePage.tsx` for both owners and active staff with defensive loading (`403 entitlement_required` shows localized notice; transport/unmocked errors degrade gracefully without breaking existing specs; `401` dispatches `workspace-authority-lost`).
  - Three concise, well-structured sub-sections:
    1. **Room Coordination**: select location + 1–7 day range + optional active incoming resource grant -> displays room schedules and opaque partner busy blocks (`<bdi dir="ltr">`).
    2. **Appointment Transfer**: select appointment ID + destination provider/location/start time + optional resources -> submits `POST /v1/appointments/{id}/transfer`, displays updated confirmation or `409` conflict notice.
    3. **Operational Waitlist**: add customer to waitlist (`normal`/`urgent`), filter by status/priority, Promote `<dialog>` (provider, start time, optional resources -> `POST .../promote` with `If-Match`), and Cancel `<dialog>` (`POST .../cancel` with `If-Match`).
  - Zero horizontal overflow at 320px RTL.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` passes.

- [X] **T013 [US5]** Add bilingual Playwright E2E suite in `frontend/tests/workspace-org-coordination.spec.ts` (depends on T012):
  - Cover EN (LTR desktop) and AR (RTL 320px mobile + desktop):
    1. Room coordination query returning room bookings + opaque partner busy intervals.
    2. Appointment transfer success + `409 booking_conflict` recovery notice.
    3. Waitlist add, Promote `<dialog>` (`If-Match` + `409` conflict recovery -> success), and Cancel `<dialog>` (`If-Match`).
    4. Zero horizontal overflow at 320px RTL and `403 entitlement_required` graceful notice.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npx playwright test tests/workspace-org-coordination.spec.ts tests/workspace-free-busy.spec.ts tests/workspace-department-providers.spec.ts` passes with 0 failures.

- [X] **T014 [US5]** Verify zero regressions on existing workspace Playwright specs (`tests/workspace-schedule-coordination.spec.ts`, `tests/workspace-providers.spec.ts`, `tests/workspace-schedule.spec.ts`) (depends on T013):
  - **Completion check**: `cd frontend && npx playwright test tests/workspace-org-coordination.spec.ts tests/workspace-free-busy.spec.ts tests/workspace-department-providers.spec.ts tests/workspace-schedule-coordination.spec.ts tests/workspace-providers.spec.ts` passes with 0 failures.
