# Implementation Plan: Confirm, Expire or Release Seats Atomically & P8 Exit Check (P8.03)

**Branch**: `feat/capacity-reservations`  
**Milestone**: P8.03 + P8 Exit Check  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md) · **Contracts**: [contracts/capacity-hold-lifecycle.md](contracts/capacity-hold-lifecycle.md) · **Tasks**: [tasks.md](tasks.md)

## Technical Context

- **Backend**: Python 3.12, Django, PostgreSQL, Redis, Celery/Beat
- **Frontend**: React 19, TypeScript, Vite, Playwright E2E (EN/AR, LTR/RTL)
- **Additive migrations**: `apps/workspaces/0012_capacity_booking_lifecycle_audit.py` expands the audit action constraint. `apps/booking/0015_capacity_release_watermark.py` adds the nullable release cutoff and scoped partial expiry index while retaining existing booking states and constraints. Switch the web and worker capacity writers together so legacy expiry code cannot release accounted seats again.
- **Zero circular imports**: Dedicated `apps/booking/application/capacity_expiry.py` owns `expire_due_holds_for_occurrence` and `CapacityHoldExpiryService`, imported cleanly by both `occurrences.py` and `capacity_bookings.py`.

## Architectural & Security Guardrails

- **Strict DDD boundaries (zero violations)**:
  - `apps/booking/domain/capacity_bookings.py` imports ONLY Python stdlib (`__future__`, `datetime`, `re`, `uuid`).
  - `apps/booking/api/capacity_booking_views.py` NEVER imports `domain/`, ORM `models`, or `infrastructure/`.
  - `apps/booking/application/` NEVER imports `infrastructure/`, `apps/catalog/models.py`, or `apps/customers/models.py`.
- **Global deadlock-free lock order**:
  `SET LOCAL lock_timeout` -> `Workspace` -> `Membership`/`ApiCredential` -> `IdempotencyRecord` -> `Occurrence` (`SELECT ... FOR UPDATE`) -> `CapacityBooking` (`SELECT ... FOR UPDATE ORDER BY id ASC`).
- **Pre-transaction admission & lock-time revocation safety**:
  - `confirm` and `cancel` run `_admit_write` (auth, RBAC/Bearer scope, Redis session write rate limiting, `capacity_booking` entitlement) **before** `If-Match` or empty-body validation.
  - Inside `transaction.atomic()`, `_authorize_write(..., lock=True)` runs **before** `IdempotencyService.run_atomic(...)` so concurrently revoked callers cannot commit or replay prior responses.
- **Reads never mutate or emit events**: Lazy expiry runs ONLY inside write transactions (`create_hold`, `OccurrenceService.transition("cancel")`, `OccurrenceService.update` when reducing `total_capacity < reserved_quantity`), NEVER on `GET`.

---

## Backend Layered Design

### 1. Workspaces Audit Actions (`apps/workspaces/`)

- **`apps/workspaces/domain/audit.py`** & **`apps/workspaces/domain/support_access.py`**:
  - Add `CAPACITY_BOOKING_CONFIRMED = "capacity_booking.confirmed"`, `CAPACITY_BOOKING_CANCELLED = "capacity_booking.cancelled"`, and `CAPACITY_BOOKING_EXPIRED = "capacity_booking.expired"` to `CAPACITY_BOOKING_AUDIT_ACTIONS` and `ALLOWED_AUDIT_ACTIONS`.
- **`apps/workspaces/models.py`** & **`apps/workspaces/migrations/0012_capacity_booking_lifecycle_audit.py`**:
  - Expand `WorkspaceAuditEntry.workspace_audit_valid_action` to include `"capacity_booking.confirmed"`, `"capacity_booking.cancelled"`, and `"capacity_booking.expired"`.

### 2. Integrations Event Types (`apps/integrations/`)

- **`apps/integrations/domain/webhooks.py`**:
  - Add `"capacity_booking.confirmed"`, `"capacity_booking.cancelled"`, and `"capacity_booking.expired"` to `ALLOWED_EVENT_TYPES`.
- **`apps/integrations/application/events.py`**:
  - Extend `record_capacity_booking_event(...)` with optional keyword parameters `previous_status=None`, `confirmed_at=None`, `cancelled_at=None`, `expired_at=None` (100% backward-compatible with P8.02 callers), emitting PII-free `data` per [contracts/capacity-hold-lifecycle.md](contracts/capacity-hold-lifecycle.md) §2.

### 3. Booking Lifecycle, Atomic Expiry & Celery Beat (`apps/booking/` + `modora/`)

- **`apps/booking/domain/capacity_bookings.py`**:
  - Add `CAPACITY_BOOKING_ACTIONS = ("confirm", "cancel")`, `SYSTEM_ACTOR_ID = UUID(int=0)`, `ETAG_PATTERN`, `parse_etag(raw)`, `is_hold_expired(status, hold_expires_at, now)`, `can_confirm_hold(status, hold_expires_at, now)`, and `can_cancel_booking(status, hold_expires_at, now)` (all stdlib-only).
- **`apps/booking/application/capacity_expiry.py` (new — avoids circular imports between `occurrences.py` and `capacity_bookings.py`)**:
  - `expire_due_holds_for_occurrence(occurrence: Occurrence, *, now: datetime | None = None, batch_size: int = 100) -> int`:
    - Requires `connection.in_atomic_block`.
    - Locks at most `batch_size + 1` due held bookings in expiry order. The extra row detects a backlog while limiting persisted transitions to `batch_size`.
    - Applies guarded conditional updates on each due booking (`status="held", hold_expires_at__lte=now, version=row.version` -> `status="expired", expired_at=now, version=F("version")+1, updated_at=monotonic_now`).
    - With a backlog, aggregates newly due quantities through the scoped index and updates the release cutoff and reserved quantity together. The loaded occurrence mirrors both fields. Batches that finalize previously accounted rows leave their seats released.
    - Records one `capacity_booking.expired` outbox event (`actor_type="system"`, `actor_id=SYSTEM_ACTOR_ID`, `request_id=None`) and one `capacity_booking.expired` workspace audit entry per expired booking inside the same transaction.
  - `CapacityHoldExpiryService(locks)`:
    - `sweep(now: datetime | None = None, *, batch_size: int = 50, max_batches: int = 10) -> int`: queries up to `batch_size` due `(workspace_id, occurrence_id)` pairs using partial index `booking_cap_due_expiry_idx`, deduplicates occurrence IDs, and for each runs a short `with transaction.atomic():` (`locks.set_timeout()` -> `Occurrence.objects.select_for_update()` -> `expire_due_holds_for_occurrence(...)`), looping up to `max_batches` while progress is made.
- **`apps/booking/application/capacity_bookings.py`**:
  - Add `StaleCapacityBooking` exception.
  - Update `create_hold`: after authorization and occurrence checks, expire all newly due capacity before checking `reserved_quantity + quantity <= total_capacity`. Commit system expiry and release the request's idempotency claim if capacity remains insufficient.
  - Add `confirm(actor, workspace_id, booking_id, request_id, *, expected_etag=None, idempotency_key=None) -> tuple[CapacityBookingSnapshot, bool]`:
    - Pre-transaction `_admit_write` -> parse optional `If-Match` -> locked `transaction.atomic()` (`_authorize_write` -> optional `IdempotencyService.run_atomic` -> lookup `occurrence_id` -> lock `Occurrence` FIRST -> `ActorScope` `404` -> lock `CapacityBooking` SECOND -> check optional `If-Match` `412` -> check `can_confirm_hold(booking.status, booking.hold_expires_at, now)` else `409 invalid_state_transition` -> guarded update `status="confirmed", confirmed_at=now, version+=1` -> record `capacity_booking.confirmed` event + audit -> return `200` snapshot).
  - Add `cancel(actor, workspace_id, booking_id, request_id, *, expected_etag=None, idempotency_key=None) -> tuple[CapacityBookingSnapshot, bool]`:
    - Pre-transaction `_admit_write` -> parse optional `If-Match` -> locked `transaction.atomic()` (`_authorize_write` -> optional `IdempotencyService.run_atomic` -> lookup `occurrence_id` -> lock `Occurrence` FIRST -> `ActorScope` `404` -> lock `CapacityBooking` SECOND -> check optional `If-Match` `412` -> check `can_cancel_booking(booking.status, booking.hold_expires_at, now)` else `409 invalid_state_transition` -> guarded `CapacityBooking` update `status="cancelled", cancelled_at=now, version+=1` -> guarded `Occurrence` update `reserved_quantity -= booking.quantity, version+=1` -> record `capacity_booking.cancelled` event + audit -> return `200` snapshot).
- **`apps/booking/application/occurrences.py`**:
  - In `transition(..., action="cancel")`: after locking `Occurrence` and verifying status, invoke `expire_due_holds_for_occurrence(occurrence, now=now)` before checking `if occurrence.reserved_quantity > 0: raise OccurrenceStateConflict`.
  - In `update(...)`: if `"total_capacity"` is being reduced below `occurrence.reserved_quantity`, invoke `expire_due_holds_for_occurrence(occurrence, now=now)` before checking `if new_total_capacity < occurrence.reserved_quantity: raise OccurrenceConflict`.
- **`apps/booking/bootstrap.py`**, **`apps/booking/tasks.py`**, **`modora/settings.py`**:
  - Add `capacity_hold_expiry_service()` in `apps/booking/bootstrap.py`.
  - Add `@shared_task(name="booking.sweep_expired_capacity_holds", ignore_result=True)` in `apps/booking/tasks.py`.
  - Add `"booking-capacity-hold-expiry-sweep"` (`schedule: 30.0`, `options: {"expires": 28}`) to `CELERY_BEAT_SCHEDULE` in `modora/settings.py`.
- **`apps/booking/api/capacity_booking_views.py`** & **`apps/booking/api/urls.py`**:
  - Add `capacity_booking_action_endpoint(request, booking_id, action)` (`POST`, strict `{}` JSON body, dual-channel Session + Bearer `capacity:write`, optional `If-Match` + `Idempotency-Key`, maps `StaleCapacityBooking` -> `412 precondition_failed`).
  - Register `capacity_bookings/<uuid:booking_id>/confirm` (`{"action": "confirm"}`) and `capacity_bookings/<uuid:booking_id>/cancel` (`{"action": "cancel"}`) in `apps/booking/api/urls.py`.
- **`modora/api/openapi.py`**, **`tests/test_openapi_contract.py`**, **`tests/test_staging_contract.py`**:
  - Register `POST /v1/capacity_bookings/{id}/confirm` (`confirmCapacityBooking`) and `POST /v1/capacity_bookings/{id}/cancel` (`cancelCapacityBooking`) in `modora/api/openapi.py` (`104` paths / `138` operations).
  - Update `tests/test_openapi_contract.py` (`104` paths / `138` operations) and assert `/v1/capacity_bookings/{id}/confirm` and `/v1/capacity_bookings/{id}/cancel` match `deploy/staging/nginx.conf` in `tests/test_staging_contract.py`.

---

## Frontend Layered Design (`frontend/src/` + `frontend/tests/`)

- **`frontend/src/workspaces/capacityBookingApi.ts`**:
  - Add `"precondition_failed"` to `capacityBookingErrorCodes`.
  - Add `confirmCapacityBooking(locale, workspace, bookingId, { etag?, idempotencyKey?, signal? })` and `cancelCapacityBooking(locale, workspace, bookingId, { etag?, idempotencyKey?, signal? })` sending `POST` with `{}` JSON body, `X-CSRFToken`, `Modora-Workspace`, optional `If-Match`, optional `Idempotency-Key`, and `Accept-Language`.
- **`frontend/src/workspaces/WorkspaceCapacityHolds.tsx`**:
  - Add row actions:
    - `status === "held"`: **Confirm** button + **Release hold** button (sending `If-Match: "v<version>"` and a per-action retry-safe `Idempotency-Key`).
    - `status === "confirmed"`: **Cancel booking** button opening an accessible native `<dialog>` confirmation modal.
    - `status === "cancelled" | "expired"`: terminal badge, zero action buttons.
  - Show `confirmed_at` / `cancelled_at` / `expired_at` when populated.
  - On confirm or cancel success: reload bookings & occurrences, dispatch `window.dispatchEvent(new Event("modora-capacity-updated"))`, and display localized success feedback.
  - On `409 invalid_state_transition` (expired/already-transitioned) or `412 precondition_failed` (stale version): render clear localized recovery alert and refresh bookings & occurrences.
- **`frontend/src/i18n/messages.ts`**:
  - Extend EN/AR `capacityBookingMessages` with Confirm / Release / Cancel labels, `<dialog>` modal copy, lifecycle timestamp labels, success notices, and `409`/`412` recovery messages.
- **`frontend/tests/workspace-capacity-holds.spec.ts`**:
  - Extend Playwright E2E coverage (EN LTR desktop + AR RTL 320px mobile zero horizontal overflow) for the complete Training Session / Event workflow: hold -> confirm (seats retained, `If-Match` + `Idempotency-Key`), hold -> release (seats restored live in both panels), cancel confirmed booking via `<dialog>` (seats restored, terminal row has no buttons), and `409` expired / `412` stale conflict recovery.

---

## Disjoint Parallel File Ownership Map (Zero Overlap)

### Backend Track (`backend`)
- `apps/workspaces/domain/audit.py`
- `apps/workspaces/domain/support_access.py`
- `apps/workspaces/models.py`
- `apps/workspaces/migrations/0012_capacity_booking_lifecycle_audit.py` *(new)*
- `apps/integrations/domain/webhooks.py`
- `apps/integrations/application/events.py`
- `apps/booking/domain/capacity_bookings.py`
- `apps/booking/application/capacity_expiry.py` *(new)*
- `apps/booking/application/capacity_bookings.py`
- `apps/booking/application/occurrences.py`
- `apps/booking/bootstrap.py`
- `apps/booking/tasks.py`
- `apps/booking/api/capacity_booking_views.py`
- `apps/booking/api/urls.py`
- `modora/settings.py`
- `modora/api/openapi.py`
- `apps/booking/tests/test_capacity_booking_policy.py`
- `apps/booking/tests/test_capacity_bookings.py`
- `apps/booking/tests/test_capacity_hold_lifecycle_concurrency.py` *(new)*
- `apps/booking/tests/test_p8_exit_check.py` *(new)*
- `tests/test_openapi_contract.py`
- `tests/test_staging_contract.py`

### Frontend Track (`frontend`)
- `frontend/src/workspaces/capacityBookingApi.ts`
- `frontend/src/workspaces/WorkspaceCapacityHolds.tsx`
- `frontend/src/i18n/messages.ts`
- `frontend/tests/workspace-capacity-holds.spec.ts`

---

## Verification Commands

1. **Migrations & Model Drift**:
   - `uv run python manage.py makemigrations --check --dry-run`
2. **Targeted P8.03 & P8 Exit Check Backend Tests**:
   - `uv run pytest -p no:cacheprovider apps/booking/tests/test_capacity_booking_policy.py tests/test_openapi_contract.py tests/test_staging_contract.py`
   - PostgreSQL 17 + ephemeral Redis `manage.py test apps.booking.tests.test_capacity_booking_policy apps.booking.tests.test_capacity_bookings apps.booking.tests.test_capacity_hold_concurrency apps.booking.tests.test_capacity_hold_lifecycle_concurrency apps.booking.tests.test_p8_exit_check`
3. **Full Backend Regression & Security Gate**:
   - `uv run ruff check . && uv run ruff format --check apps/ modora/ tests/ && gitleaks detect --no-git --source . --redact`
   - Full `apps.booking.tests` on PostgreSQL 17 + ephemeral Redis
4. **Frontend Quality & Full Playwright E2E Gate**:
   - `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e`
