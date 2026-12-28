# Implementation Plan: Define Departures or Session Occurrences (P8.01)

**Branch**: `feat/capacity-reservations`  
**Milestone**: P8.01  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md) · **Contracts**: [contracts/capacity-occurrences.md](contracts/capacity-occurrences.md) · **Tasks**: [tasks.md](tasks.md)

## Technical Context

- **Backend**: Python 3.12, Django, PostgreSQL, Redis, Celery
- **Frontend**: React 19, TypeScript, Vite, Playwright E2E (EN/AR, LTR/RTL)
- **Architectural style**: Modora Modular Monolith with strict layered DDD (`domain/` pure Python, `application/` use cases & transactions & scoped selectors, `infrastructure/` Redis/locks adapters, `api/` thin HTTP transport, `bootstrap.py` wiring, `models.py`/`migrations/` persistence).
- **Zero unresolved ambiguities**: Every field, PostgreSQL constraint, index, migration, entitlement, RBAC permission, API credential scope bit, lifecycle transition, location-scope coherence rule, lock order, endpoint, event payload, audit entry, OpenAPI delta, and file owner is locked across this plan, [data-model.md](data-model.md), and [contracts/capacity-occurrences.md](contracts/capacity-occurrences.md).

## Architectural & Security Guardrails

- **Strict DDD boundaries (zero violations)**:
  - `apps/*/domain/` imports ONLY Python stdlib and sibling `domain/` code (zero Django, DRF, Celery, Redis, or cross-app domain imports).
  - `apps/booking/api/` NEVER imports `domain/`, ORM `models`, or `infrastructure/` directly.
  - `apps/booking/application/` NEVER imports `infrastructure/` directly (wire `BookingAuthority`, `PostgresLocks`, and `IdempotencyService` in `apps/booking/bootstrap.py`).
  - `apps/booking/application/occurrences.py` NEVER imports `apps/catalog/models.py` — it crosses the catalog boundary ONLY through the new public application DTO selector module `apps/catalog/application/capacity_offerings.py`.
  - Cross-module calls (`booking -> workspaces` and `booking -> integrations`) use ONLY public application interfaces:
    - `apps/workspaces/application/permissions.py`: `resolve_membership_scope`, `lock_workspace`, `validate_active_org_scope`, `scope_allows_target`, `scope_location_filter`, `WORKSPACE_WIDE_SCOPE`
    - `apps/workspaces/application/entitlements.py`: `require_module_access`
    - `apps/workspaces/application/audit.py`: `record_occurrence_audit`
    - `apps/integrations/application/credential_auth.py`: `require_active_credential`
    - `apps/integrations/application/events.py`: `record_occurrence_event`
    - `apps/integrations/application/idempotency.py`: `IdempotencyService`, `IdempotencyScope`
  - Zero cross-app ORM ForeignKeys from `booking.Occurrence` to `catalog.Service`/`Location`/`Provider` or `workspaces.Branch`/`Department` (strict-DDD UUID fields validated through application selectors).
- **Authority before entitlement**: Authenticate actor -> check RBAC/membership (`occurrences:read`/`write`) or Bearer scope (`capacity:read`/`write`) -> admit rate limit (session) -> check `require_module_access(workspace_id, CAPACITY_BOOKING)`. Never reveal a foreign workspace's entitlement status to unauthorized callers.
- **Backward compatibility**:
  - Widening `ApiCredential.scope_mask` from `PositiveSmallIntegerField` to `PositiveIntegerField` (`1..65535`) preserves all existing credential rows and scope bits (`1..8192`) while adding least-privilege `capacity:read` (`16384`) and `capacity:write` (`32768`) and preventing 16-bit integer overflow in P8–P13.
  - `BookingAuthority.authorize_scoped(..., credential_scope=None)` defaults `credential_scope` to `permission`, leaving all existing P4/P6/P7 booking services untouched.
  - Solo workspaces with zero branches/departments continue working seamlessly (`branch_id = null, department_id = null`).

---

## Backend Layered Design

### 1. Workspaces Entitlement, Permissions & Audit (`apps/workspaces/`)

- **`apps/workspaces/domain/entitlements.py`**:
  - Add `CAPACITY_BOOKING = "capacity_booking"`.
  - Include `CAPACITY_BOOKING` in `is_known_module` and in `has_valid_unit_limit` (`unit_limit is None`).
- **`apps/workspaces/domain/plan_access.py`**:
  - Append `CAPACITY_BOOKING` to `KNOWN_MODULES`.
  - Add `CAPACITY_BOOKING: {"en": "Capacity Booking", "ar": "حجز السعة والرحلات"}` to `MODULE_LABELS`.
- **`apps/workspaces/domain/permissions.py`**:
  - Add `READ_OCCURRENCES = "occurrences:read"` (`_STAFF_OPERATIONAL`: `owner`, `receptionist`, `provider`).
  - Add `WRITE_OCCURRENCES = "occurrences:write"` (`_OWNER_ONLY`: `owner`).
- **`apps/workspaces/domain/audit.py`** & **`apps/workspaces/domain/support_access.py`**:
  - Add `OCCURRENCE_CREATED = "occurrence.created"`, `OCCURRENCE_UPDATED = "occurrence.updated"`, `OCCURRENCE_CAPACITY_CHANGED = "occurrence.capacity_changed"`, `OCCURRENCE_CLOSED = "occurrence.closed"`, `OCCURRENCE_REOPENED = "occurrence.reopened"`, `OCCURRENCE_CANCELLED = "occurrence.cancelled"`, and `OCCURRENCE_AUDIT_ACTIONS`.
  - Register all 6 in `ALLOWED_AUDIT_ACTIONS` in `support_access.py`.
- **`apps/workspaces/models.py`** & **`apps/workspaces/migrations/0010_capacity_booking_entitlement_and_audit.py`**:
  - Update `WorkspaceEntitlement.workspace_entitlement_valid_module_limit` to allow `"capacity_booking"` with `unit_limit__isnull=True`.
  - Update `WorkspaceAuditEntry.workspace_audit_valid_action` to allow all 6 `occurrence.*` actions.
- **`apps/workspaces/application/entitlements.py`** & **`apps/workspaces/management/commands/grant_capacity_booking.py`**:
  - Add `grant_capacity_booking(workspace_id)` (atomic `lock_workspace` + `update_or_create` `is_enabled=True, unit_limit=None`) and matching management command `grant_capacity_booking`.
- **`apps/workspaces/application/audit.py`**:
  - Add `record_occurrence_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id)` requiring `connection.in_atomic_block`, verifying `action in OCCURRENCE_AUDIT_ACTIONS`, rejecting any forbidden PII/free-text keys (`title`, `name`, `description`, `email`, `phone`, `token`), and writing `WorkspaceAuditEntry`.

### 2. Integrations Scopes & Events (`apps/integrations/`)

- **`apps/integrations/domain/credentials.py`**:
  - Add `CAPACITY_READ = "capacity:read"` (`16384`) and `CAPACITY_WRITE = "capacity:write"` (`32768`) to `SCOPE_BITS`.
- **`apps/integrations/models.py`** & **`apps/integrations/migrations/0014_capacity_credential_scopes.py`**:
  - Alter `ApiCredential.scope_mask` to `models.PositiveIntegerField()`.
  - Update `api_cred_valid_scopes` constraint to `Q(scope_mask__gte=1, scope_mask__lte=65535)`.
- **`apps/integrations/domain/webhooks.py`**:
  - Add `"occurrence.created"`, `"occurrence.updated"`, `"occurrence.capacity_changed"`, `"occurrence.closed"`, `"occurrence.reopened"`, `"occurrence.cancelled"` to `ALLOWED_EVENT_TYPES`.
- **`apps/integrations/application/events.py`**:
  - Add `record_occurrence_event(...)` emitting minimal PII-free `Event` + `WebhookDelivery` outbox records inside the caller's active transaction per [contracts/capacity-occurrences.md](contracts/capacity-occurrences.md) §3 (excluding `title` and display names).

### 3. Catalog Application Selectors (`apps/catalog/`)

- **`apps/catalog/application/capacity_offerings.py` (new, read-only public selector module — zero catalog migrations)**:
  - Frozen dataclasses: `CapacityServiceInfo`, `CapacityLocationInfo`, `CapacityProviderInfo`.
  - `get_active_capacity_service(workspace_id, service_id)` — verifies `workspace_id`, `pk=service_id`, `is_active=True`, `booking_model="capacity"`.
  - `get_active_capacity_location(workspace_id, location_id)` — verifies `workspace_id`, `pk=location_id`, `is_active=True`.
  - `get_active_capacity_provider(workspace_id, provider_id)` — verifies `workspace_id`, `pk=provider_id`, `is_active=True`.
  - `get_capacity_display_maps(workspace_id, *, service_ids, location_ids, provider_ids)` — O(1) batched `in_bulk`-style query helper (at most 3 queries regardless of page size) returning `(service_map, location_map, provider_map)` for `Occurrence` response enrichment.

### 4. Booking Capacity Occurrences Module (`apps/booking/`)

- **`apps/booking/domain/occurrences.py` (new, pure Python — zero Django/DRF/Redis/Celery/cross-app imports)**:
  - Constants:
    - `OCCURRENCE_STATUSES = ("scheduled", "closed", "cancelled")`
    - `OCCURRENCE_ACTIONS = ("close", "reopen", "cancel")`
    - `MIN_CAPACITY = 1`, `MAX_CAPACITY = 100_000`
    - `MIN_OCCURRENCE_DURATION = timedelta(minutes=1)`, `MAX_OCCURRENCE_DURATION = timedelta(days=30)`
    - `MAX_OCCURRENCE_RANGE = timedelta(days=93)`
    - `CODE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$", re.ASCII)`
    - `MAX_TITLE_LENGTH = 120`
    - `CREATE_FIELDS`, `PATCH_FIELDS`
  - Pure validators & state machine:
    - `format_etag(version)`, `parse_etag(raw)`
    - `validate_occurrence_code(raw)`
    - `validate_occurrence_title(raw)`
    - `validate_occurrence_capacity(raw)`
    - `validate_occurrence_timestamp(raw, field)`
    - `validate_occurrence_window(starts_at, ends_at, *, now=None, require_future_start=False)`
    - `validate_occurrence_range(starts_from, starts_to)`
    - `validate_occurrence_status_filter(raw)`
    - `validate_occurrence_create(data)`
    - `validate_occurrence_patch(data)`
    - `resolve_occurrence_scope(*, location_branch_id, location_department_id, explicit_branch_present, explicit_branch_id, explicit_department_present, explicit_department_id)`
    - `next_occurrence_status(current_status, action)`
- **`apps/booking/models.py`** & **`apps/booking/migrations/0011_capacity_occurrence.py`**:
  - Add `Occurrence` with all fields, 7 constraints (`booking_occ_unique_ws_code`, `booking_occ_valid_status`, `booking_occ_time_bounds`, `booking_occ_capacity_bounds`, `booking_occ_scope_hierarchy`, `booking_occ_positive_version`, `booking_occ_valid_timestamps`), and 4 indexes per [data-model.md](data-model.md) §1.1.
- **`apps/booking/application/authority.py`**:
  - Add optional `credential_scope=None` keyword parameter to `BookingAuthority.authorize_scoped` and `authorize` (defaulting to `permission` when omitted).
- **`apps/booking/application/occurrences.py` (new)**:
  - Exceptions: `OccurrenceNotFound`, `OccurrenceValidation`, `OccurrenceConflict`, `OccurrenceStateConflict`, `StaleOccurrence`, `OccurrencePreconditionRequired`, `OccurrenceEntitlementRequired`.
  - Frozen DTOs: `OccurrenceSnapshot`, `OccurrencePage`, `OccurrenceCapacityInfo`.
  - `OccurrenceService(authority, locks, idempotency)` implementing:
    - `list(actor, workspace_id, *, limit=25, cursor=None, filters=None)`: enforces `READ_OCCURRENCES`/`CAPACITY_READ` + `ActorScope` + `CAPACITY_BOOKING`, keyset pagination (`SignedCursorCodec("booking.occurrences.cursor")`, chronological `(starts_at, id)` order), allow-listed filters (`service_id`, `location_id`, `provider_id`, `status`, `branch_id`, `department_id`, paired `starts_from`/`starts_to` <= 93 days), O(1) batched display enrichment via `get_capacity_display_maps`, and local offset-bearing timestamps via `format_local_instant`.
    - `read(actor, workspace_id, occurrence_id)`: enforces `ActorScope` + `CAPACITY_BOOKING`; out-of-scope/foreign -> `OccurrenceNotFound`.
    - `create(actor, workspace_id, values, request_id, *, idempotency_key=None)`: deterministic lock order (authority lock -> entitlement -> optional `IdempotencyService.run_atomic` -> catalog & org scope validation -> savepoint insert mapping duplicate code `IntegrityError` to `OccurrenceConflict` -> transactional `occurrence.created` event + audit).
    - `update(actor, workspace_id, occurrence_id, values, expected_etag, request_id, *, idempotency_key=None)`: required `If-Match`, rejects `cancelled` (`OccurrenceStateConflict`), rejects `total_capacity < reserved_quantity` (`OccurrenceConflict`), re-validates changed location/provider/scope/timing, no-op short-circuit, optional `Idempotency-Key`, atomic `occurrence.updated` and/or `occurrence.capacity_changed` events + audit entries.
    - `transition(actor, workspace_id, occurrence_id, action, request_id, *, expected_etag=None, idempotency_key=None)`: `close`, `reopen` (verifies active capacity service, active location, active optional provider, and active org scope), `cancel` (verifies `reserved_quantity == 0`), optional `If-Match`, optional `Idempotency-Key`, atomic `occurrence.{closed,reopened,cancelled}` event + audit.
  - P8.02/P8.03 primitive: `lock_occurrence_for_capacity(workspace_id, occurrence_id) -> Occurrence | None`.
- **`apps/booking/bootstrap.py`**:
  - Add `occurrence_service()` wiring `OccurrenceService(_booking_authority("modora:booking:occurrences:v1"), PostgresLocks(), IdempotencyService())`.
- **`apps/booking/api/occurrence_views.py` (new)** & **`apps/booking/api/urls.py`**:
  - Thin HTTP transport views importing ONLY from `application/`, `bootstrap.py`, `apps.catalog.api.*` helpers, `apps.identity.api.transport`, `apps.identity.application.ports`, `apps.integrations.application`, and `modora.api` (NEVER `domain/`, `models`, or `infrastructure/`).
  - Register 5 routes in `apps/booking/api/urls.py`: `occurrences`, `occurrences/<uuid:occurrence_id>`, `occurrences/<uuid:occurrence_id>/close`, `occurrences/<uuid:occurrence_id>/reopen`, `occurrences/<uuid:occurrence_id>/cancel`.

### 5. Session Transport, OpenAPI 3.1.0 & Staging Proxy

- **`apps/identity/api/session_transport.py`**:
  - Add `path == "/v1/occurrences" or path.startswith("/v1/occurrences/")` to `is_catalog_path(path)`.
- **`modora/api/openapi.py`** & **`tests/test_openapi_contract.py`**:
  - Add schemas `Occurrence`, `OccurrenceCreateRequest`, `OccurrencePatchRequest`, `OccurrencePage`, and register all 5 paths / 7 operations (`listOccurrences`, `createOccurrence`, `getOccurrence`, `updateOccurrence`, `closeOccurrence`, `reopenOccurrence`, `cancelOccurrence`) under the `"booking"` tag (`100` paths / `133` operations total).
- **`deploy/staging/nginx.conf`** & **`tests/test_staging_contract.py`**:
  - Add `occurrences` to the private `/v1/...` proxy regex block and assert all 5 occurrence path patterns match in `tests/test_staging_contract.py`.

---

## Frontend Layered Design (`frontend/src/` + `frontend/tests/`)

- **`frontend/src/workspaces/planAccessApi.ts`**:
  - Extend `PlanModuleAccess["module_code"]` union with `"capacity_booking"`.
- **`frontend/src/workspaces/credentialApi.ts`** & **`frontend/src/workspaces/WorkspaceCredentials.tsx`**:
  - Add `"capacity:read"` and `"capacity:write"` to `credentialScopes` and `scopeLabelKeys` so workspace owners can issue capacity-scoped API credentials from the UI.
- **`frontend/src/workspaces/occurrenceApi.ts` (new)**:
  - Types: `OccurrenceStatus` (`"scheduled" | "closed" | "cancelled"`), `OccurrenceLocalizedText`, `OccurrenceRecord`, `OccurrencePage`, `OccurrenceCreatePayload`, `OccurrencePatchPayload`, `OccurrenceApiError`.
  - Functions: `listOccurrences`, `getOccurrence`, `createOccurrence`, `updateOccurrence`, `closeOccurrence`, `reopenOccurrence`, `cancelOccurrence` (all with defensive `Array.isArray(data?.results)` normalization, `Modora-Workspace`, CSRF on writes, `If-Match`, `Idempotency-Key`, and bilingual `Accept-Language`).
- **`frontend/src/workspaces/WorkspaceOccurrences.tsx` (new)**:
  - Bilingual EN/AR RTL/LTR component accepting `{ locale, workspace, canWrite }`:
    - Gracefully renders localized entitlement-disabled notice on `403 entitlement_required` (NEVER dispatching `workspace-authority-lost`).
    - Dispatches `workspace-authority-lost` ONLY on real API `401 authentication_required` or `404 not_found` (never on `transport_error` or `403 entitlement_required`).
    - Displays chronological list with localized service/location/optional provider names, optional title/code, local start & end times with IANA time zone badge, `remaining_capacity / total_capacity` seat indicator (`reserved_quantity`), public/private badge, status badge (`scheduled`, `closed`, `cancelled`), filters (`service_id`, `location_id`, `status`), and cursor pagination (`Previous` / `Next`).
    - Owner mode (`canWrite = true`):
      - Loads active capacity services (`booking_model = "capacity"`), active locations, active providers, and active branches/departments.
      - Create / Edit form: capacity service selector (locked read-only in edit mode since `service_id` is immutable), location selector (showing IANA time zone), optional provider selector, local start datetime + optional end datetime (defaults to service duration on create), total capacity integer (`1..100000`), optional EN/AR title override, optional code, `is_public` checkbox, and optional branch & cascading department selectors (auto-defaulting to selected location's scope).
      - Uses retry-safe `Idempotency-Key` per pending mutation attempt and `If-Match` ETag on edit & lifecycle transitions; renders localized recovery guidance on `412` stale conflict or `409` duplicate code / capacity below reserved / invalid transition.
      - Explicit action buttons per row: `Edit` (`scheduled` & `closed`), `Close` (`scheduled`), `Reopen` (`closed`), and `Cancel` (`scheduled` & `closed`) opening an accessible native `<dialog>` confirmation modal; `cancelled` rows display a cancelled badge and zero write controls.
    - Staff mode (`canWrite = false`):
      - Renders read-only scoped occurrence list within the staff member's authorized `ActorScope` (zero create/edit/lifecycle buttons).
- **`frontend/src/workspaces/WorkspacePage.tsx`**:
  - Mount `<WorkspaceOccurrences locale={locale} workspace={workspace.id} canWrite />` in the owner dashboard (after `<WorkspaceAppointmentCalendar />`).
  - Mount `<WorkspaceOccurrences locale={locale} workspace={staffContext.workspace.id} canWrite={false} />` in the staff dashboard.
- **`frontend/src/i18n/messages.ts`**:
  - Add EN/AR `capacityRead`/`capacityWrite` labels to `credentialMessages`, and add complete EN/AR `occurrenceMessages` covering headings, empty state, entitlement disabled notice, no-capacity-services hint, all 3 statuses, form labels/hints/validation, seat counter labels, filters, lifecycle actions, `<dialog>` cancel confirmation, and error recovery messages.
- **Playwright E2E (`frontend/tests/`)**:
  - Update existing catch-all `**/v1/**` mock switches that fall through to `404` (including `workspace-schedule.spec.ts`, `workspace-resources.spec.ts`, `workspace-resource-reservations.spec.ts`) to include `case "/v1/occurrences":` returning an empty page.
  - Add comprehensive bilingual Playwright E2E suite in `frontend/tests/workspace-occurrences.spec.ts` covering EN (LTR desktop) and AR (RTL 320px mobile with zero horizontal overflow + desktop): entitlement-disabled state, training session & tour departure CRUD, `412` stale capacity edit recovery, `409` capacity-below-reserved & duplicate-code error handling, filters & pagination, `close -> reopen -> cancel` via `<dialog>`, and scoped staff read-only view + authority-loss concealment.

---

## Disjoint Parallel File Ownership Map (Zero Overlap)

### Backend Track (`backend`)
- `apps/workspaces/domain/entitlements.py`
- `apps/workspaces/domain/plan_access.py`
- `apps/workspaces/domain/permissions.py`
- `apps/workspaces/domain/audit.py`
- `apps/workspaces/domain/support_access.py`
- `apps/workspaces/models.py`
- `apps/workspaces/migrations/0010_capacity_booking_entitlement_and_audit.py` *(new)*
- `apps/workspaces/application/entitlements.py`
- `apps/workspaces/application/audit.py`
- `apps/workspaces/management/commands/grant_capacity_booking.py` *(new)*
- `apps/integrations/domain/credentials.py`
- `apps/integrations/models.py`
- `apps/integrations/migrations/0014_capacity_credential_scopes.py` *(new)*
- `apps/integrations/domain/webhooks.py`
- `apps/integrations/application/events.py`
- `apps/catalog/application/capacity_offerings.py` *(new)*
- `apps/booking/domain/occurrences.py` *(new)*
- `apps/booking/models.py`
- `apps/booking/migrations/0011_capacity_occurrence.py` *(new)*
- `apps/booking/application/authority.py`
- `apps/booking/application/occurrences.py` *(new)*
- `apps/booking/bootstrap.py`
- `apps/booking/api/occurrence_views.py` *(new)*
- `apps/booking/api/urls.py`
- `apps/identity/api/session_transport.py`
- `modora/api/openapi.py`
- `deploy/staging/nginx.conf`
- `apps/booking/tests/test_occurrence_policy.py` *(new)*
- `apps/booking/tests/test_occurrences.py` *(new)*
- `apps/booking/tests/test_occurrence_concurrency.py` *(new)*
- `apps/workspaces/tests/test_entitlement_policy.py`
- `apps/workspaces/tests/test_entitlements.py`
- `apps/integrations/tests/test_credential_policy.py`
- `apps/integrations/tests/test_credential_storage.py`
- `tests/test_openapi_contract.py`
- `tests/test_staging_contract.py`

### Frontend Track (`frontend`)
- `frontend/src/workspaces/planAccessApi.ts`
- `frontend/src/workspaces/credentialApi.ts`
- `frontend/src/workspaces/WorkspaceCredentials.tsx`
- `frontend/src/workspaces/occurrenceApi.ts` *(new)*
- `frontend/src/workspaces/WorkspaceOccurrences.tsx` *(new)*
- `frontend/src/workspaces/WorkspacePage.tsx`
- `frontend/src/i18n/messages.ts`
- `frontend/tests/workspace-schedule.spec.ts`
- `frontend/tests/workspace-resources.spec.ts`
- `frontend/tests/workspace-resource-reservations.spec.ts`
- `frontend/tests/workspace-occurrences.spec.ts` *(new)*

---

## Verification Commands

1. **Migrations & Model Drift**:
   - `uv run python manage.py makemigrations --check --dry-run`
2. **Targeted P8.01 Backend Tests**:
   - `uv run pytest -p no:cacheprovider apps/booking/tests/test_occurrence_policy.py apps/booking/tests/test_occurrences.py apps/booking/tests/test_occurrence_concurrency.py apps/workspaces/tests/test_entitlement_policy.py apps/workspaces/tests/test_entitlements.py apps/workspaces/tests/test_plan_access.py apps/integrations/tests/test_credential_policy.py apps/integrations/tests/test_credential_storage.py tests/test_openapi_contract.py tests/test_staging_contract.py`
3. **Full Backend PostgreSQL & Quality Gate**:
   - `uv run ruff check . && uv run ruff format --check . && bash scripts/verify-backend.sh && gitleaks detect --no-git --source . --redact`
4. **Frontend Quality & Full Playwright E2E Gate**:
   - `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e`
