# Implementation Plan: Manage Departments and Provider Assignments (P13.01)

**Branch**: `057-lead-capture` (shared working tree)  
**Milestone**: P13.01 — Organization scheduling  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md) · **Contract**: [contracts/department-provider-assignments.md](contracts/department-provider-assignments.md) · **Tasks**: [tasks.md](tasks.md)

## Technical Context

- **Backend**: Python 3.12, Django, PostgreSQL, Redis
- **Frontend**: React 19, TypeScript, Vite, Playwright E2E (EN/AR, LTR/RTL)
- **Architectural style**: Modora Modular Monolith with strict layered DDD (`domain/` pure Python, `application/` use cases + transactions + scoped reads, `api/` thin HTTP transport, `models.py`/`migrations/` persistence).

## Constitution & DDD Guardrails

- `apps/catalog/domain/providers.py` imports ONLY stdlib + `apps/catalog/domain/*` (zero Django/ORM/DRF imports).
- `apps/catalog/` MUST NOT import `apps.workspaces.models.Branch` or `Department`. Validate `(branch_id, department_id)` strictly via `apps/workspaces/application/permissions.py:validate_active_org_scope` and resolve actor scope via `resolve_membership_scope`.
- `apps/catalog/api/` MUST NOT import `domain/` or ORM `models` directly.
- Record `WorkspaceAuditEntry` strictly via `apps/workspaces/application/audit.py:record_org_assignment_audit` inside the same `transaction.atomic(durable=True)` block as `record_event(...)`.
- Follow the global lock order: `Workspace -> Membership -> IdempotencyRecord -> Provider -> DepartmentProviderAssignment`.
- Zero regressions to solo workspaces (zero branches/departments) or P3.04 / P6.02 / P6.03 workflows.

---

## Backend Layered Design (`apps/`, `modora/`, `deploy/`, `tests/`)

### 1. Workspaces Audit & Integrations Event Registry

- `apps/workspaces/domain/audit.py`: add `ASSIGNMENT_CHANGED = "assignment.changed"` and `ORG_ASSIGNMENT_AUDIT_ACTIONS = frozenset({ASSIGNMENT_CHANGED})`.
- `apps/workspaces/models.py`: add `"assignment.changed"` to `WorkspaceAuditEntry` `workspace_audit_valid_action` check constraint.
- `apps/workspaces/migrations/0019_org_scheduling_audit.py`: migration updating `workspace_audit_valid_action` check constraint (depends on `0018_legal_entitlement_and_audit`).
- `apps/workspaces/application/audit.py`: add `record_org_assignment_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id)` enforcing `in_atomic_block`, `action in ORG_ASSIGNMENT_AUDIT_ACTIONS`, and forbidden PII key guard (`name`, `display_name`, `description`, `email`, `phone`, `token`).
- `apps/integrations/domain/webhooks.py`: add `"assignment.changed"` to `ALLOWED_EVENT_TYPES`.

### 2. Catalog Persistence & Pure Domain (`apps/catalog/`)

- `apps/catalog/models.py`: add `DepartmentProviderAssignment` model with constraints and indexes from [data-model.md](data-model.md).
- `apps/catalog/migrations/0010_department_provider_assignment.py`: migration creating `DepartmentProviderAssignment` (depends on `0009_bookable_resource`).
- `apps/catalog/domain/providers.py`: add `DEPARTMENT_ASSIGNMENT_CREATE_FIELDS`, `DEPARTMENT_ASSIGNMENT_PATCH_FIELDS`, `validate_department_assignment_create(data)`, and `validate_department_assignment_patch(data)` (pure Python).

### 3. Catalog Application Layer (`apps/catalog/application/providers.py`)

- Add `_DEPT_ASSIGNMENT_CURSOR = SignedCursorCodec("catalog.dept_assignments.cursor")`.
- Add `department_assignment_body(row)` and `department_assignment_snapshot(row)`.
- Add `_emit_department_assignment_event(...)` calling `record_event(..., event_type="assignment.changed", ...)` AND `record_org_assignment_audit(...)` atomically.
- Add `_scope_allows_filter(scope, branch_id, department_id) -> bool` helper:
  - If `scope.is_workspace_wide`: `True`.
  - If `branch_id is not None and branch_id != scope.branch_id`: `False`.
  - If `department_id is not None and scope.department_id is not None and department_id != scope.department_id`: `False`.
  - Otherwise `True`.
- Add `_provider_org_filter(workspace_id, *, branch_id=None, department_id=None) -> Q` using `Exists(DepartmentProviderAssignment...) | Exists(ProviderAssignment...)` so providers matching via either affiliation or location assignment are returned with **zero duplicates** in a **single query**.
- Update `ProviderService.list_providers`, `read_provider`, and `list_assignments`:
  - Replace `memberships_granting(..., READ_PROVIDERS).exists()` with `scope = resolve_membership_scope(account_id, workspace_id, READ_PROVIDERS)` (`if scope is None: raise ProviderNotFound`).
  - Apply `_scope_allows_filter` to incoming `branch_id`/`department_id` filters (`raise ProviderNotFound` if disallowed) and combine scope + requested filters cleanly.
- Add `ProviderService` methods (both session & `_by_credential`):
  - `list_department_assignments` / `list_department_assignments_by_credential`
  - `create_department_assignment` / `create_department_assignment_by_credential`
  - `update_department_assignment` / `update_department_assignment_by_credential`
  - `delete_department_assignment` / `delete_department_assignment_by_credential`
- Primary demotion helper `_demote_other_primary(workspace_id, provider_id, *, exclude_id=None, now)`: runs while holding `Provider.objects.select_for_update()`, updates any existing `is_primary=True` row for `(workspace_id, provider_id)` to `is_primary=False`, increments `version`, updates `updated_at`.

### 4. Catalog API, Transport, OpenAPI & Staging Proxy

- `apps/catalog/api/serializers.py`:
  - Extend `_PROVIDER_QUERY_KEYS` and `_ASSIGNMENT_QUERY_KEYS` with `"branch_id"`, `"department_id"`; parse canonical UUIDs and include in `build_provider_page_link` / `build_assignment_page_link`.
  - Add `parse_department_assignment_list_query`, `build_department_assignment_page_link`, and `parse_department_assignment_body`.
- `apps/catalog/api/provider_views.py`:
  - Add `department_provider_assignments_collection_endpoint` (`GET`, `POST`) and `department_provider_assignment_detail_endpoint` (`PATCH`, `DELETE`).
- `apps/catalog/api/urls.py`:
  - Register `department_provider_assignments` and `department_provider_assignments/<uuid:assignment_id>`.
- `apps/identity/api/session_transport.py`:
  - Add `/v1/department_provider_assignments` and `/v1/department_provider_assignments/` to `is_workspace_path`.
- `deploy/staging/nginx.conf`:
  - Add `department_provider_assignments` to the workspace-authenticated `/v1/` location regex.
- `modora/api/openapi.py`:
  - Add `DepartmentProviderAssignment`, `DepartmentProviderAssignmentCreateRequest`, `DepartmentProviderAssignmentPatchRequest`, `DepartmentProviderAssignmentPage` schemas; add `/v1/department_provider_assignments` and `/v1/department_provider_assignments/{id}` paths; add optional `branch_id`/`department_id` params on `/v1/providers` and `/v1/provider_assignments`.
- `tests/test_openapi_contract.py` & `tests/test_staging_contract.py`:
  - Update expected paths (`170`) and operations (`226`), assert new schema properties, and add `/v1/department_provider_assignments` staging route assertions.

---

## Frontend Layered Design (`frontend/src/`, `frontend/tests/`)

- `frontend/src/workspaces/catalogApi.ts`:
  - Add `DepartmentProviderAssignmentRecord`, `DepartmentProviderAssignmentPage`, `DepartmentProviderAssignmentInput` types.
  - Extend `listProviders` and `listProviderAssignments` with optional `branchId?: string` and `departmentId?: string` filters.
  - Add `listDepartmentProviderAssignments`, `createDepartmentProviderAssignment`, `updateDepartmentProviderAssignment` (with `If-Match`), and `deleteDepartmentProviderAssignment`.
- `frontend/src/i18n/messages.ts`:
  - Add bilingual EN/AR strings under `providersMessages` (or `departmentAssignments` sub-object) for department assignment section heading, branch/department selectors, primary toggle/badge (`Primary` / `أساسي`), promote-to-primary / demote / remove buttons, filter controls, empty states, and conflict/stale error messages.
- `frontend/src/workspaces/WorkspaceProviders.tsx`:
  - Defensively load active workspace branches & departments (`listBranches`, `listDepartments` from `organizationApi.ts`; ignore `404`/empty gracefully for solo workspaces).
  - Add optional Branch/Department filter dropdowns on the provider list.
  - Add a cohesive **Department Assignments** section inside `WorkspaceProviders.tsx`:
    - Form: select active Provider, cascading active Branch -> active Department, optional `is_primary` checkbox, submit button.
    - List: displays each assignment with provider display name, branch & department localized labels, `Primary` badge when `is_primary`, Promote/Demote button (`PATCH` with `If-Match`), and Remove button (`DELETE`).
    - Dispatches `workspace-authority-lost` on `401`/`404` session authority loss.
    - Responsive layout with zero horizontal overflow at 320px RTL.
- `frontend/tests/workspace-department-providers.spec.ts` *(new)*:
  - Playwright E2E covering EN (LTR desktop) and AR (RTL 320px mobile + desktop):
    1. Filter providers by branch & department.
    2. Assign provider to Cardiology (`is_primary: true`) and Internal Medicine (`is_primary: false`).
    3. Promote Internal Medicine to primary (`PATCH` with `If-Match`) and verify badge moves.
    4. Remove Cardiology assignment (`DELETE`).
    5. Verify `409 conflict` error notice on duplicate assignment and `404` authority-loss concealment.
    6. Verify zero horizontal overflow at 320px RTL.

---

## Disjoint File Ownership Map (Zero Overlap)

### Backend Lane (`backend-impl`)
- `apps/workspaces/domain/audit.py`
- `apps/workspaces/models.py`
- `apps/workspaces/migrations/0019_org_scheduling_audit.py` *(new)*
- `apps/workspaces/application/audit.py`
- `apps/integrations/domain/webhooks.py`
- `apps/catalog/models.py`
- `apps/catalog/migrations/0010_department_provider_assignment.py` *(new)*
- `apps/catalog/domain/providers.py`
- `apps/catalog/application/providers.py`
- `apps/catalog/api/serializers.py`
- `apps/catalog/api/provider_views.py`
- `apps/catalog/api/urls.py`
- `apps/identity/api/session_transport.py`
- `deploy/staging/nginx.conf`
- `modora/api/openapi.py`
- `tests/test_openapi_contract.py`
- `tests/test_staging_contract.py`
- `apps/catalog/tests/test_department_provider_policy.py` *(new)*
- `apps/catalog/tests/test_department_provider_assignments.py` *(new)*

### Frontend Lane (`frontend-impl`)
- `frontend/src/workspaces/catalogApi.ts`
- `frontend/src/workspaces/WorkspaceProviders.tsx`
- `frontend/src/i18n/messages.ts`
- `frontend/tests/workspace-department-providers.spec.ts` *(new)*
