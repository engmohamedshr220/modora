# Implementation Plan: Register Bookable Resources (P7.01)

**Branch**: `feat/exclusive-resources`  
**Milestone**: P7.01  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md) · **Contracts**: [contracts/bookable-resources.md](contracts/bookable-resources.md) · **Tasks**: [tasks.md](tasks.md)

## Technical Context

- **Backend**: Python 3.12, Django, PostgreSQL, Redis, Celery
- **Frontend**: React 19, TypeScript, Vite, Playwright E2E (EN/AR, LTR/RTL)
- **Architectural style**: Modora Modular Monolith with strict layered DDD (`domain/` pure Python, `application/` use cases & transactions & scoped selectors, `infrastructure/` Redis/locks adapters, `api/` thin HTTP transport, `bootstrap.py` wiring, `models.py`/`migrations/` persistence).
- **Zero unresolved ambiguities**: Every field, constraint, migration, entitlement, RBAC permission, credential scope, lifecycle transition, scope coherence rule, lock order, endpoint, event, audit entry, OpenAPI delta, and file owner is locked across this plan, [data-model.md](data-model.md), and [contracts/bookable-resources.md](contracts/bookable-resources.md).

## Architectural & Security Guardrails

- **Strict DDD boundaries (zero violations)**:
  - `apps/*/domain/` imports ONLY Python stdlib and sibling `domain/` code (zero Django, DRF, Celery, Redis).
  - `apps/catalog/api/` NEVER imports `domain/`, ORM `models`, or `infrastructure/` directly.
  - `apps/catalog/application/` NEVER imports `infrastructure/` directly (wire `ResourceAdmission` and `PostgresLocks` in `apps/catalog/bootstrap.py`).
  - Cross-module calls (`catalog -> workspaces` and `catalog -> integrations`) use ONLY public application interfaces:
    - `apps/workspaces/application/permissions.py`: `resolve_membership_scope`, `owner_membership_for`, `lock_workspace`, `validate_active_org_scope`, `scope_allows_target`, `scope_location_filter`, `WORKSPACE_WIDE_SCOPE`
    - `apps/workspaces/application/entitlements.py`: `require_module_access`
    - `apps/workspaces/application/audit.py`: `record_resource_audit`
    - `apps/integrations/application/credential_auth.py`: `require_active_credential`
    - `apps/integrations/application/events.py`: `record_resource_event`
    - `apps/integrations/application/idempotency.py`: `IdempotencyService`, `IdempotencyScope`
  - Zero cross-app ORM ForeignKeys between `catalog.BookableResource` and `workspaces.Branch`/`Department` (UUID fields validated via `validate_active_org_scope`).
- **Authority before entitlement**: Authenticate actor -> check RBAC/membership or Bearer scope -> check rate limit (session) -> check `require_module_access(workspace_id, RESOURCE_MANAGEMENT)`. Never reveal a foreign workspace's entitlement status to unauthorized callers.
- **Backward compatibility**:
  - `ApiCredential` reuses existing `catalog:read` (`4`) and `catalog:write` (`8`) scopes (zero change to `PositiveSmallIntegerField` scope mask, avoiding 16-bit integer overflow and matching every other `apps/catalog` endpoint).
  - Solo workspaces with zero branches/departments continue working seamlessly (`branch_id = null, department_id = null`).
  - Existing P0–P6 tests and `PlanAccessService` tests continue passing cleanly with `resource_management` added to `KNOWN_MODULES`.

---

## Backend Layered Design

### 1. Workspaces Entitlement, Permissions & Audit (`apps/workspaces/`)

- **`apps/workspaces/domain/entitlements.py`**:
  - Add `RESOURCE_MANAGEMENT = "resource_management"`.
  - Include `RESOURCE_MANAGEMENT` in `is_known_module` and in `has_valid_unit_limit` (`unit_limit is None`).
- **`apps/workspaces/domain/plan_access.py`**:
  - Append `RESOURCE_MANAGEMENT` to `KNOWN_MODULES`.
  - Add `RESOURCE_MANAGEMENT: {"en": "Resource Management", "ar": "إدارة الموارد"}` to `MODULE_LABELS`.
- **`apps/workspaces/domain/permissions.py`**:
  - Add `READ_RESOURCES = "resources:read"` (`_STAFF_OPERATIONAL`: `owner`, `receptionist`, `provider`).
  - Add `WRITE_RESOURCES = "resources:write"` (`_OWNER_ONLY`: `owner`).
- **`apps/workspaces/domain/audit.py`** & **`apps/workspaces/domain/support_access.py`**:
  - Add constants `RESOURCE_CREATED = "resource.created"`, `RESOURCE_UPDATED = "resource.updated"`, `RESOURCE_ACTIVATED = "resource.activated"`, `RESOURCE_DEACTIVATED = "resource.deactivated"`, `RESOURCE_ARCHIVED = "resource.archived"` and `RESOURCE_AUDIT_ACTIONS`.
  - Register all 5 in `ALLOWED_AUDIT_ACTIONS` in `support_access.py`.
- **`apps/workspaces/models.py`** & **`apps/workspaces/migrations/0009_resource_management_entitlement_and_audit.py`**:
  - Update `WorkspaceEntitlement.workspace_entitlement_valid_module_limit` to allow `"resource_management"` with `unit_limit__isnull=True`.
  - Update `WorkspaceAuditEntry.workspace_audit_valid_action` to allow all 5 `resource.*` actions.
- **`apps/workspaces/application/entitlements.py`** & **`apps/workspaces/management/commands/grant_resource_management.py`**:
  - Add `grant_resource_management(workspace_id)` (atomic `lock_workspace` + `update_or_create` `is_enabled=True, unit_limit=None`) and matching management command `grant_resource_management`.
- **`apps/workspaces/application/audit.py`**:
  - Add `record_resource_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id)` requiring `connection.in_atomic_block`, verifying `action in RESOURCE_AUDIT_ACTIONS`, rejecting any forbidden PII keys (`name`, `description`, `email`, `phone`, `token`), and writing `WorkspaceAuditEntry`.

### 2. Integrations Event Registration (`apps/integrations/`)

- **`apps/integrations/domain/webhooks.py`**:
  - Add `"resource.created"`, `"resource.updated"`, `"resource.activated"`, `"resource.deactivated"`, `"resource.archived"` to `ALLOWED_EVENT_TYPES`.
- **`apps/integrations/application/events.py`**:
  - Add `record_resource_event(*, workspace_id, event_type, resource_id, location_id, resource_type, code, status, branch_id, department_id, updated_at, request_id, actor_type, actor_id, previous_status=None)` emitting minimal PII-free `Event` + `WebhookDelivery` outbox entries inside the caller's active transaction.

### 3. Catalog BookableResource Module (`apps/catalog/`)

- **`apps/catalog/domain/resources.py` (new, pure Python)**:
  - Constants:
    - `RESOURCE_TYPES = ("room", "court", "equipment", "chair", "bay", "table", "other")`
    - `RESOURCE_STATUSES = ("active", "inactive", "archived")`
    - `RESOURCE_ACTIONS = ("activate", "deactivate", "archive")`
    - `CODE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$", re.ASCII)`
    - `MAX_NAME_LENGTH = 120`, `MAX_DESCRIPTION_LENGTH = 500`
    - `CREATE_FIELDS = frozenset({"location_id", "name", "code", "resource_type", "description", "branch_id", "department_id"})`
    - `PATCH_FIELDS = CREATE_FIELDS`
  - Pure validators & transition rules:
    - `validate_resource_code(raw) -> str`
    - `validate_resource_type(raw) -> str`
    - `validate_resource_status_filter(raw) -> str`
    - `validate_resource_create(data) -> tuple[dict, list[tuple[str, str]]]`
    - `validate_resource_patch(data) -> tuple[dict, list[tuple[str, str]]]`
    - `resolve_resource_scope(*, location_branch_id, location_department_id, explicit_branch_present, explicit_branch_id, explicit_department_present, explicit_department_id) -> tuple[UUID | None, UUID | None]` (enforcing exact coherence matrix in [data-model.md](data-model.md) §3.2, raising `ValueError("branch_id"|"department_id")` on mismatch)
    - `next_resource_status(current_status: str, action: str) -> str` (pure state machine returning target status or raising `ValueError("invalid_state_transition")`)
- **`apps/catalog/models.py`** & **`apps/catalog/migrations/0009_bookable_resource.py`**:
  - Add `BookableResource` with all fields, 6 constraints, and 4 indexes per [data-model.md](data-model.md) §1.1.
- **`apps/catalog/application/ports.py`**:
  - Add `ResourceSnapshot`, `ResourcePage`, `BookableResourceInfo`, `ResourceNotFound`, `ResourceValidation`, `ResourceConflict`, `ResourceStateConflict`, `StaleResource`, `ResourcePreconditionRequired`, `ResourceEntitlementRequired`.
- **`apps/catalog/application/resources.py` (new)**:
  - `ResourceService(current_account_id, locked_account_id, admission, locks)` implementing:
    - `list` / `list_by_credential` (enforcing `READ_RESOURCES` + `ActorScope` / `catalog:read` + `RESOURCE_MANAGEMENT`, cursor pagination with `SignedCursorCodec("catalog.resources.cursor")`, allow-listed filters `location_id`, `resource_type`, `status`, `branch_id`, `department_id`)
    - `read` / `read_by_credential` (enforcing `ActorScope` + `RESOURCE_MANAGEMENT`; out-of-scope -> `ResourceNotFound`)
    - `create` / `create_by_credential` (deterministic locking, active location check, scope resolution + `validate_active_org_scope`, unique `(workspace, location, code)` -> `ResourceConflict`, optional `IdempotencyService.run_atomic`, transactional `resource.created` event + audit)
    - `update` / `update_by_credential` (required `If-Match`, rejects `archived` -> `ResourceStateConflict`, active location & scope coherence recheck, unique code check, no-op short-circuit, optional `Idempotency-Key`, transactional `resource.updated` event + audit)
    - `transition` / `transition_by_credential` (`action` in `"activate"`, `"deactivate"`, `"archive"`; optional `If-Match`, optional `Idempotency-Key`, checks `next_resource_status` + for `"activate"` verifies `resource.location.is_active` and `validate_active_org_scope`, transactional `resource.{activated,deactivated,archived}` event + audit)
  - Public read selector for P7.02: `get_active_resources_for_booking(workspace_id, location_id, resource_ids) -> tuple[BookableResourceInfo, ...]`.
- **`apps/catalog/infrastructure/rate_limits.py`**, **`apps/catalog/bootstrap.py`**, **`modora/settings.py`**:
  - Add `CATALOG_RESOURCE_RATE_NAMESPACE = "modora:catalog:resources:v1"` and `CATALOG_RESOURCE_LIMITS`.
  - Add `ResourceAdmission` in `rate_limits.py` and `resource_service()` in `bootstrap.py`.
- **`apps/catalog/api/transport.py`**, **`apps/catalog/api/serializers.py`**, **`apps/catalog/api/resource_views.py` (new)**, **`apps/catalog/api/urls.py`**:
  - Add `RESOURCE_PROBLEM_OVERRIDES` and `resource_problem` in `transport.py`.
  - Add `parse_resource_body`, `parse_resource_action_body`, `parse_resource_list_query`, and `build_resource_page_link` in `serializers.py`.
  - Add thin views in `resource_views.py` (`resources_collection_endpoint`, `resource_detail_endpoint`, `resource_activate_endpoint`, `resource_deactivate_endpoint`, `resource_archive_endpoint`) — importing ONLY from `application/`, `bootstrap.py`, `serializers.py`, and `transport.py`.
  - Register all 5 routes in `apps/catalog/api/urls.py`: `resources`, `resources/<uuid:resource_id>`, `resources/<uuid:resource_id>/activate`, `resources/<uuid:resource_id>/deactivate`, `resources/<uuid:resource_id>/archive`.

### 4. Session Transport, OpenAPI 3.1.0 & Staging Proxy

- **`apps/identity/api/session_transport.py`**:
  - Add `path == "/v1/resources" or path.startswith("/v1/resources/")` to `is_catalog_path(path)`.
- **`modora/api/openapi.py`** & **`tests/test_openapi_contract.py`**:
  - Register `BookableResource`, `BookableResourceCreateRequest`, `BookableResourcePatchRequest`, `BookableResourcePage`, and all 5 paths / 7 operations (`95` paths / `126` operations total).
- **`deploy/staging/nginx.conf`** & **`tests/test_staging_contract.py`**:
  - Include `resources` in the private `/v1/...` proxy regex block and assert all 5 resource path patterns match in `tests/test_staging_contract.py`.

---

## Frontend Layered Design (`frontend/src/` + `frontend/tests/`)

- **`frontend/src/workspaces/planAccessApi.ts`**:
  - Extend `PlanModuleAccess["module_code"]` union with `"resource_management"`.
- **`frontend/src/workspaces/resourceApi.ts` (new)**:
  - Types: `ResourceType` (`"room" | "court" | "equipment" | "chair" | "bay" | "table" | "other"`), `ResourceStatus` (`"active" | "inactive" | "archived"`), `BookableResourceRecord`, `BookableResourcePage`, `BookableResourceCreatePayload`, `BookableResourcePatchPayload`, `ResourceApiError`.
  - Functions: `listResources`, `getResource`, `createResource`, `updateResource`, `activateResource`, `deactivateResource`, `archiveResource` (all with defensive `Array.isArray(data?.results)` normalization, `Modora-Workspace`, CSRF token on writes, `If-Match`, `Idempotency-Key`, and bilingual `Accept-Language`).
- **`frontend/src/workspaces/WorkspaceResources.tsx` (new)**:
  - Bilingual EN/AR RTL/LTR component taking `{ locale, workspace, canWrite }`:
    - Handles `403 entitlement_required` with a clean localized status notice (no `workspace-authority-lost` dispatch!).
    - Dispatches `workspace-authority-lost` ONLY on `401` or `404` when workspace access is revoked/narrowed away.
    - Supports filters (`location_id`, `resource_type`, `status`) and cursor pagination (`Previous` / `Next`).
    - When `canWrite` is `true` (owner):
      - Loads active locations (and defensively loads active branches/departments).
      - Create / Edit form: location selector, English & Arabic names, code, resource type selector, optional English & Arabic descriptions, optional branch & cascading department selectors (auto-defaulting to the selected location's scope).
      - Uses retry-safe `Idempotency-Key` per pending create/update/transition attempt and `If-Match` ETag on edit & transitions, showing clear bilingual recovery feedback on `412` stale conflict or `409` duplicate code / invalid transition.
      - Explicit action buttons on each row: `Edit` (for `active` & `inactive`), `Deactivate` (for `active`), `Activate` (for `inactive`), and `Archive` (for `active` & `inactive`) opening an accessible `<dialog>` confirmation modal; `archived` rows display an archived badge and zero write controls.
    - When `canWrite` is `false` (staff):
      - Renders read-only filtered resource list within the staff member's authorized `ActorScope` (no create/edit/transition controls).
- **`frontend/src/workspaces/WorkspacePage.tsx`**:
  - Mount `<WorkspaceResources locale={locale} workspace={workspace.id} canWrite />` in the owner dashboard (right after `<WorkspaceLocations />`).
  - Mount `<WorkspaceResources locale={locale} workspace={staffContext.workspace.id} canWrite={false} />` in the staff dashboard.
- **`frontend/src/i18n/messages.ts`**:
  - Add complete EN/AR `resourceMessages` covering headings, empty state, entitlement disabled notice, all 7 resource types, all 3 statuses, form labels/validation, filters, lifecycle actions, `<dialog>` archive confirmation, and error recovery messages.
- **`frontend/tests/workspace-schedule.spec.ts`** & **`frontend/tests/workspace-resources.spec.ts` (new)**:
  - Add `case "/v1/resources":` returning empty page in `frontend/tests/workspace-schedule.spec.ts` so existing schedule tests stay green.
  - Add comprehensive Playwright E2E suite in `frontend/tests/workspace-resources.spec.ts` covering EN (LTR desktop) and AR (RTL 320px mobile + desktop): entitlement-disabled state, venue resource CRUD (`court`, `room`, `equipment`), `412` stale edit recovery, filters & pagination, `deactivate -> activate -> archive` via `<dialog>`, and scoped staff read-only view + authority-loss concealment.

---

## Disjoint Parallel File Ownership Map (Zero Overlap)

### Backend Track (`backend-impl`)
- `apps/workspaces/domain/entitlements.py`
- `apps/workspaces/domain/plan_access.py`
- `apps/workspaces/domain/permissions.py`
- `apps/workspaces/domain/audit.py`
- `apps/workspaces/domain/support_access.py`
- `apps/workspaces/models.py`
- `apps/workspaces/migrations/0009_resource_management_entitlement_and_audit.py` *(new)*
- `apps/workspaces/application/entitlements.py`
- `apps/workspaces/application/audit.py`
- `apps/workspaces/management/commands/grant_resource_management.py` *(new)*
- `apps/integrations/domain/webhooks.py`
- `apps/integrations/application/events.py`
- `apps/catalog/domain/resources.py` *(new)*
- `apps/catalog/models.py`
- `apps/catalog/migrations/0009_bookable_resource.py` *(new)*
- `apps/catalog/application/ports.py`
- `apps/catalog/application/resources.py` *(new)*
- `apps/catalog/infrastructure/rate_limits.py`
- `apps/catalog/bootstrap.py`
- `apps/catalog/api/transport.py`
- `apps/catalog/api/serializers.py`
- `apps/catalog/api/resource_views.py` *(new)*
- `apps/catalog/api/urls.py`
- `apps/identity/api/session_transport.py`
- `modora/settings.py`
- `modora/api/openapi.py`
- `deploy/staging/nginx.conf`
- `apps/catalog/tests/test_resource_policy.py` *(new)*
- `apps/catalog/tests/test_resources.py` *(new)*
- `apps/catalog/tests/test_resource_concurrency.py` *(new)*
- `apps/workspaces/tests/test_entitlements.py`
- `apps/workspaces/tests/test_entitlement_policy.py`
- `tests/test_openapi_contract.py`
- `tests/test_staging_contract.py`

### Frontend Track (`frontend-impl`)
- `frontend/src/workspaces/planAccessApi.ts`
- `frontend/src/workspaces/resourceApi.ts` *(new)*
- `frontend/src/workspaces/WorkspaceResources.tsx` *(new)*
- `frontend/src/workspaces/WorkspacePage.tsx`
- `frontend/src/i18n/messages.ts`
- `frontend/tests/workspace-schedule.spec.ts`
- `frontend/tests/workspace-resources.spec.ts` *(new)*

---

## Verification Commands

1. **Migrations & Model Drift**:
   - `uv run python manage.py makemigrations --check --dry-run`
2. **Targeted P7.01 Backend Tests**:
   - `uv run pytest -p no:cacheprovider apps/catalog/tests/test_resource_policy.py apps/catalog/tests/test_resources.py apps/catalog/tests/test_resource_concurrency.py apps/workspaces/tests/test_entitlement_policy.py apps/workspaces/tests/test_entitlements.py apps/workspaces/tests/test_plan_access.py tests/test_openapi_contract.py tests/test_staging_contract.py`
3. **Full Backend PostgreSQL & Quality Gate**:
   - `uv run ruff check . && uv run ruff format --check . && bash scripts/verify-backend.sh && gitleaks detect --no-git --source . --redact`
4. **Frontend Quality & Full Playwright E2E Gate**:
   - `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e`
