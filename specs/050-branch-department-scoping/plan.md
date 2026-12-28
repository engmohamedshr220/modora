# Implementation Plan: Scope Roles by Branch and Department (P6.02)

**Branch**: `feat/teams-and-locations`  
**Milestone**: P6.02  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md) · **Contracts**: [contracts/branch-department-scoping.md](contracts/branch-department-scoping.md) · **Tasks**: [tasks.md](tasks.md)

## Technical Context

- **Backend**: Python 3.12, Django, PostgreSQL, Redis, Celery
- **Frontend**: React 19, TypeScript, Vite, Playwright E2E (EN/AR, LTR/RTL)
- **Architectural style**: Modora Modular Monolith with strict layered DDD (`domain/` pure Python, `application/` use cases & transactions & scoped selectors, `infrastructure/` Redis/locks adapters, `api/` thin HTTP transport, `bootstrap.py` wiring, `models.py`/`migrations/` persistence).
- **Zero unresolved ambiguities**: Every entity, constraint, migration, scope rule, lock order, endpoint, event, credential scope, and file owner is fixed across this plan, [data-model.md](data-model.md), and [contracts/branch-department-scoping.md](contracts/branch-department-scoping.md).

## Architectural & Security Guardrails

- **Strict DDD imports (zero violations)**:
  - `apps/*/domain/` imports ONLY Python stdlib and sibling `domain/` code (zero Django, DRF, Celery, Redis).
  - `apps/*/api/` NEVER imports `domain/`, ORM `models`, or `infrastructure/` directly (re-export any needed permission constants or helpers from `application/`).
  - `apps/*/application/` NEVER imports `infrastructure/` directly (bind adapters in `bootstrap.py`).
  - Cross-module access (`catalog` / `booking` -> `workspaces`) goes ONLY through `apps/workspaces/application/permissions.py` public functions (`resolve_membership_scope`, `validate_active_org_scope`, `scope_allows_target`, `scope_location_filter`, `WORKSPACE_WIDE_SCOPE`). Zero cross-app ORM ForeignKeys between `catalog.Location` and `workspaces.Branch`/`Department`.
- **Fail-closed scoping**:
  - `resolve_membership_scope(..., lock=...)` verifies that if a membership has `branch_id`, that branch belongs to `workspace_id` and is `"active"`, and if it has `department_id`, that department belongs to `(workspace_id, branch_id)` and is `"active"`. Any archived/inconsistent scope returns `None` (`404 not_found`).
  - Out-of-scope single-resource reads or mutations across `branches`, `departments`, `locations`, `schedules`, `schedule_exceptions`, `availability`, `appointments`, and `notifications` return uniform `404 not_found`.
- **Owner & backward-compatibility preservation**:
  - `owner` memberships ALWAYS have `branch_id = null, department_id = null` (enforced by DB constraint and application guard).
  - Solo workspaces (zero branches, zero departments) and unscoped staff (`branch_id = null, department_id = null`) continue working identically with `is_workspace_wide = True`.

---

## Backend Layered Design (`apps/workspaces`, `apps/catalog`, `apps/booking`, `apps/integrations`, `apps/identity`, `modora`)

### 1. Domain Layer (`apps/workspaces/domain/` & `apps/catalog/domain/`)

- **`apps/workspaces/domain/organization.py` (new, pure Python)**:
  - Constants: `ORG_STATUSES = ("active", "archived")`, `CODE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$", re.ASCII)`, `MAX_NAME_LENGTH = 120`.
  - Frozen dataclass `ActorScope(membership_id: UUID | None, role: str | None, branch_id: UUID | None, department_id: UUID | None, is_workspace_wide: bool)` plus `WORKSPACE_WIDE_SCOPE = ActorScope(None, None, None, None, True)`.
  - Pure validators & helpers:
    - `validate_org_name(raw) -> dict[str, str]` (bilingual `{"ar": ..., "en": ...}`, at least one non-empty NFC-normalized value, max 120 chars, rejecting control/bidi/surrogate chars — matching `catalog.domain.profile.validate_bilingual_text` without cross-app import!).
    - `validate_org_code(raw) -> str` (strips, lowercases, matches `CODE_PATTERN`).
    - `validate_org_status_filter(raw) -> str | None` (`"active"` | `"archived"` | `None`).
    - `validate_scope_hierarchy(branch_id: UUID | None, department_id: UUID | None) -> None` (rejects `department_id is not None and branch_id is None`).
    - `format_org_etag(version: int) -> str` (`f'"v{version}"'`) and `parse_org_etag(raw: str) -> int`.
    - `scope_allows_target(scope: ActorScope, *, branch_id: UUID | None, department_id: UUID | None) -> bool` (exact matrix in [data-model.md](data-model.md) §5.3).
    - `scope_allows_branch(scope: ActorScope, branch_id: UUID) -> bool`.
    - `scope_allows_department(scope: ActorScope, *, branch_id: UUID, department_id: UUID) -> bool`.
- **`apps/workspaces/domain/permissions.py`**:
  - Add `READ_BRANCHES = "branches:read"`, `WRITE_BRANCHES = "branches:write"`, `READ_DEPARTMENTS = "departments:read"`, `WRITE_DEPARTMENTS = "departments:write"`.
  - Grant `READ_BRANCHES` and `READ_DEPARTMENTS` to `_STAFF_OPERATIONAL` (`{"owner", "receptionist", "provider"}`), and `WRITE_BRANCHES` / `WRITE_DEPARTMENTS` to `_OWNER_ONLY` (`{"owner"}`).
- **`apps/workspaces/domain/audit.py`** & **`apps/workspaces/domain/support_access.py`**:
  - Add constants and `ALLOWED_AUDIT_ACTIONS` entries for `branch.created`, `branch.updated`, `branch.archived`, `department.created`, `department.updated`, `department.archived`, `membership.scope_updated`.
- **`apps/catalog/domain/locations.py`**:
  - Add optional `"branch_id"` and `"department_id"` to `CREATE_FIELDS` / `PATCH_FIELDS` (validated as canonical UUID string or `None`, rejecting `department_id != None` when `branch_id is None`).

### 2. Persistence & Migrations

- **`apps/workspaces/models.py`** + **`apps/workspaces/migrations/0008_branches_departments_and_scopes.py`**:
  - Add `Branch` and `Department` models with all constraints/indexes per [data-model.md](data-model.md).
  - Add nullable `branch` / `department` FKs + `ws_membership_scope_hierarchy` & `staff_inv_scope_hierarchy` constraints to `Membership` and `StaffInvitation`.
  - Expand `WorkspaceAuditEntry.workspace_audit_valid_action` with the 7 new P6.02 audit actions.
- **`apps/catalog/models.py`** + **`apps/catalog/migrations/0007_location_branch_department.py`**:
  - Add nullable `branch_id` and `department_id` UUIDFields + `catalog_location_scope_hierarchy` constraint + `catalog_loc_ws_scope_idx` index on `Location`.
- **`apps/integrations/domain/credentials.py`**, **`apps/integrations/models.py`**, **`apps/integrations/migrations/0013_branch_credential_scopes.py`**:
  - Add `BRANCHES_READ = "branches:read"` (`4096`), `BRANCHES_WRITE = "branches:write"` (`8192`), update `api_cred_valid_scopes` constraint max to `16383`.
- **`apps/integrations/domain/webhooks.py`** & **`apps/integrations/application/events.py`**:
  - Register all 7 new event types in `ALLOWED_EVENT_TYPES` and add transactional event helpers (`record_branch_event`, `record_department_event`, `record_membership_scope_updated`), plus additive `branch_id`/`department_id` on `record_membership_invited` and `record_membership_accepted`.

### 3. Application Layer

- **`apps/workspaces/application/permissions.py`**:
  - Re-export `ActorScope`, `WORKSPACE_WIDE_SCOPE`, `scope_allows_target`, `scope_allows_branch`, `scope_allows_department` for cross-module callers.
  - Add `resolve_membership_scope(account_id, workspace_id, permission, *, lock=False) -> ActorScope | None` (locks `Workspace` then granting `Membership` when `lock=True`, verifies assigned branch/department belong to `workspace_id` and are `"active"`, returns `None` if archived/missing/invalid).
  - Add `validate_active_org_scope(workspace_id, branch_id, department_id) -> bool` (verifies `None/None`, active `Branch(workspace_id, id)`, or active `Department(workspace_id, branch_id, id)`).
  - Add `scope_location_filter(scope: ActorScope, *, prefix: str = "") -> Q` returning `Q()` for workspace-wide, `Q(branch_id=...)` for branch-scoped, or `Q(branch_id=..., department_id=...)` for department-scoped.
- **`apps/workspaces/application/organization.py` (new)**:
  - Re-export `READ_BRANCHES`, `WRITE_BRANCHES`, `READ_DEPARTMENTS`, `WRITE_DEPARTMENTS` (so `api/organization_views.py` imports ONLY from `application/`!).
  - **`OrganizationService`**:
    - `list_branches(actor, workspace_id, *, status=None, limit=25, cursor=None)` (applies `scope_allows_branch` filtering for scoped staff)
    - `get_branch(actor, workspace_id, branch_id)` (404 if out of scope)
    - `create_branch(actor, workspace_id, *, name, code, idempotency_key, request_id=None)` (`IdempotencyService.run_atomic`, `Workspace` lock, unique code check -> `409 conflict`, audit + `branch.created` event)
    - `update_branch(actor, workspace_id, branch_id, *, values, expected_etag, idempotency_key=None, request_id=None)` (requires `If-Match`, rejects archived -> `409 invalid_state_transition`, duplicate code -> `409 conflict`, increments `version`, audit + `branch.updated` event)
    - `archive_branch(actor, workspace_id, branch_id, *, idempotency_key, expected_etag=None, request_id=None)` (blocks if active departments exist -> `409 conflict`, blocks if already archived -> `409 invalid_state_transition`, increments `version`, audit + `branch.archived` event)
    - `list_departments(actor, workspace_id, *, branch_id=None, status=None, limit=25, cursor=None)` (applies `ActorScope` filtering!)
    - `get_department(actor, workspace_id, department_id)` (404 if out of scope)
    - `create_department(actor, workspace_id, *, branch_id, name, code, idempotency_key, request_id=None)` (validates active workspace branch -> `400 validation_error`, duplicate code in branch -> `409 conflict`, audit + `department.created` event)
    - `update_department(actor, workspace_id, department_id, *, values, expected_etag, idempotency_key=None, request_id=None)` (requires `If-Match`, `branch_id` immutable, rejects archived -> `409`, increments `version`, audit + `department.updated` event)
    - `archive_department(actor, workspace_id, department_id, *, idempotency_key, expected_etag=None, request_id=None)` (rejects already archived -> `409`, increments `version`, audit + `department.archived` event)
- **`apps/workspaces/application/staff.py`**:
  - Extend `membership_body`, `invitation_body`, and `list_accessible_workspaces` with `branch_id` and `department_id` (nullable UUID strings).
  - Extend `create_invitation` to accept optional `branch_id` and `department_id`, validate via `validate_active_org_scope` under `Workspace` lock, include them in the idempotency fingerprint, store on `StaffInvitation`, and include in `membership.invited` event.
  - Extend `accept_invitation` to re-validate active branch/department under lock (`409 invalid_state_transition` if archived before acceptance!) and copy `branch_id`/`department_id` onto the created or reactivated `Membership`.
  - Add `update_membership_scope(actor, workspace_id, membership_id, *, patch, expected_etag, idempotency_key=None, request_id=None)` enforcing required `If-Match`, owner/revoked protection (`409 invalid_state_transition`), `validate_active_org_scope`, deterministic `Workspace -> Membership` locking, and transactional `membership.scope_updated` audit + event.
- **`apps/catalog/application/locations.py`, `schedules.py`, `schedule_exceptions.py`**:
  - `LocationService`:
    - On `list_locations` / `get_location`: resolve `ActorScope` via `resolve_membership_scope(account_id, workspace_id, READ_LOCATIONS)` (session) or `WORKSPACE_WIDE_SCOPE` (Bearer); apply `scope_location_filter(scope)` and optional query filters `branch_id` / `department_id`; return `LocationNotFound` (`404`) if target location is outside `scope`.
    - On `create_location` / `update_location`: support optional `branch_id` / `department_id`, validate resulting `(branch_id, department_id)` via `validate_active_org_scope(workspace_id, next_branch_id, next_department_id)` under `Workspace` lock (`LocationValidation` if invalid/archived/cross-tenant), persist, and include `branch_id`/`department_id` in `location_body` and `location.created`/`location.updated` events.
  - `ScheduleService` & `schedule_exceptions.py`:
    - Return `ActorScope` from `_authorize(..., write=False)` using `resolve_membership_scope(..., READ_SCHEDULES)` (session) or `WORKSPACE_WIDE_SCOPE` (Bearer).
    - In `read` and `read_date_rule`: verify `Location` at `location_id` passes `scope_allows_target(scope, branch_id=loc.branch_id, department_id=loc.department_id)`; raise `ScheduleNotFound` (`404`) otherwise.
- **`apps/booking/application/` (`authority.py`, `availability.py`, `reservations.py`, `decisions.py`, `calendar.py`, `rescheduling.py`, `cancellations.py`, `outcomes.py`, `notifications.py`, `daily_summary.py`)**:
  - In `BookingAuthority`: add `authorize_scoped(actor, workspace_id, permission, *, write=False, lock=False) -> tuple[str, UUID, ActorScope]` using `resolve_membership_scope(account, workspace_id, permission, lock=lock)` for `BookingSession` and `WORKSPACE_WIDE_SCOPE` for `BookingCredential` (keep `authorize()` delegating to `authorize_scoped()[:2]` for 100% compatibility!).
  - Enforce `scope` across every booking read/write:
    - `AvailabilityService.offerings` & `.availability`: filter offerings / check offering's location `(branch_id, department_id)` via `scope_allows_target` (`BookingNotFound` on mismatch).
    - `ReservationService.reserve` & `.read`: under lock on `reserve`, verify target `Location` passes `scope_allows_target`; on `read`, verify `appointment.location` passes `scope_allows_target` (`BookingNotFound`).
    - `DecisionService.list_appointments` & `.decide`: filter list with `scope_location_filter(scope, prefix="location__")`; on `decide`, select_related `"location"` under lock and verify `scope_allows_target` (`BookingNotFound`).
    - `CalendarService.list_calendar`: filter queryset with `scope_location_filter(scope, prefix="location__")`.
    - `DailySummaryService`: filter queryset with `scope_location_filter(scope, prefix="location__")`.
    - `RescheduleService.reschedule`, `CancellationService.cancel`, `OutcomeService.record_outcome`, `NotificationHistoryService.list_for_appointment`: verify `appointment.location` passes `scope_allows_target` (`BookingNotFound` if out of scope).

### 4. Infrastructure, API, Session Transport, OpenAPI & Staging

- **`apps/workspaces/infrastructure/rate_limits.py`** & **`modora/settings.py`**:
  - Add `OrganizationAdmission` with `WORKSPACE_ORG_RATE_NAMESPACE` & `WORKSPACE_ORG_LIMITS`; add `"write"` bucket to `WORKSPACE_STAFF_LIMITS`.
- **`apps/workspaces/bootstrap.py`**:
  - Add `organization_service()` factory.
- **`apps/workspaces/api/organization_views.py` (new)**, **`apps/workspaces/api/staff_views.py`**, **`apps/workspaces/api/urls.py`**:
  - Add thin HTTP endpoints for `/v1/branches`, `/v1/branches/{id}`, `/v1/branches/{id}/archive`, `/v1/departments`, `/v1/departments/{id}`, `/v1/departments/{id}/archive`.
  - Extend `membership_detail_endpoint` in `staff_views.py` to support `PATCH /v1/memberships/{id}` alongside `GET`, and extend `staff_invitations_endpoint` (`POST`) to pass optional `branch_id`/`department_id`.
- **`apps/catalog/api/serializers.py`**:
  - Allow optional `branch_id` and `department_id` UUID query filters in `parse_location_list_query` and include them in `build_location_page_link`.
- **`apps/identity/api/session_transport.py`**:
  - Add `/v1/branches` and `/v1/departments` to `is_workspace_path`, `Vary`, and `permitted()` (`Modora-Workspace` + `PATCH` origin check for `/v1/branches/`, `/v1/departments/`, `/v1/memberships/`).
- **`modora/api/openapi.py`**, **`deploy/staging/nginx.conf`**, **`tests/test_openapi_contract.py`**, **`tests/test_staging_contract.py`**:
  - Register all 6 new paths and 11 new operations (`89` paths / `118` ops), extended schemas, and staging Nginx routing for `branches|departments`.

---

## Frontend Layered Design (`frontend/src/` + `frontend/tests/`)

- **`frontend/src/workspaces/organizationApi.ts` (new)**:
  - Typed client for `listBranches`, `createBranch`, `updateBranch`, `archiveBranch`, `listDepartments`, `createDepartment`, `updateDepartment`, `archiveDepartment`, with defensive `results: Array.isArray(data?.results) ? data.results : []` normalization and `OrganizationApiError`.
- **`frontend/src/workspaces/staffApi.ts`**:
  - Add `branch_id: string | null`, `department_id: string | null` to `Membership`, `StaffInvitation`, and `AccessibleWorkspaceItem.membership`.
  - Extend `createStaffInvitation` with optional `branch_id`, `department_id`.
  - Add `updateMembershipScope(locale, workspaceId, membershipId, { branch_id, department_id }, etag, idempotencyKey)`.
- **`frontend/src/workspaces/catalogApi.ts`** & **`frontend/src/workspaces/WorkspaceLocations.tsx`**:
  - Add optional `branch_id` and `department_id` fields to `Location` & create/patch payloads.
  - Add optional Branch & cascading Department selectors in `WorkspaceLocations.tsx` (defensively loading active branches/departments so existing tests without org mocks keep working cleanly).
- **`frontend/src/workspaces/WorkspaceOrganization.tsx` (new)**:
  - Bilingual EN/AR RTL/LTR Branches & Departments management section for workspace owners:
    - Create/edit/archive branches (bilingual AR/EN name + code, retry-safe `Idempotency-Key`, `If-Match` ETag, `<dialog>` archive confirmation).
    - Create/edit/archive departments under an active branch (bilingual AR/EN name + code, retry-safe `Idempotency-Key`, `If-Match` ETag, `<dialog>` archive confirmation).
    - Cursor pagination and `workspace-authority-lost` dispatch on `401`/`404`.
- **`frontend/src/workspaces/WorkspaceTeam.tsx`**:
  - Add optional Branch & cascading Department selectors to the Invite Staff form (freezing `branch_id` and `department_id` inside `PendingInviteAttempt`!).
  - Render localized scope badge (`Workspace-wide` / branch / branch + department) on invitation and membership rows.
  - Add "Edit scope" dialog/control on active non-owner memberships calling `updateMembershipScope` with `If-Match` + `Idempotency-Key`.
- **`frontend/src/workspaces/WorkspacePage.tsx`** & **`frontend/src/session/AccountPage.tsx`**:
  - Mount `<WorkspaceOrganization />` in `WorkspacePage.tsx` for owners.
  - Show localized scope badge on `AccountPage` and `WorkspacePage` for scoped staff memberships.
- **`frontend/src/i18n/messages.ts`**:
  - Add bilingual EN/AR `organizationMessages` and scope strings in `staffMessages` / `locationMessages`.
- **`frontend/tests/workspace-schedule.spec.ts`** & **`frontend/tests/workspace-organization.spec.ts` (new)**:
  - Add `case "/v1/branches":` and `case "/v1/departments":` to empty-page mocks in `frontend/tests/workspace-schedule.spec.ts` so existing schedule tests stay green.
  - Add comprehensive Playwright E2E tests in `frontend/tests/workspace-organization.spec.ts` covering EN (LTR desktop) and AR (RTL 320px mobile + desktop): branch/department CRUD & archive, scoped staff invite, membership scope update, scoped location assignment, scoped staff badge display, and authority-loss concealment.

---

## Disjoint Parallel File Ownership Map (Zero Overlap)

### Backend Track (Owner: Backend Implementer)
- `apps/workspaces/domain/organization.py` *(new)*
- `apps/workspaces/domain/permissions.py`
- `apps/workspaces/domain/audit.py`
- `apps/workspaces/domain/support_access.py`
- `apps/workspaces/models.py`
- `apps/workspaces/migrations/0008_branches_departments_and_scopes.py` *(new)*
- `apps/workspaces/application/permissions.py`
- `apps/workspaces/application/audit.py`
- `apps/workspaces/application/organization.py` *(new)*
- `apps/workspaces/application/staff.py`
- `apps/workspaces/infrastructure/rate_limits.py`
- `apps/workspaces/bootstrap.py`
- `apps/workspaces/api/organization_views.py` *(new)*
- `apps/workspaces/api/staff_views.py`
- `apps/workspaces/api/urls.py`
- `apps/catalog/domain/locations.py`
- `apps/catalog/models.py`
- `apps/catalog/migrations/0007_location_branch_department.py` *(new)*
- `apps/catalog/application/locations.py`
- `apps/catalog/application/schedules.py`
- `apps/catalog/application/schedule_exceptions.py`
- `apps/catalog/api/serializers.py`
- `apps/booking/application/authority.py`
- `apps/booking/application/availability.py`
- `apps/booking/application/reservations.py`
- `apps/booking/application/decisions.py`
- `apps/booking/application/calendar.py`
- `apps/booking/application/rescheduling.py`
- `apps/booking/application/cancellations.py`
- `apps/booking/application/outcomes.py`
- `apps/booking/application/notifications.py`
- `apps/booking/application/daily_summary.py`
- `apps/integrations/domain/credentials.py`
- `apps/integrations/domain/webhooks.py`
- `apps/integrations/models.py`
- `apps/integrations/migrations/0013_branch_credential_scopes.py` *(new)*
- `apps/integrations/application/events.py`
- `apps/identity/api/session_transport.py`
- `modora/settings.py`
- `modora/api/openapi.py`
- `deploy/staging/nginx.conf`
- `apps/workspaces/tests/test_organization_policy.py` *(new)*
- `apps/workspaces/tests/test_branch_department_scoping.py` *(new)*
- `apps/workspaces/tests/test_scope_concurrency.py` *(new)*
- `apps/integrations/tests/test_credential_storage.py`
- `tests/test_migration_upgrade.py`
- `tests/test_openapi_contract.py`
- `tests/test_staging_contract.py`

### Frontend Track (Owner: Frontend Implementer)
- `frontend/src/workspaces/organizationApi.ts` *(new)*
- `frontend/src/workspaces/staffApi.ts`
- `frontend/src/workspaces/catalogApi.ts`
- `frontend/src/workspaces/WorkspaceOrganization.tsx` *(new)*
- `frontend/src/workspaces/WorkspaceTeam.tsx`
- `frontend/src/workspaces/WorkspaceLocations.tsx`
- `frontend/src/workspaces/WorkspacePage.tsx`
- `frontend/src/session/AccountPage.tsx`
- `frontend/src/i18n/messages.ts`
- `frontend/tests/workspace-schedule.spec.ts`
- `frontend/tests/workspace-organization.spec.ts` *(new)*

---

## Verification Commands

1. **Backend migrations & full PostgreSQL suite**:
   - `uv run python manage.py makemigrations --check --dry-run`
   - `bash scripts/verify-backend.sh`
2. **Targeted P6.02 tests**:
   - `uv run pytest -p no:cacheprovider apps/workspaces/tests/test_organization_policy.py apps/workspaces/tests/test_branch_department_scoping.py apps/workspaces/tests/test_scope_concurrency.py tests/test_openapi_contract.py tests/test_staging_contract.py`
3. **Lint, format & secret scan**:
   - `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`
4. **Frontend full verification & E2E**:
   - `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e`
