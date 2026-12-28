# Tasks: Reserve Quantities with Expiring Holds (P8.02)

**Feature**: `055-capacity-holds`  
**Branch**: `feat/capacity-reservations`  
**Design references**: [spec.md](spec.md) · [data-model.md](data-model.md) · [contracts/capacity-holds.md](contracts/capacity-holds.md) · [plan.md](plan.md)

## Parallel Ownership Rules

- **Backend Track (`backend`)** owns ONLY files under `apps/`, `modora/`, `deploy/`, and `tests/` (`T001`–`T011`).
- **Frontend Track (`frontend`)** owns ONLY files under `frontend/` (`T012`–`T015`).
- **Zero shared files** exist between Backend and Frontend tracks. Both tracks can execute in parallel immediately because every URL, header, query parameter, payload schema, ETag format, and error code is locked in [contracts/capacity-holds.md](contracts/capacity-holds.md).
- **Strict DDD Guardrails**:
  - `apps/booking/domain/capacity_bookings.py` MUST NOT import Django, DRF, Celery, Redis, or cross-app code.
  - `apps/booking/api/capacity_booking_views.py` MUST NOT import `domain/`, ORM `models`, or `infrastructure/`.
  - `apps/booking/application/capacity_bookings.py` MUST NOT import `infrastructure/`, `apps/catalog/models.py`, or `apps/customers/models.py` (use `apps/catalog/application/capacity_offerings.py` and `apps/customers/application/capacity_customers.py` DTO selectors).
  - Zero cross-app ORM ForeignKeys on `CapacityBooking` (`customer_id` is a `UUIDField`).

---

## Phase 1 — RBAC, Events, Pure Domain Rules, Customer Selectors & Persistence (Backend Track)

**Goal**: Register `capacity_bookings:read`/`write` RBAC permissions, `capacity_booking.held` event/audit vocabularies, pure domain validation/TTL rules, strict-DDD customer DTO selectors, and PostgreSQL migrations.

- [x] **T001 [P]** Extend workspace RBAC and audit domain modules in `apps/workspaces/domain/permissions.py`, `apps/workspaces/domain/audit.py`, and `apps/workspaces/domain/support_access.py`:
  - In `apps/workspaces/domain/permissions.py`: add `READ_CAPACITY_BOOKINGS = "capacity_bookings:read"` (`_STAFF_OPERATIONAL`) and `WRITE_CAPACITY_BOOKINGS = "capacity_bookings:write"` (`_STAFF_OPERATIONAL`).
  - In `apps/workspaces/domain/audit.py` and `apps/workspaces/domain/support_access.py`: add `CAPACITY_BOOKING_HELD = "capacity_booking.held"`, `CAPACITY_BOOKING_AUDIT_ACTIONS = frozenset({CAPACITY_BOOKING_HELD})`, and register `CAPACITY_BOOKING_HELD` in `ALLOWED_AUDIT_ACTIONS`.
  - **Completion check**: `uv run python -c "import apps.workspaces.domain.permissions, apps.workspaces.domain.audit, apps.workspaces.domain.support_access"` succeeds with zero Django imports.

- [x] **T002 [P]** Register webhook event and implement pure domain rules + customer selectors in `apps/integrations/domain/webhooks.py`, `apps/integrations/application/events.py`, `apps/booking/domain/capacity_bookings.py`, and `apps/customers/application/capacity_customers.py`:
  - In `apps/integrations/domain/webhooks.py`: add `"capacity_booking.held"` to `ALLOWED_EVENT_TYPES`.
  - In `apps/integrations/application/events.py`: add `record_capacity_booking_event(...)` emitting minimal PII-free `Event` + `WebhookDelivery` outbox records inside the caller's active transaction per [contracts/capacity-holds.md](contracts/capacity-holds.md) §3 (excluding customer PII and occurrence free-text title).
  - In `apps/booking/domain/capacity_bookings.py` (new, pure Python stdlib only): define `CAPACITY_BOOKING_STATUSES`, `CAPACITY_BOOKING_SOURCES`, `MIN_HOLD_QUANTITY = 1`, `MAX_HOLD_QUANTITY = 100_000`, `DEFAULT_HOLD_TTL_MINUTES = 15`, `MIN_HOLD_TTL_MINUTES = 1`, `MAX_HOLD_TTL_MINUTES = 1440`, `HOLD_CREATE_FIELDS`, `format_etag`, `validate_hold_create`, `validate_capacity_booking_status_filter`, and `compute_hold_expiry(now, hold_ttl_minutes, occurrence_starts_at)` (validating `occurrence_starts_at > now` and returning `min(now + timedelta(minutes=hold_ttl_minutes), occurrence_starts_at)`).
  - In `apps/customers/application/capacity_customers.py` (new): implement `CapacityCustomerInfo`, `get_active_capacity_customer(workspace_id, customer_id)`, and O(1) batched `get_capacity_customer_map(workspace_id, customer_ids)` per [data-model.md](data-model.md) §6.
  - **Completion check**: `uv run python -c "import apps.booking.domain.capacity_bookings, apps.customers.application.capacity_customers, apps.integrations.domain.webhooks"` succeeds.

- [x] **T003** Add `CapacityBooking` model, workspace audit constraint update, migrations, and workspace audit helper in `apps/workspaces/models.py`, `apps/workspaces/migrations/0011_capacity_booking_audit.py`, `apps/workspaces/application/audit.py`, `apps/booking/models.py`, and `apps/booking/migrations/0012_capacity_booking.py` (depends on T001, T002):
  - In `apps/workspaces/models.py` + `0011_capacity_booking_audit.py`: expand `WorkspaceAuditEntry.workspace_audit_valid_action` to include `"capacity_booking.held"`.
  - In `apps/workspaces/application/audit.py`: add `record_capacity_booking_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id)` requiring `connection.in_atomic_block`, verifying `action in CAPACITY_BOOKING_AUDIT_ACTIONS`, and rejecting forbidden PII keys (`full_name`, `customer_name`, `title`, `name`, `email`, `phone`, `notes`, `token`).
  - In `apps/booking/models.py` + `0012_capacity_booking.py`: add `CapacityBooking` with all fields, 6 PostgreSQL constraints (`booking_cap_valid_status`, `booking_cap_valid_source`, `booking_cap_positive_quantity`, `booking_cap_status_shape`, `booking_cap_positive_version`, `booking_cap_valid_timestamps`), and 4 indexes (including partial `booking_cap_due_expiry_idx`) per [data-model.md](data-model.md) §1.1.
  - **Completion check**: `uv run python manage.py makemigrations --check --dry-run` passes with zero drift.

**Checkpoint (Phase 1)**: `CapacityBooking` persistence, constraints, partial P8.03 expiry index, pure domain rules, and cross-module customer/workspace/integration primitives are ready.

---

## Phase 2 — Atomic Capacity Hold Service & Wiring (Backend Track)

**Goal**: Implement `CapacityBookingService` with pre-transaction rate-limit & authority/entitlement admission, deterministic locking, conditional atomic capacity increment on `Occurrence`, mandatory caller-scoped `Idempotency-Key`, O(1) batched display enrichment, and fail-closed `ActorScope`.

- [x] **T004 [US1][US2][US3][US4]** Implement `CapacityBookingService` and wire `capacity_booking_service()` in `apps/booking/application/capacity_bookings.py` and `apps/booking/bootstrap.py` (depends on T002, T003):
  - In `apps/booking/application/capacity_bookings.py` (new): implement exceptions (`CapacityBookingNotFound`, `CapacityBookingValidation`, `CapacityExhausted`, `CapacityBookingStateConflict`, `CapacityBookingEntitlementRequired`), frozen DTOs (`CapacityBookingSnapshot`, `CapacityBookingPage`), and `CapacityBookingService(authority, locks, idempotency)` implementing:
    - `list(actor, workspace_id, *, limit=25, cursor=None, filters=None)`: pre-read authority (`READ_CAPACITY_BOOKINGS`/`CAPACITY_READ`) + `CAPACITY_BOOKING` entitlement BEFORE filter/cursor validation, `(created_at ASC, id ASC)` cursor pagination (`SignedCursorCodec("booking.capacity_bookings.cursor")`), filters (`occurrence_id`, `customer_id`, `status`), `select_related("occurrence")` filtered by `scope_location_filter(scope, prefix="occurrence__")`, O(1) batched enrichment via `get_capacity_customer_map` + `get_capacity_display_maps`, and `format_local_instant` for occurrence local times.
    - `read(actor, workspace_id, booking_id)`: authority + entitlement + `ActorScope` check (`404` on out-of-scope or cross-tenant).
    - `create_hold(actor, workspace_id, values, request_id, *, idempotency_key)`:
      1. Inside `with map_booking_dependencies():`, run `_admit_write(actor, workspace_id)` (calling `self.authority.authorize_scoped(..., WRITE_CAPACITY_BOOKINGS, write=True, lock=False, credential_scope=CAPACITY_WRITE)` and `_require_entitlement(workspace_id)`) **BEFORE** validating `idempotency_key` or `values`.
      2. Require `idempotency_key` (if `None` or blank -> raise `CapacityBookingValidation([("idempotency_key", "required")])`; pass through `IdempotencyService` validation) and validate `values` via `validate_hold_create(values)`.
      3. Inside `with transaction.atomic():`: `self.locks.set_timeout()` -> `_authorize_write(actor, workspace_id, lock=True)` -> `_require_entitlement(workspace_id)` -> `self.idempotency.run_atomic(scope, idempotency_key, canonical_payload, _apply)`.
      4. Inside `_apply()`: `lock_occurrence_for_capacity(workspace_id, occurrence_id)` -> `scope_allows_target` check (`404`) -> `get_active_capacity_customer` check (`400`, field `"customer_id"`) -> `occurrence.status == "scheduled"` & `occurrence.starts_at > now` (`409 invalid_state_transition`) -> conditional atomic `Occurrence` update (`reserved_quantity__lte=F("total_capacity") - quantity`, incrementing `reserved_quantity` and `version`, advancing monotonic `updated_at`; if `updated != 1`, raise `CapacityExhausted`) -> create `CapacityBooking(status="held", source="api"|"dashboard", hold_expires_at=compute_hold_expiry(...), version=1)` -> record `capacity_booking.held` event + audit atomically -> return `(201, {"body": ..., "etag": '"v1"'})`.
  - In `apps/booking/bootstrap.py`: add `capacity_booking_service()` using `_booking_authority("modora:booking:capacity_bookings:v1")`, `PostgresLocks()`, and `IdempotencyService()`.
  - **Completion check**: `uv run python -c "from apps.booking.bootstrap import capacity_booking_service; capacity_booking_service()"` succeeds.

---

## Phase 3 — HTTP Endpoints, Session Transport, OpenAPI 3.1.0 & Staging Proxy (Backend Track)

**Goal**: Expose both capacity booking paths / 3 operations via thin HTTP views, wire session transport/CSRF/Origin, publish OpenAPI 3.1.0 (`102` paths / `136` ops), and update staging Nginx routing.

- [x] **T005 [US1][US3][US4]** Implement thin capacity booking API views and routing in `apps/booking/api/capacity_booking_views.py`, `apps/booking/api/urls.py`, and `apps/identity/api/session_transport.py` (depends on T004):
  - In `apps/booking/api/capacity_booking_views.py` (new — import ONLY from `apps.booking.application`, `apps.booking.bootstrap`, `apps.catalog.api.transport`, `apps.catalog.application.ports`, `apps.identity.api.*`, `apps.identity.application.ports`, `apps.integrations.application`, `apps.integrations.api.credentials`, `apps.integrations.bootstrap`, and `modora.api`; NEVER `domain/`, `models`, or `infrastructure/`): implement `capacity_bookings_collection_endpoint` (`GET`/`POST`) and `capacity_booking_detail_endpoint` (`GET`) with dual-channel session + Bearer (`capacity:read`/`capacity:write`), CSRF, `ETag`, required `Idempotency-Key` forwarded into `create_hold` (so authority/entitlement run BEFORE `idempotency_key` validation!), `Idempotent-Replayed: true` (preserving `201` on replay), and bilingual RFC 9457 error mapping (including `409 capacity_exhausted` and `409 invalid_state_transition`) per [contracts/capacity-holds.md](contracts/capacity-holds.md) §4.
  - In `apps/booking/api/urls.py`: register `capacity_bookings` and `capacity_bookings/<uuid:booking_id>`.
  - In `apps/identity/api/session_transport.py`: add `path == "/v1/capacity_bookings" or path.startswith("/v1/capacity_bookings/")` to `is_catalog_path(path)`.
  - **Completion check**: `uv run python -c "import apps.booking.api.capacity_booking_views, apps.booking.api.urls"` succeeds.

- [x] **T006 [US1][US4]** Update OpenAPI 3.1.0, staging Nginx proxy, and contract tests in `modora/api/openapi.py`, `deploy/staging/nginx.conf`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py` (depends on T005):
  - In `modora/api/openapi.py`: add schemas `CapacityBooking`, `CapacityBookingCreateRequest`, `CapacityBookingPage`, and register `/v1/capacity_bookings` (`GET`, `POST`) and `/v1/capacity_bookings/{id}` (`GET`) under tag `"booking"` per [contracts/capacity-holds.md](contracts/capacity-holds.md).
  - In `tests/test_openapi_contract.py`: add `/v1/capacity_bookings` and `/v1/capacity_bookings/{id}` to `EXPECTED_METHODS`, update expected counts to `102` paths and `136` operations, and add a targeted assertion verifying `CapacityBooking` schema properties and query parameters.
  - In `deploy/staging/nginx.conf` and `tests/test_staging_contract.py`: add `capacity_bookings` to the private `/v1/...` proxy regex block and assert `/v1/capacity_bookings` and `/v1/capacity_bookings/{id}` match.
  - **Completion check**: `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

---

## Phase 4 — Backend Verification Suite (Backend Track)

**Goal**: Prove pure domain rules, authority/entitlement/rate-limit admission ordering, `ActorScope` isolation, O(1) query count, dual-channel contracts, PII-free events/audits, and real PostgreSQL oversell-prevention concurrency.

- [x] **T007 [P] [US1]** Add pure domain policy tests in `apps/booking/tests/test_capacity_booking_policy.py` (depends on T002):
  - Test `validate_hold_create` (strict allowed keys, canonical UUIDs, `quantity` bounds `1..100000`, bool rejection, `hold_ttl_minutes` default `15` and bounds `1..1440`), `validate_capacity_booking_status_filter`, and `compute_hold_expiry` (normal TTL, clamping to `occurrence.starts_at`, and rejecting `occurrence.starts_at <= now`).
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/booking/tests/test_capacity_booking_policy.py` passes.

- [x] **T008 [P] [US1][US3][US4]** Add comprehensive PostgreSQL API, RBAC, entitlement, admission ordering, `ActorScope`, O(1) query-count, dual-channel, idempotency, webhook, and audit tests in `apps/booking/tests/test_capacity_bookings.py` (depends on T006):
  - Authority & entitlement BEFORE validation: unauthenticated (`401`), foreign workspace (`404`), unentitled owner (`403 entitlement_required`), and mocked `ProviderAdmission.admit("write", ...)` (`429 rate_limited`) all fire even when `Idempotency-Key` is missing or body is `{}`.
  - Hold creation & reads via Session (owner + staff) AND Bearer (`capacity:read` / `capacity:write`): default 15m TTL, custom TTL, clamping `hold_expires_at <= occurrence.starts_at`, `Occurrence.reserved_quantity` and `Occurrence.version` increment (verifying stale `PATCH /v1/occurrences/{id}` returns `412` and reducing `total_capacity < reserved_quantity` returns `409 conflict` and cancelling occurrence returns `409`), `409 capacity_exhausted` on insufficient seats, `409 invalid_state_transition` on `closed`/`cancelled`/past occurrence, `400 validation_error` on missing `Idempotency-Key` or inactive/foreign `customer_id`, repeat holds by the same customer with distinct keys, mandatory `Idempotency-Key` replay (`201` + `Idempotent-Replayed: true` without double-incrementing seats) and mismatch (`409 idempotency_key_reused`), missing/unrelated Bearer scope (`403 permission_denied`), cross-tenant isolation (`404`), bilingual EN/AR Problem Details, cursor pagination & filters (`occurrence_id`, `customer_id`, `status`).
  - **O(1) query-count guard**: assert identical query count on `GET /v1/capacity_bookings` for 1 hold vs 15 holds across multiple occurrences and customers.
  - **`ActorScope` enforcement**: branch- and department-scoped `receptionist`/`provider` can hold and read ONLY on in-scope occurrences (`404` on out-of-scope occurrences/bookings, fail-closed `404` when assigned branch/department is archived).
  - **Transactional outbox & audit verification**: `capacity_booking.held` event and `WorkspaceAuditEntry` committed atomically with zero PII (`customer_name`, `full_name`, `email`, `phone`, `notes`, `title` excluded); failed/rolled-back holds record zero events, zero audit rows, and zero completed idempotency records.
  - **Completion check**: PostgreSQL + Redis `manage.py test apps.booking.tests.test_capacity_bookings` passes.

- [x] **T009 [US2]** Add real PostgreSQL `TransactionTestCase` concurrency tests in `apps/booking/tests/test_capacity_hold_concurrency.py` (depends on T006):
  - **Race 1 (Concurrent oversell prevention on final seats)**: `Occurrence(total_capacity=5)` with 4 parallel threads each requesting `quantity=2` with distinct `Idempotency-Key`s -> exactly two `201` and two `409 capacity_exhausted`, final `Occurrence.reserved_quantity == 4`, 2 `CapacityBooking` rows, 2 `capacity_booking.held` events, 2 audit entries.
  - **Race 2 (Concurrent same-key idempotent retry)**: 3 parallel threads submitting identical hold payload with the SAME `Idempotency-Key` -> `Occurrence.reserved_quantity` incremented exactly ONCE, 1 `CapacityBooking` row, 1 `capacity_booking.held` event, 1 audit entry, and subsequent replay returns `201` + `Idempotent-Replayed: true`.
  - **Race 3 (Concurrent Bearer credential revocation vs hold write & replay)**: Revoking a `capacity:write` credential concurrently with a hold write permits zero post-revocation commits, and a revoked credential cannot replay a prior `Idempotency-Key`.
  - **Completion check**: PostgreSQL + Redis `manage.py test apps.booking.tests.test_capacity_hold_concurrency` passes.

- [x] **T010** Verify DDD layer boundaries across all touched backend files (depends on T007, T008, T009):
  - Confirm `apps/booking/domain/capacity_bookings.py` is stdlib-only, `apps/booking/api/capacity_booking_views.py` imports zero `domain/`/`models`/`infrastructure/`, and `apps/booking/application/capacity_bookings.py` imports zero `apps/catalog/models`, `apps/customers/models`, or `infrastructure/`.

- [x] **T011** Run full backend verification gate (depends on T010):
  - Run `uv run ruff check . && uv run ruff format --check apps/ modora/ tests/ && gitleaks detect --no-git --source . --redact`, `makemigrations --check --dry-run`, OpenAPI + staging contract tests, and PostgreSQL + Redis `manage.py test` across `apps.booking.tests` (all suites including P8.01 + P8.02).

---

## Phase 5 — User Story 5: Bilingual AR/EN RTL/LTR Capacity Holds UI (Frontend Track — Parallel with Backend)

**Goal**: Deliver the Capacity Holds API client, bilingual AR/EN RTL/LTR hold creation & active holds panel, live sync with `WorkspaceOccurrences`, `WorkspacePage` integration for owners and staff, mock route updates, and Playwright E2E coverage.

- [x] **T012 [P] [US5]** Create `frontend/src/workspaces/capacityBookingApi.ts` and add bilingual messages in `frontend/src/i18n/messages.ts`:
  - In `frontend/src/workspaces/capacityBookingApi.ts` (new): define `CapacityBookingStatus`, `CapacityBookingSource`, `CapacityBookingRecord`, `CapacityBookingPage`, `CapacityBookingCreatePayload`, `CapacityBookingApiError`, and implement `listCapacityBookings`, `getCapacityBooking`, `createCapacityHold` (mandatory `Idempotency-Key`, CSRF, `Modora-Workspace`, `Accept-Language`, defensive `results` normalization).
  - In `frontend/src/i18n/messages.ts`: add complete EN/AR `capacityBookingMessages` (headings, empty state, entitlement disabled notice, no-scheduled-occurrences / no-active-customers hints, form labels/validation, TTL label, seat availability counter, status labels `held`/`confirmed`/`expired`/`cancelled`, hold expiry display, filters, pagination, `409 capacity_exhausted` / `409 invalid_state_transition` / `429`/`503` recovery guidance).
  - **Completion check**: `cd frontend && npm run typecheck` passes.

- [x] **T013 [P] [US5]** Build `frontend/src/workspaces/WorkspaceCapacityHolds.tsx` (depends on T012):
  - Implement bilingual EN/AR RTL/LTR component accepting `{ locale, workspace }`:
    - Gracefully render localized entitlement-disabled notice on `403 entitlement_required` (NEVER dispatching `workspace-authority-lost`).
    - Dispatch `workspace-authority-lost` ONLY on real API `401 authentication_required` or `404 not_found`.
    - Load scheduled occurrences (`listOccurrences(..., { status: "scheduled" })`), active customers (`listCustomers(..., { isActive: true })`), and paginated capacity bookings (`listCapacityBookings(...)`).
    - Hold form: occurrence selector (localized title/service, local time + time zone, live `remaining_capacity / total_capacity`), customer selector, `quantity` integer (`>= 1`), optional `hold_ttl_minutes` (`1..1440`, default `15`).
    - Maintain a stable per-attempt `Idempotency-Key` preserved across `429`/`503` retries and reset immediately whenever any form field changes (`occurrenceId`, `customerId`, `quantity`, `holdTtlMinutes`).
    - On `201`: refresh holds & occurrences, dispatch `window.dispatchEvent(new Event("modora-capacity-updated"))`, and render localized confirmation with quantity and formatted `hold_expires_at`.
    - On `409 capacity_exhausted` / `409 invalid_state_transition`: show localized recovery alert and refresh occurrences to display live remaining capacity.
    - Holds list: filters (`occurrence_id`, `status`), cursor pagination (`Previous`/`Next`), customer name, occurrence label + local time, reserved `quantity`, status badge, formatted `hold_expires_at`, and live remaining/total seats.
  - **Completion check**: `cd frontend && npm run typecheck && npm run lint` passes.

- [x] **T014 [US5]** Wire live refresh in `frontend/src/workspaces/WorkspaceOccurrences.tsx` and mount `WorkspaceCapacityHolds` in `frontend/src/workspaces/WorkspacePage.tsx` (depends on T013):
  - In `frontend/src/workspaces/WorkspaceOccurrences.tsx`: subscribe to `window.addEventListener("modora-capacity-updated", ...)` to reload occurrences cleanly when holds change `reserved_quantity` / `remaining_capacity`.
  - In `frontend/src/workspaces/WorkspacePage.tsx`: mount `<WorkspaceCapacityHolds key={"capacity-holds:" + workspace.id + ":" + session.account.email} locale={locale} workspace={workspace.id} />` for owners (after `WorkspaceOccurrences`) and `<WorkspaceCapacityHolds key={"staff-capacity-holds:" + staffContext.workspace.id + ":" + session.account.email} locale={locale} workspace={staffContext.workspace.id} />` for active staff members.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` passes.

- [x] **T015 [US5]** Update catch-all Playwright route mocks and add bilingual Playwright E2E suite in `frontend/tests/workspace-schedule.spec.ts`, `frontend/tests/workspace-resources.spec.ts`, `frontend/tests/workspace-resource-reservations.spec.ts`, `frontend/tests/workspace-occurrences.spec.ts`, and `frontend/tests/workspace-capacity-holds.spec.ts` (depends on T014):
  - Add `case "/v1/capacity_bookings":` returning an empty page (`{ results: [], next: null, previous: null }`) to catch-all `**/v1/**` mocks in `workspace-schedule.spec.ts`, `workspace-resources.spec.ts`, `workspace-resource-reservations.spec.ts`, and `workspace-occurrences.spec.ts` (and any other catch-all spec discovered by `npm run test:e2e`).
  - In `frontend/tests/workspace-capacity-holds.spec.ts` (new): cover EN (LTR desktop) and AR (RTL, 320px mobile with zero horizontal overflow + desktop):
    1. `403 entitlement_required` renders localized entitlement notice without authority-loss concealment.
    2. Owner holds `3` seats with TTL `20m` (asserting `Idempotency-Key` header, live remaining capacity update in both `WorkspaceCapacityHolds` and `WorkspaceOccurrences`, transient `503` retry preserving the same key, and field edit resetting the key), recovers from `409 capacity_exhausted` and `409 invalid_state_transition`, filters by `occurrence_id`/`status`, and paginates.
    3. Scoped staff member places a hold on an in-scope occurrence and conceals immediately on `404` authority loss.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes with **0 failed** across the entire Playwright suite.

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
