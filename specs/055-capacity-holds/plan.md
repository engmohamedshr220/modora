# Implementation Plan: Reserve Quantities with Expiring Holds (P8.02)

**Branch**: `feat/capacity-reservations`  
**Milestone**: P8.02  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md) · **Contracts**: [contracts/capacity-holds.md](contracts/capacity-holds.md) · **Tasks**: [tasks.md](tasks.md)

## Technical Context

- **Backend**: Python 3.12, Django, PostgreSQL, Redis, Celery
- **Frontend**: React 19, TypeScript, Vite, Playwright E2E (EN/AR, LTR/RTL)
- **Architectural style**: Modora Modular Monolith with strict layered DDD (`domain/` stdlib-only pure Python, `application/` use cases & transactions & scoped selectors, `infrastructure/` Redis/locks adapters, `api/` thin HTTP transport, `bootstrap.py` wiring, `models.py`/`migrations/` persistence).
- **Zero unresolved ambiguities**: Every field, PostgreSQL constraint, index, migration, RBAC permission, credential scope, hold TTL clamping rule, lock order, idempotency scope, endpoint, event payload, audit entry, OpenAPI delta, and file owner is locked across this plan, [data-model.md](data-model.md), and [contracts/capacity-holds.md](contracts/capacity-holds.md).

## Architectural & Security Guardrails

- **Strict DDD boundaries (zero violations)**:
  - `apps/booking/domain/capacity_bookings.py` imports ONLY Python stdlib (zero Django, DRF, Celery, Redis, or cross-app imports).
  - `apps/booking/api/capacity_booking_views.py` NEVER imports `domain/`, ORM `models`, or `infrastructure/` directly.
  - `apps/booking/application/capacity_bookings.py` NEVER imports `infrastructure/`, `apps/catalog/models.py`, or `apps/customers/models.py`. It crosses module boundaries strictly through public application interfaces:
    - `apps/catalog/application/capacity_offerings.py`: `get_capacity_display_maps`
    - `apps/customers/application/capacity_customers.py`: `get_active_capacity_customer`, `get_capacity_customer_map`
    - `apps/workspaces/application/permissions.py`: `scope_allows_target`, `scope_location_filter`
    - `apps/workspaces/application/entitlements.py`: `require_module_access`
    - `apps/workspaces/application/audit.py`: `record_capacity_booking_audit`
    - `apps/integrations/application/events.py`: `record_capacity_booking_event`
    - `apps/integrations/application/idempotency.py`: `IdempotencyService`, `IdempotencyScope`
  - Zero cross-app ORM ForeignKeys on `CapacityBooking` (`customer_id` is a strict-DDD `UUIDField`; `occurrence` is a same-app FK within `apps/booking`).
- **Pre-transaction admission & authority-before-validation ordering**:
  - In `CapacityBookingService.create_hold`, run `_admit_write(actor, workspace_id)` (checking session/Bearer auth, RBAC `capacity_bookings:write` or Bearer scope `capacity:write`, Redis session write rate limiting, and `capacity_booking` entitlement) **BEFORE** checking `Idempotency-Key` presence/format or request body validation.
  - Inside `transaction.atomic()`, re-verify locked authority (`lock=True`) and entitlement **BEFORE** `IdempotencyService.run_atomic(...)` so concurrently revoked credentials/memberships can neither commit nor replay prior responses.
- **P8.03 forward compatibility (zero schema churn)**:
  - `CapacityBooking` includes the full 4-state lifecycle enum (`held`, `confirmed`, `expired`, `cancelled`), nullable `confirmed_at`/`cancelled_at`/`expired_at` timestamps, shape-enforcing `booking_cap_status_shape` constraint, and partial expiry index `booking_cap_due_expiry_idx` so P8.03 adds confirm/release/expiry transitions with zero migrations on `CapacityBooking`.

---

## Backend Layered Design

### 1. Workspaces RBAC & Audit (`apps/workspaces/`)

- **`apps/workspaces/domain/permissions.py`**:
  - Add `READ_CAPACITY_BOOKINGS = "capacity_bookings:read"` (`_STAFF_OPERATIONAL`: `owner`, `receptionist`, `provider`).
  - Add `WRITE_CAPACITY_BOOKINGS = "capacity_bookings:write"` (`_STAFF_OPERATIONAL`: `owner`, `receptionist`, `provider`).
- **`apps/workspaces/domain/audit.py`** & **`apps/workspaces/domain/support_access.py`**:
  - Add `CAPACITY_BOOKING_HELD = "capacity_booking.held"` and `CAPACITY_BOOKING_AUDIT_ACTIONS = frozenset({CAPACITY_BOOKING_HELD})`.
  - Register `CAPACITY_BOOKING_HELD` in `ALLOWED_AUDIT_ACTIONS` in `support_access.py`.
- **`apps/workspaces/models.py`** & **`apps/workspaces/migrations/0011_capacity_booking_audit.py`**:
  - Expand `WorkspaceAuditEntry.workspace_audit_valid_action` to allow `"capacity_booking.held"`.
- **`apps/workspaces/application/audit.py`**:
  - Add `record_capacity_booking_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id)` requiring `connection.in_atomic_block`, verifying `action in CAPACITY_BOOKING_AUDIT_ACTIONS`, rejecting forbidden PII keys (`full_name`, `customer_name`, `title`, `name`, `email`, `phone`, `notes`, `token`), and writing `WorkspaceAuditEntry`.

### 2. Integrations Event Registration (`apps/integrations/`)

- **`apps/integrations/domain/webhooks.py`**:
  - Add `"capacity_booking.held"` to `ALLOWED_EVENT_TYPES`.
- **`apps/integrations/application/events.py`**:
  - Add `record_capacity_booking_event(...)` emitting minimal PII-free `Event` + `WebhookDelivery` outbox records inside the caller's active transaction per [contracts/capacity-holds.md](contracts/capacity-holds.md) §3 (strictly excluding customer name/email/phone/notes and occurrence title).

### 3. Customers Strict-DDD Selectors (`apps/customers/`)

- **`apps/customers/application/capacity_customers.py` (new, read-only public selector module — zero customer migrations)**:
  - Frozen dataclass `CapacityCustomerInfo(id: UUID, workspace_id: UUID, full_name: str, is_active: bool)`.
  - `get_active_capacity_customer(workspace_id, customer_id) -> CapacityCustomerInfo | None`.
  - `get_capacity_customer_map(workspace_id, customer_ids) -> dict[UUID, CapacityCustomerInfo]` (O(1) single batched query).

### 4. Booking Capacity Holds Module (`apps/booking/`)

- **`apps/booking/domain/capacity_bookings.py` (new, pure Python — zero Django/DRF/Redis/Celery/cross-app imports)**:
  - Constants:
    - `CAPACITY_BOOKING_STATUSES = ("held", "confirmed", "expired", "cancelled")`
    - `CAPACITY_BOOKING_SOURCES = ("dashboard", "api", "public")`
    - `MIN_HOLD_QUANTITY = 1`, `MAX_HOLD_QUANTITY = 100_000`
    - `DEFAULT_HOLD_TTL_MINUTES = 15`, `MIN_HOLD_TTL_MINUTES = 1`, `MAX_HOLD_TTL_MINUTES = 1440`
    - `HOLD_CREATE_FIELDS = frozenset({"occurrence_id", "customer_id", "quantity", "hold_ttl_minutes"})`
  - Pure functions:
    - `format_etag(version: int) -> str`
    - `validate_hold_create(data) -> tuple[dict, list[tuple[str, str]]]` (validates strict allowed keys, canonical UUIDs for `occurrence_id` & `customer_id`, strict `int` `quantity` in `1..100000`, optional strict `int` `hold_ttl_minutes` in `1..1440` defaulting to `15`)
    - `validate_capacity_booking_status_filter(raw) -> str`
    - `compute_hold_expiry(now: datetime, hold_ttl_minutes: int, occurrence_starts_at: datetime) -> datetime` (validates `occurrence_starts_at > now`, returns `min(now + timedelta(minutes=hold_ttl_minutes), occurrence_starts_at)`)
- **`apps/booking/models.py`** & **`apps/booking/migrations/0012_capacity_booking.py`**:
  - Add `CapacityBooking` with all fields, 6 constraints, and 4 indexes (including partial `booking_cap_due_expiry_idx`) per [data-model.md](data-model.md) §1.1.
- **`apps/booking/application/capacity_bookings.py` (new)**:
  - Exceptions: `CapacityBookingNotFound`, `CapacityBookingValidation`, `CapacityExhausted`, `CapacityBookingStateConflict`, `CapacityBookingEntitlementRequired`.
  - Frozen DTOs: `CapacityBookingSnapshot(body: dict, etag: str)`, `CapacityBookingPage(results: list[dict], next: str | None, previous: str | None)`.
  - `CapacityBookingService(authority, locks, idempotency)` implementing:
    - `list(actor, workspace_id, *, limit=25, cursor=None, filters=None)`: enforces `READ_CAPACITY_BOOKINGS` / `CAPACITY_READ` + `ActorScope` + `CAPACITY_BOOKING`, `(created_at ASC, id ASC)` cursor pagination (`SignedCursorCodec("booking.capacity_bookings.cursor")`), filters (`occurrence_id`, `customer_id`, `status`), `select_related("occurrence")` filtered by `scope_location_filter(scope, prefix="occurrence__")`, O(1) batched display enrichment via `get_capacity_customer_map` + `get_capacity_display_maps`.
    - `read(actor, workspace_id, booking_id)`: enforces `ActorScope` + `CAPACITY_BOOKING`; out-of-scope/foreign -> `CapacityBookingNotFound`.
    - `create_hold(actor, workspace_id, values, request_id, *, idempotency_key)`:
      1. Pre-transaction `_admit_write(actor, workspace_id)` (session write rate-limit admission + RBAC/scope + `capacity_booking` entitlement).
      2. Validate mandatory `idempotency_key` (non-empty string, `<= 255` chars -> else `CapacityBookingValidation([("idempotency_key", "required")])` or `IdempotencyKeyInvalid`) and `validate_hold_create(values)`.
      3. `with transaction.atomic():` -> `self.locks.set_timeout()` -> `_authorize_write(actor, workspace_id, lock=True)` -> `_require_entitlement(workspace_id)` -> `self.idempotency.run_atomic(scope, idempotency_key, canonical_payload, _apply)`.
      4. Inside `_apply()`: `lock_occurrence_for_capacity(workspace_id, occurrence_id)` -> `ActorScope` check (`404`) -> `get_active_capacity_customer(workspace_id, customer_id)` (`400`) -> `occurrence.status == "scheduled"` & `occurrence.starts_at > now` (`409 invalid_state_transition`) -> conditional atomic `Occurrence` update (`reserved_quantity <= F("total_capacity") - quantity`, incrementing `reserved_quantity` + `version` + monotonic `updated_at`; `updated != 1` -> `CapacityExhausted`) -> create `CapacityBooking(status="held")` -> `record_capacity_booking_event(...)` + `record_capacity_booking_audit(...)` -> return `(201, {"body": ..., "etag": '"v1"'})`.
- **`apps/booking/bootstrap.py`**:
  - Add `capacity_booking_service()` wiring `CapacityBookingService(_booking_authority("modora:booking:capacity_bookings:v1"), PostgresLocks(), IdempotencyService())`.
- **`apps/booking/api/capacity_booking_views.py` (new)** & **`apps/booking/api/urls.py`**:
  - Thin HTTP views importing ONLY from `apps.booking.application`, `apps.booking.bootstrap`, `apps.catalog.api.transport`, `apps.catalog.application.ports`, `apps.identity.api.*`, `apps.identity.application.ports`, `apps.integrations.application`, `apps.integrations.api.credentials`, `apps.integrations.bootstrap`, and `modora.api` (NEVER `domain/`, `models`, or `infrastructure/`).
  - Register 2 routes in `apps/booking/api/urls.py`: `capacity_bookings`, `capacity_bookings/<uuid:booking_id>`.

### 5. Session Transport, OpenAPI 3.1.0 & Staging Proxy

- **`apps/identity/api/session_transport.py`**:
  - Add `path == "/v1/capacity_bookings" or path.startswith("/v1/capacity_bookings/")` to `is_catalog_path(path)`.
- **`modora/api/openapi.py`** & **`tests/test_openapi_contract.py`**:
  - Add schemas `CapacityBooking`, `CapacityBookingCreateRequest`, `CapacityBookingPage`, and register both paths / 3 operations (`listCapacityBookings`, `createCapacityBooking`, `getCapacityBooking`) under tag `"booking"` (`102` paths / `136` operations total).
- **`deploy/staging/nginx.conf`** & **`tests/test_staging_contract.py`**:
  - Add `capacity_bookings` to the private `/v1/...` proxy regex block and assert `/v1/capacity_bookings` and `/v1/capacity_bookings/{id}` match.

---

## Frontend Layered Design (`frontend/src/` + `frontend/tests/`)

- **`frontend/src/workspaces/capacityBookingApi.ts` (new)**:
  - Types: `CapacityBookingStatus`, `CapacityBookingSource`, `CapacityBookingRecord`, `CapacityBookingPage`, `CapacityBookingCreatePayload`, `CapacityBookingApiError`.
  - Functions: `listCapacityBookings`, `getCapacityBooking`, `createCapacityHold` (mandatory `Idempotency-Key`, CSRF, `Modora-Workspace`, `Accept-Language`, defensive `results` normalization).
- **`frontend/src/workspaces/WorkspaceCapacityHolds.tsx` (new)**:
  - Bilingual EN/AR RTL/LTR component accepting `{ locale, workspace }` (mounted for BOTH owners and active staff):
    - Gracefully renders localized entitlement-disabled notice on `403 entitlement_required` (NEVER dispatching `workspace-authority-lost`).
    - Dispatches `workspace-authority-lost` ONLY on real API `401 authentication_required` or `404 not_found`.
    - Loads scheduled occurrences (`listOccurrences(..., { status: "scheduled" })`) and active customers (`listCustomers(..., { isActive: true })`) for the hold form, plus paginated `listCapacityBookings(...)`.
    - Hold form: occurrence selector (showing title/service, local start time + time zone, live `remaining_capacity / total_capacity`), customer selector, `quantity` integer (`>= 1`), optional `hold_ttl_minutes` (`1..1440`, default `15`).
    - Stable per-attempt `Idempotency-Key` preserved on `429`/`503` retries and reset immediately whenever any form field changes.
    - On `201`: refreshes holds & occurrences, dispatches `window.dispatchEvent(new Event("modora-capacity-updated"))`, and shows localized confirmation with reserved seats & formatted hold expiry time.
    - On `409 capacity_exhausted` or `409 invalid_state_transition`: renders clear localized recovery message and refreshes occurrences so live capacity stays accurate.
    - Holds list: filters (`occurrence_id`, `status`), cursor pagination (`Previous`/`Next`), customer name, occurrence label + local time, reserved `quantity`, status badge, formatted `hold_expires_at`, and live remaining/total seats.
- **`frontend/src/workspaces/WorkspaceOccurrences.tsx`**:
  - Listen for `"modora-capacity-updated"` to trigger a clean reload so `WorkspaceOccurrences` displays updated `reserved_quantity` / `remaining_capacity` immediately after holds are placed.
- **`frontend/src/workspaces/WorkspacePage.tsx`**:
  - Mount `<WorkspaceCapacityHolds locale={locale} workspace={workspace.id} />` in the owner dashboard (after `<WorkspaceOccurrences />`) and `<WorkspaceCapacityHolds locale={locale} workspace={staffContext.workspace.id} />` in the staff dashboard.
- **`frontend/src/i18n/messages.ts`**:
  - Add complete EN/AR `capacityBookingMessages`.
- **Playwright E2E (`frontend/tests/`)**:
  - Add `case "/v1/capacity_bookings":` returning an empty page in `workspace-schedule.spec.ts`, `workspace-resources.spec.ts`, `workspace-resource-reservations.spec.ts`, and `workspace-occurrences.spec.ts`.
  - Add comprehensive bilingual Playwright E2E suite in `frontend/tests/workspace-capacity-holds.spec.ts` covering EN (LTR desktop) and AR (RTL 320px mobile zero horizontal overflow + desktop): entitlement-disabled state, hold creation updating remaining capacity in both panels, `503` retry preserving `Idempotency-Key` + field edit resetting key, `409 capacity_exhausted` & `409 invalid_state_transition` recovery, filters & pagination, and scoped staff hold creation + `404` authority-loss concealment.

---

## Disjoint Parallel File Ownership Map (Zero Overlap)

### Backend Track (`backend`)
- `apps/workspaces/domain/permissions.py`
- `apps/workspaces/domain/audit.py`
- `apps/workspaces/domain/support_access.py`
- `apps/workspaces/models.py`
- `apps/workspaces/migrations/0011_capacity_booking_audit.py` *(new)*
- `apps/workspaces/application/audit.py`
- `apps/integrations/domain/webhooks.py`
- `apps/integrations/application/events.py`
- `apps/customers/application/capacity_customers.py` *(new)*
- `apps/booking/domain/capacity_bookings.py` *(new)*
- `apps/booking/models.py`
- `apps/booking/migrations/0012_capacity_booking.py` *(new)*
- `apps/booking/application/capacity_bookings.py` *(new)*
- `apps/booking/bootstrap.py`
- `apps/booking/api/capacity_booking_views.py` *(new)*
- `apps/booking/api/urls.py`
- `apps/identity/api/session_transport.py`
- `modora/api/openapi.py`
- `deploy/staging/nginx.conf`
- `apps/booking/tests/test_capacity_booking_policy.py` *(new)*
- `apps/booking/tests/test_capacity_bookings.py` *(new)*
- `apps/booking/tests/test_capacity_hold_concurrency.py` *(new)*
- `tests/test_openapi_contract.py`
- `tests/test_staging_contract.py`

### Frontend Track (`frontend`)
- `frontend/src/workspaces/capacityBookingApi.ts` *(new)*
- `frontend/src/workspaces/WorkspaceCapacityHolds.tsx` *(new)*
- `frontend/src/workspaces/WorkspaceOccurrences.tsx`
- `frontend/src/workspaces/WorkspacePage.tsx`
- `frontend/src/i18n/messages.ts`
- `frontend/tests/workspace-schedule.spec.ts`
- `frontend/tests/workspace-resources.spec.ts`
- `frontend/tests/workspace-resource-reservations.spec.ts`
- `frontend/tests/workspace-occurrences.spec.ts`
- `frontend/tests/workspace-capacity-holds.spec.ts` *(new)*

---

## Verification Commands

1. **Migrations & Model Drift**:
   - `uv run python manage.py makemigrations --check --dry-run`
2. **Targeted P8.02 Backend Tests**:
   - `uv run pytest -p no:cacheprovider apps/booking/tests/test_capacity_booking_policy.py tests/test_openapi_contract.py tests/test_staging_contract.py`
   - PostgreSQL + Redis `manage.py test apps.booking.tests.test_capacity_booking_policy apps.booking.tests.test_capacity_bookings apps.booking.tests.test_capacity_hold_concurrency apps.booking.tests.test_occurrences`
3. **Full Backend Quality & Regression Gate**:
   - `uv run ruff check . && uv run ruff format --check apps/ modora/ tests/ && gitleaks detect --no-git --source . --redact`
   - Full `apps.booking.tests` regression on PostgreSQL + Redis (or `bash scripts/verify-backend.sh` when Docker daemon is available)
4. **Frontend Quality & Full Playwright E2E Gate**:
   - `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e`
