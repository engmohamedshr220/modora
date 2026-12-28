# Tasks: Confirm, Expire or Release Seats Atomically & P8 Exit Check (P8.03)

**Feature**: `056-capacity-hold-lifecycle`  
**Branch**: `feat/capacity-reservations`  
**Design references**: [spec.md](spec.md) · [data-model.md](data-model.md) · [contracts/capacity-hold-lifecycle.md](contracts/capacity-hold-lifecycle.md) · [plan.md](plan.md)

## Parallel Ownership Rules

- **Backend Track (`backend`)** owns ONLY files under `apps/`, `modora/`, and `tests/` (`T001`–`T011`).
- **Frontend Track (`frontend`)** owns ONLY files under `frontend/` (`T012`–`T014`).
- **Zero shared files** exist between Backend and Frontend tracks. Both tracks can execute in parallel immediately because every URL, header, payload schema, ETag format, and error code is locked in [contracts/capacity-hold-lifecycle.md](contracts/capacity-hold-lifecycle.md).
- **Strict DDD Guardrails**:
  - `apps/booking/domain/capacity_bookings.py` MUST remain stdlib-only.
  - `apps/booking/api/capacity_booking_views.py` MUST NOT import `domain/`, ORM `models`, or `infrastructure/`.
  - `apps/booking/application/capacity_expiry.py` prevents circular imports between `occurrences.py` and `capacity_bookings.py`.
  - Zero new migrations in `apps/booking` or `apps/integrations` (only `apps/workspaces/migrations/0012_capacity_booking_lifecycle_audit.py`).

---

## Phase 1 — Lifecycle Audit Actions, Webhook Events & Pure Domain Rules (Backend Track)

**Goal**: Register `capacity_booking.{confirmed,cancelled,expired}` audit actions and webhook events, add pure lifecycle transition predicates, and generate the single workspace audit migration.

- [x] **T001 [P]** Extend workspace audit actions and webhook events in `apps/workspaces/domain/audit.py`, `apps/workspaces/domain/support_access.py`, `apps/workspaces/models.py`, `apps/workspaces/migrations/0012_capacity_booking_lifecycle_audit.py`, `apps/integrations/domain/webhooks.py`, and `apps/integrations/application/events.py`:
  - In `apps/workspaces/domain/audit.py` and `support_access.py`: add `CAPACITY_BOOKING_CONFIRMED = "capacity_booking.confirmed"`, `CAPACITY_BOOKING_CANCELLED = "capacity_booking.cancelled"`, `CAPACITY_BOOKING_EXPIRED = "capacity_booking.expired"` to `CAPACITY_BOOKING_AUDIT_ACTIONS` and `ALLOWED_AUDIT_ACTIONS`.
  - In `apps/workspaces/models.py` + `0012_capacity_booking_lifecycle_audit.py`: expand `WorkspaceAuditEntry.workspace_audit_valid_action` check constraint with the 3 new actions.
  - In `apps/integrations/domain/webhooks.py`: add `"capacity_booking.confirmed"`, `"capacity_booking.cancelled"`, and `"capacity_booking.expired"` to `ALLOWED_EVENT_TYPES`.
  - In `apps/integrations/application/events.py`: extend `record_capacity_booking_event(...)` with optional `previous_status=None`, `confirmed_at=None`, `cancelled_at=None`, `expired_at=None` (backward-compatible with P8.02) per [contracts/capacity-hold-lifecycle.md](contracts/capacity-hold-lifecycle.md) §2.
  - **Completion check**: `uv run python manage.py makemigrations --check --dry-run` passes with zero drift.

- [x] **T002 [P]** Extend pure domain lifecycle rules in `apps/booking/domain/capacity_bookings.py`:
  - Add `CAPACITY_BOOKING_ACTIONS = ("confirm", "cancel")`, `SYSTEM_ACTOR_ID = UUID(int=0)`, `ETAG_PATTERN = re.compile(r'^"v(0|[1-9]\d*)"$', re.ASCII)`, `parse_etag(raw)`, `is_hold_expired(status, hold_expires_at, now)`, `can_confirm_hold(status, hold_expires_at, now)` (true iff `status == "held"` and `hold_expires_at > now`), and `can_cancel_booking(status, hold_expires_at, now)` (true iff `(status == "held" and hold_expires_at > now)` or `status == "confirmed"`).
  - **Completion check**: `uv run python -c "import apps.booking.domain.capacity_bookings"` succeeds with zero Django imports.

---

## Phase 2 — Atomic Expiry Service, Confirm/Cancel Use Cases & Celery Beat (Backend Track)

**Goal**: Implement zero-cycle `capacity_expiry.py` (lazy per-occurrence expiry + bounded Celery Beat sweep), wire lazy expiry into `create_hold` and `OccurrenceService`, implement atomic `confirm` and `cancel` in `CapacityBookingService`, and register the 30s Celery Beat sweep task.

- [x] **T003 [US3]** Implement `apps/booking/application/capacity_expiry.py`, wire `capacity_hold_expiry_service()` in `apps/booking/bootstrap.py`, add Celery task in `apps/booking/tasks.py`, and schedule it in `modora/settings.py` (depends on T001, T002):
  - In `apps/booking/application/capacity_expiry.py` (new):
    - Implement `expire_due_holds_for_occurrence(occurrence: Occurrence, *, now: datetime | None = None, batch_size: int = 100) -> int` requiring `connection.in_atomic_block`: locks due `held` bookings (`hold_expires_at__lte=now`) ordered by `id ASC` via `select_for_update()`, performs guarded conditional updates (`status="expired"`, `expired_at=now`, `version += 1`, monotonic `updated_at`), decrements `Occurrence.reserved_quantity` in one guarded update (`reserved_quantity__gte=released_total`, bumping `Occurrence.version` + `updated_at`), updates `occurrence` in memory, and records `capacity_booking.expired` outbox event + workspace audit entry (`actor_type="system"`, `actor_id=SYSTEM_ACTOR_ID`, `request_id=None`) for each expired hold.
    - Implement `CapacityHoldExpiryService(locks)` with bounded `sweep(now=None, *, batch_size=50, max_batches=10) -> int` querying due `(workspace_id, occurrence_id)` rows via `booking_cap_due_expiry_idx`, deduplicating occurrence IDs, and expiring each occurrence in its own short `with transaction.atomic():` locking `Occurrence` FIRST then `CapacityBooking` (deadlock-free).
  - In `apps/booking/bootstrap.py`: add `capacity_hold_expiry_service()` returning `CapacityHoldExpiryService(PostgresLocks())`.
  - In `apps/booking/tasks.py`: add `@shared_task(name="booking.sweep_expired_capacity_holds", ignore_result=True)` delegating to `capacity_hold_expiry_service().sweep()`.
  - In `modora/settings.py`: add `"booking-capacity-hold-expiry-sweep"` (`"task": "booking.sweep_expired_capacity_holds"`, `"schedule": 30.0`, `"options": {"expires": 28}`) to `CELERY_BEAT_SCHEDULE`.
  - **Completion check**: `uv run python -c "from apps.booking.bootstrap import capacity_hold_expiry_service; capacity_hold_expiry_service()"` succeeds.

- [x] **T004 [US1][US2][US3]** Implement atomic `confirm`, `cancel`, and lazy expiry hooks in `apps/booking/application/capacity_bookings.py` and `apps/booking/application/occurrences.py` (depends on T003):
  - In `apps/booking/application/capacity_bookings.py`:
    - Add `StaleCapacityBooking` exception.
    - In `create_hold`: right after `lock_occurrence_for_capacity` and `ActorScope` check (and before checking `reserved_quantity + quantity <= total_capacity`), call `expire_due_holds_for_occurrence(occurrence, now=now)`.
    - Add `confirm(actor, workspace_id, booking_id, request_id, *, expected_etag=None, idempotency_key=None) -> tuple[CapacityBookingSnapshot, bool]`: pre-transaction `_admit_write` -> parse optional `If-Match` -> `with transaction.atomic():` (`_authorize_write(lock=True)` -> optional `IdempotencyService.run_atomic` -> lookup `occurrence_id` -> `lock_occurrence_for_capacity` FIRST -> `ActorScope` `404` -> lock `CapacityBooking` SECOND -> check optional `If-Match` `412` -> verify `can_confirm_hold` else `CapacityBookingStateConflict` -> guarded `CapacityBooking` update `status="confirmed", confirmed_at=now, version+=1` leaving `Occurrence.reserved_quantity` unchanged -> record `capacity_booking.confirmed` event + audit -> return `200` snapshot).
    - Add `cancel(actor, workspace_id, booking_id, request_id, *, expected_etag=None, idempotency_key=None) -> tuple[CapacityBookingSnapshot, bool]`: same pre-transaction & lock ordering -> verify `can_cancel_booking` else `CapacityBookingStateConflict` -> guarded `CapacityBooking` update `status="cancelled", cancelled_at=now, version+=1` -> guarded `Occurrence` update `reserved_quantity -= booking.quantity, version+=1` -> record `capacity_booking.cancelled` (`previous_status`) event + audit -> return `200` snapshot.
  - In `apps/booking/application/occurrences.py`:
    - In `transition(..., action="cancel")`: after locking `Occurrence` and verifying status, invoke `expire_due_holds_for_occurrence(occurrence, now=now)` before checking `if occurrence.reserved_quantity > 0: raise OccurrenceStateConflict`.
    - In `update(...)`: if `"total_capacity"` is being reduced below `occurrence.reserved_quantity`, invoke `expire_due_holds_for_occurrence(occurrence, now=now)` before checking `if new_total_capacity < occurrence.reserved_quantity: raise OccurrenceConflict`.
  - **Completion check**: `uv run python -c "from apps.booking.bootstrap import capacity_booking_service, occurrence_service; capacity_booking_service(); occurrence_service()"` succeeds.

---

## Phase 3 — HTTP Action Endpoints, OpenAPI 3.1.0 & Staging Contract (Backend Track)

**Goal**: Expose `POST /v1/capacity_bookings/{id}/confirm` and `POST /v1/capacity_bookings/{id}/cancel`, publish OpenAPI 3.1.0 (`104` paths / `138` ops), and verify staging proxy assertions.

- [x] **T005 [US1][US2]** Add `capacity_booking_action_endpoint` and routes in `apps/booking/api/capacity_booking_views.py` and `apps/booking/api/urls.py` (depends on T004):
  - In `apps/booking/api/capacity_booking_views.py`: map `StaleCapacityBooking` -> `412 precondition_failed`, add `capacity_booking_action_endpoint(request, booking_id, action)` (`POST`, strict `{}` JSON body, dual-channel Session + Bearer `capacity:write`, optional `If-Match`, optional `Idempotency-Key`, `ETag`, `Idempotent-Replayed: true`). Ensure `_admit_write` runs BEFORE `If-Match` or empty-body extra-key errors so unauthorized/unentitled callers still get `401`/`404`/`403 entitlement_required`!
  - In `apps/booking/api/urls.py`: register `capacity_bookings/<uuid:booking_id>/confirm` (`{"action": "confirm"}`) and `capacity_bookings/<uuid:booking_id>/cancel` (`{"action": "cancel"}`).
  - **Completion check**: `uv run python -c "import apps.booking.api.capacity_booking_views, apps.booking.api.urls"` succeeds.

- [x] **T006 [US1][US2]** Update OpenAPI 3.1.0 and contract tests in `modora/api/openapi.py`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py` (depends on T005):
  - In `modora/api/openapi.py`: add `POST /v1/capacity_bookings/{id}/confirm` (`confirmCapacityBooking`) and `POST /v1/capacity_bookings/{id}/cancel` (`cancelCapacityBooking`) under tag `"booking"` per [contracts/capacity-hold-lifecycle.md](contracts/capacity-hold-lifecycle.md).
  - In `tests/test_openapi_contract.py`: add both paths to `EXPECTED_METHODS` and update expected counts to `104` paths and `138` operations.
  - In `tests/test_staging_contract.py`: assert `/v1/capacity_bookings/00000000-0000-4000-8000-000000000001/confirm` and `/v1/capacity_bookings/00000000-0000-4000-8000-000000000001/cancel` match `deploy/staging/nginx.conf`.
  - **Completion check**: `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

---

## Phase 4 — Lifecycle, Concurrency & P8 Exit Check Test Suites (Backend Track)

**Goal**: Prove pure lifecycle rules, confirm/cancel/expiry API & Celery sweep behavior, real PostgreSQL race serialization, and the full P8 Exit Check Event / Training Session scenario.

- [x] **T007 [P] [US1][US2][US3]** Extend pure domain tests in `apps/booking/tests/test_capacity_booking_policy.py` and API/expiry tests in `apps/booking/tests/test_capacity_bookings.py` (depends on T006):
  - In `test_capacity_booking_policy.py`: test `parse_etag`, `is_hold_expired`, `can_confirm_hold`, and `can_cancel_booking` across all statuses and exact boundary `hold_expires_at == now`.
  - In `test_capacity_bookings.py`: test `confirm` (active hold -> `confirmed`, `reserved_quantity` unchanged, `If-Match` `412`, optional `Idempotency-Key` replay & mismatch, past-due hold rejected `409`, already-confirmed/cancelled/expired rejected `409`), `cancel` (active hold -> `cancelled` releasing seats once, confirmed -> `cancelled` releasing seats once, past-due/already-cancelled/expired rejected `409`), pre-transaction `_admit_write` before `If-Match`/body validation on `confirm`/`cancel`, fail-closed `ActorScope` `404` on `confirm`/`cancel`, lazy expiry during `create_hold` + `Occurrence.cancel` + `Occurrence.update` capacity reduction, bounded `CapacityHoldExpiryService.sweep()` + `sweep_expired_capacity_holds` Celery task (`actor_type="system"`, `actor_id=00000000-0000-0000-0000-000000000000`, `request_id=None`, zero-op on repeat), read-only `GET` emits zero events, and PII-free event + audit checks for all 4 `capacity_booking.*` transitions.
  - **Completion check**: PostgreSQL + Redis `manage.py test apps.booking.tests.test_capacity_booking_policy apps.booking.tests.test_capacity_bookings` passes.

- [x] **T008 [P] [US4]** Add real PostgreSQL lifecycle concurrency tests in `apps/booking/tests/test_capacity_hold_lifecycle_concurrency.py` (depends on T006):
  - **Race 1 (Double-cancel race on `held` and on `confirmed`)**: Two concurrent `POST /v1/capacity_bookings/{id}/cancel` requests with distinct keys -> exactly 1 `200` and 1 `409 invalid_state_transition`, `Occurrence.reserved_quantity` decremented **EXACTLY ONCE**, 1 `capacity_booking.cancelled` event, 1 audit entry.
  - **Race 2 (Confirm vs Expiry sweep race)**: Concurrent `confirm` and `CapacityHoldExpiryService.sweep` on a boundary hold -> zero deadlocks, strictly serialized; never both succeed, final `Occurrence.reserved_quantity` matches final booking status exactly.
  - **Race 3 (Concurrent `confirm` vs `cancel` race)**: Two concurrent requests (`confirm` vs `cancel`) on an active hold -> zero deadlocks, consistent final state (`confirmed` with seats held, or `cancelled` with seats released once).
  - **Race 4 (Concurrent Bearer credential revocation vs `confirm`/`cancel` and replay)**: Zero post-revocation commits and blocked replay.
  - **Completion check**: PostgreSQL + Redis `manage.py test apps.booking.tests.test_capacity_hold_lifecycle_concurrency` passes.

- [x] **T009 [US4]** Add the **P8 Exit Check** suite in `apps/booking/tests/test_p8_exit_check.py` (depends on T006):
  - Real PostgreSQL `TransactionTestCase` proving all P8 roadmap exit criteria:
    1. **End-to-end Event / Training Session workflow** across Dashboard Session + Bearer API (`capacity:read`/`capacity:write`) + signed webhook outbox (`occurrence.*` and `capacity_booking.{held,confirmed,cancelled,expired}`) + workspace audit entries (zero PII, zero events on rollbacks).
    2. **Concurrent final-seat oversell prevention**: 5 concurrent requests (Session + Bearer) contending for `2` seats each when `3` of `5` seats remain -> **exactly 1 winner (`201`)**, 4 losers (`409 capacity_exhausted`), `reserved_quantity == 4 <= 5`.
    3. **Expired hold release & re-booking**: Past-due hold cannot be confirmed (`409`), releases seats atomically via sweep AND lazily on subsequent hold, allowing the final seats to be booked and confirmed cleanly.
  - **Completion check**: PostgreSQL + Redis `manage.py test apps.booking.tests.test_p8_exit_check` passes.

- [x] **T010** Verify DDD layer boundaries across all touched backend files (depends on T007, T008, T009):
  - Confirm `apps/booking/domain/capacity_bookings.py` is stdlib-only, `apps/booking/api/capacity_booking_views.py` imports zero `domain/`/`models`/`infrastructure/`, and `apps/booking/application/` imports zero `apps/catalog/models`, `apps/customers/models`, or `infrastructure/`.

- [x] **T011** Run full backend verification gate (depends on T010):
  - Run `uv run ruff check . && uv run ruff format --check apps/ modora/ tests/ && gitleaks detect --no-git --source . --redact`, `makemigrations --check --dry-run`, OpenAPI + staging contract tests, and full PostgreSQL + Redis `manage.py test apps.booking.tests`.

---

## Phase 5 — User Story 5: Bilingual AR/EN RTL/LTR Confirm & Release/Cancel UI (Frontend Track — Parallel with Backend)

**Goal**: Extend the Capacity Holds API client and bilingual UI with Confirm, Release hold, and `<dialog>`-confirmed Cancel booking actions, live `modora-capacity-updated` sync, `409`/`412` recovery, and full bilingual Training Session Playwright E2E coverage.

- [x] **T012 [P] [US5]** Extend `frontend/src/workspaces/capacityBookingApi.ts` and `frontend/src/i18n/messages.ts`:
  - In `frontend/src/workspaces/capacityBookingApi.ts`: add `"precondition_failed"` to `capacityBookingErrorCodes`, and implement `confirmCapacityBooking` and `cancelCapacityBooking` (`POST` with `{}` body, `X-CSRFToken`, `Modora-Workspace`, optional `If-Match`, optional `Idempotency-Key`, `Accept-Language`).
  - In `frontend/src/i18n/messages.ts`: extend EN/AR `capacityBookingMessages` with Confirm / Release hold / Cancel booking buttons, `<dialog>` confirmation modal copy, `confirmedAt`/`cancelledAt`/`expiredAt` labels, success notices, and `409` expired/invalid transition + `412` stale conflict recovery guidance.
  - **Completion check**: `cd frontend && npm run typecheck` passes.

- [x] **T013 [US5]** Extend `frontend/src/workspaces/WorkspaceCapacityHolds.tsx` (depends on T012):
  - Render explicit row actions: `Confirm` and `Release hold` for `status === "held"`; `Cancel booking` opening an accessible native `<dialog>` confirmation modal for `status === "confirmed"`; zero action buttons for terminal `cancelled`/`expired` rows.
  - Display `confirmed_at` / `cancelled_at` / `expired_at` when present.
  - Send `If-Match: "v<version>"` and per-action retry-safe `Idempotency-Key`; on success refresh holds & occurrences and dispatch `window.dispatchEvent(new Event("modora-capacity-updated"))`; on `409 invalid_state_transition` or `412 precondition_failed` render localized recovery alert and reload live state.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` passes.

- [x] **T014 [US5]** Extend bilingual Playwright E2E tests in `frontend/tests/workspace-capacity-holds.spec.ts` (depends on T013):
  - Cover the complete EN (LTR desktop) and AR (RTL 320px mobile zero horizontal overflow) **Training Session / Event** workflow:
    1. Hold seats -> Confirm hold (`200`, `If-Match` & `Idempotency-Key` sent, seats retained, `confirmed` badge + `confirmed_at` shown).
    2. Hold seats -> Release hold (`200`, `cancelled` badge, remaining seats restored live in both `WorkspaceCapacityHolds` and `WorkspaceOccurrences`).
    3. Cancel a `confirmed` booking via native `<dialog>` confirmation -> restores seats live, terminal `cancelled` row has zero action buttons.
    4. Confirming an expired hold (`409 invalid_state_transition`) and stale transition (`412 precondition_failed`) render localized recovery alerts and refresh live state.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes with **0 failed** across the entire Playwright suite.

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
