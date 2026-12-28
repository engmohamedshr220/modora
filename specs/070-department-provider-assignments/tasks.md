# Tasks: Manage Departments and Provider Assignments (P13.01)

**Feature**: `070-department-provider-assignments`  
**Branch**: `057-lead-capture` (shared working tree; do not switch branches or create worktrees)  
**Design references**: [spec.md](spec.md) · [data-model.md](data-model.md) · [contracts/department-provider-assignments.md](contracts/department-provider-assignments.md) · [plan.md](plan.md)

## Lane Split & Disjoint File Ownership

- **BACKEND Lane (`backend-impl`)**: Owns `T001`–`T008` — ONLY files under `apps/`, `modora/`, `deploy/`, and `tests/`.
- **FRONTEND Lane (`frontend-impl`)**: Owns `T009`–`T012` — ONLY files under `frontend/`.
- **Zero shared files** between lanes. Both lanes can start immediately in parallel against the locked API contract in [contracts/department-provider-assignments.md](contracts/department-provider-assignments.md).
- **Mandatory DDD Guardrails**:
  - `apps/catalog/domain/providers.py` MUST NOT import Django, DRF, ORM models, Celery, or Redis.
  - `apps/catalog/` MUST NOT import `apps.workspaces.models.Branch` or `Department` — use ONLY `apps/workspaces/application/permissions.py` (`validate_active_org_scope`, `resolve_membership_scope`) and `apps/workspaces/application/audit.py` (`record_org_assignment_audit`).
  - `apps/catalog/api/` MUST NOT import `domain/` or ORM `models` directly.

---

## BACKEND LANE (`T001`–`T008`)

### Phase 1 — Audit Registry, Event Type, Model & Domain Validation

- [x] **T001 [P]** Register `assignment.changed` audit action and webhook event type in `apps/workspaces/domain/audit.py`, `apps/workspaces/models.py`, `apps/workspaces/migrations/0019_org_scheduling_audit.py`, `apps/workspaces/application/audit.py`, and `apps/integrations/domain/webhooks.py`:
  - In `apps/workspaces/domain/audit.py`: add `ASSIGNMENT_CHANGED = "assignment.changed"` and `ORG_ASSIGNMENT_AUDIT_ACTIONS = frozenset({ASSIGNMENT_CHANGED})`.
  - In `apps/workspaces/models.py`: append `"assignment.changed"` to `WorkspaceAuditEntry` `workspace_audit_valid_action` check constraint.
  - Create `apps/workspaces/migrations/0019_org_scheduling_audit.py` (depends on `("workspaces", "0018_legal_entitlement_and_audit")`) updating `workspace_audit_valid_action`.
  - In `apps/workspaces/application/audit.py`: add `record_org_assignment_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id)` requiring `connection.in_atomic_block`, `action in ORG_ASSIGNMENT_AUDIT_ACTIONS`, `isinstance(metadata, dict)`, and rejecting PII keys `("name", "display_name", "description", "email", "phone", "token")`.
  - In `apps/integrations/domain/webhooks.py`: add `"assignment.changed"` to `ALLOWED_EVENT_TYPES`.
  - **Completion check**: `uv run python -c "from apps.workspaces.application.audit import record_org_assignment_audit; from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES; assert 'assignment.changed' in ALLOWED_EVENT_TYPES"` succeeds.

- [x] **T002 [P]** Add `DepartmentProviderAssignment` model, migration, and pure domain validators in `apps/catalog/models.py`, `apps/catalog/migrations/0010_department_provider_assignment.py`, and `apps/catalog/domain/providers.py`:
  - In `apps/catalog/models.py`: add `DepartmentProviderAssignment` (`id`, `workspace` FK `PROTECT`, `provider` FK `PROTECT` `related_name="department_assignments"`, `branch_id` `UUIDField`, `department_id` `UUIDField`, `is_primary` `BooleanField(default=False)`, `version` `PositiveIntegerField(default=1)`, `created_at`, `updated_at`) with all 4 constraints (`catalog_dept_prov_unique`, `catalog_dept_prov_one_primary`, `catalog_dept_prov_pos_version`, `catalog_dept_prov_valid_ts`) and 4 indexes (`catalog_dept_prov_ws_cur_idx`, `catalog_dept_prov_dept_idx`, `catalog_dept_prov_branch_idx`, `catalog_dept_prov_prov_idx`) specified in [data-model.md](data-model.md).
  - Create `apps/catalog/migrations/0010_department_provider_assignment.py` (depends on `("catalog", "0009_bookable_resource")`).
  - In `apps/catalog/domain/providers.py` (pure Python, zero Django imports): add `DEPARTMENT_ASSIGNMENT_CREATE_FIELDS = frozenset({"provider_id", "branch_id", "department_id", "is_primary"})`, `DEPARTMENT_ASSIGNMENT_PATCH_FIELDS = frozenset({"is_primary"})`, `validate_department_assignment_create(data) -> tuple[dict, list[tuple[str, str]]]` (requiring canonical UUIDs `provider_id`, `branch_id`, `department_id` and optional bool `is_primary` defaulting to `False`), and `validate_department_assignment_patch(data) -> tuple[dict, list[tuple[str, str]]]` (requiring non-empty dict with bool `is_primary`).
  - **Completion check**: `uv run python manage.py makemigrations --check --dry-run` passes with zero drift.

**Checkpoint (Phase 1)**: Schema, migrations, audit/webhook registries, and pure domain validators are ready.

---

### Phase 2 — Application Service, Lock Order & Fail-Closed ActorScope (US1, US2, US3)

- [x] **T003 [US1][US2][US3]** Implement `DepartmentProviderAssignment` use cases and fail-closed `ActorScope` provider/assignment filtering in `apps/catalog/application/providers.py` (depends on T001, T002):
  - Reuse `ProviderSnapshot` and `ProviderAssignmentPage` from `apps/catalog/application/ports.py`.
  - Add `_DEPT_ASSIGNMENT_CURSOR = SignedCursorCodec("catalog.dept_assignments.cursor")`, `department_assignment_body(row)`, `department_assignment_snapshot(row)`, and `_emit_department_assignment_event(...)` recording both `record_event(..., event_type="assignment.changed", data={...})` and `record_org_assignment_audit(...)` atomically with zero PII (per [contracts/department-provider-assignments.md](contracts/department-provider-assignments.md) §6).
  - Add `_scope_allows_filter(scope, branch_id, department_id) -> bool` and `_provider_org_filter(workspace_id, *, branch_id=None, department_id=None) -> Q` using `Exists(DepartmentProviderAssignment...) | Exists(ProviderAssignment...)` so `GET /v1/providers` returns zero duplicate rows in a single SQL query.
  - Update `ProviderService.list_providers`, `read_provider`, and `list_assignments`:
    - Replace `memberships_granting(account_id, workspace_id, READ_PROVIDERS).exists()` with `scope = resolve_membership_scope(account_id, workspace_id, READ_PROVIDERS)` (`if scope is None: raise ProviderNotFound`).
    - Enforce `_scope_allows_filter` for optional `branch_id` and `department_id` filters (`raise ProviderNotFound` when out-of-scope).
    - Apply scope + requested `branch_id`/`department_id` filters to `_list_providers_page` (via `_provider_org_filter`), `read_provider`, and `_list_assignments_page` (via `location__branch_id` / `location__department_id`).
  - Add session + credential methods to `ProviderService`:
    - `list_department_assignments` / `list_department_assignments_by_credential` (filters: `provider_id`, `branch_id`, `department_id`, `is_primary`; enforces `ActorScope` for session callers).
    - `create_department_assignment` / `create_department_assignment_by_credential`: validates via `validate_department_assignment_create`; under global lock order `Workspace -> Membership -> IdempotencyRecord -> Provider.select_for_update()`: validates `validate_active_org_scope(workspace_id, branch_id, department_id)` (`ProviderValidation([("department_id", "invalid")])` on failure), verifies provider exists (`ProviderNotFound`) and `provider.is_active` (`ProviderConflict` if inactive), demotes any prior primary for `(workspace_id, provider_id)` if `is_primary=True`, creates row (`IntegrityError -> ProviderConflict`), emits `assignment.changed` (`action="assigned"`) + audit.
    - `update_department_assignment` / `update_department_assignment_by_credential`: requires `If-Match` (`ProviderPreconditionRequired` if missing, `ProviderValidation` if malformed/`*`, `StaleProvider` if version mismatch), optional `Idempotency-Key`; after locking `Workspace` (+ `Membership` for session) and `IdempotencyRecord`, perform an unlocked read `provider_id = DepartmentProviderAssignment.objects.filter(pk=assignment_id, workspace_id=workspace_id).values_list("provider_id", flat=True).first()` (`ProviderNotFound` if `None`), then lock `Provider.objects.select_for_update().filter(pk=provider_id, workspace_id=workspace_id)` followed by `DepartmentProviderAssignment.objects.select_for_update().filter(pk=assignment_id, workspace_id=workspace_id)` (`ProviderNotFound` if concurrently deleted); no-op when `is_primary` unchanged (zero events/audit, unchanged version); when promoting `False -> True`, demotes any other primary for the same provider; increments `version`, updates `updated_at`, emits `assignment.changed` (`action="updated"`) + audit.
    - `delete_department_assignment` / `delete_department_assignment_by_credential`: locks `Workspace -> Membership -> DepartmentProviderAssignment`, deletes row (`ProviderNotFound` if missing), emits `assignment.changed` (`action="unassigned"`) + audit.
  - **Completion check**: `uv run python -c "import apps.catalog.application.providers"` succeeds.

---

### Phase 3 — HTTP Views, Transport, OpenAPI & Staging Proxy (US1, US2, US3)

- [x] **T004 [US1][US2][US3]** Wire HTTP serializers, views, and URLs in `apps/catalog/api/serializers.py`, `apps/catalog/api/provider_views.py`, and `apps/catalog/api/urls.py` (depends on T003):
  - In `apps/catalog/api/serializers.py`:
    - Add `"branch_id"`, `"department_id"` to `_PROVIDER_QUERY_KEYS` and `_ASSIGNMENT_QUERY_KEYS`; parse canonical UUIDs in `parse_provider_list_query` and `parse_assignment_list_query`; preserve them in `build_provider_page_link` and `build_assignment_page_link`.
    - Add `_DEPT_ASSIGNMENT_QUERY_KEYS = frozenset({"limit", "cursor", "provider_id", "branch_id", "department_id", "is_primary"})`, `parse_department_assignment_list_query`, `build_department_assignment_page_link`, and `parse_department_assignment_body` (returning `(data, if_match, idempotency_key)`).
  - In `apps/catalog/api/provider_views.py`:
    - Add `department_provider_assignments_collection_endpoint` (`GET`, `POST`) and `department_provider_assignment_detail_endpoint` (`PATCH`, `DELETE`) using dual-channel `_authenticate_bearer` (`catalog:read` / `catalog:write`) and `_session_precheck`, mapping errors via `_map_application_error` with `assignment_problem`, returning `Cache-Control: no-store`, `ETag`, `Idempotent-Replayed`, and `204` on `DELETE`.
  - In `apps/catalog/api/urls.py`: register `path("department_provider_assignments", ...)` and `path("department_provider_assignments/<uuid:assignment_id>", ...)`.
  - **Completion check**: `uv run python -c "import apps.catalog.api.urls"` succeeds.

- [x] **T005 [US1][US3]** Update session transport, staging Nginx, OpenAPI 3.1.0, and contract tests in `apps/identity/api/session_transport.py`, `deploy/staging/nginx.conf`, `modora/api/openapi.py`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py` (depends on T004):
  - In `apps/identity/api/session_transport.py`: add `path == "/v1/department_provider_assignments"` and `path.startswith("/v1/department_provider_assignments/")` to `is_workspace_path`.
  - In `deploy/staging/nginx.conf`: add `department_provider_assignments` to the `/v1/...` workspace-authenticated regex location.
  - In `modora/api/openapi.py`: add `DepartmentProviderAssignment`, `DepartmentProviderAssignmentCreateRequest`, `DepartmentProviderAssignmentPatchRequest`, `DepartmentProviderAssignmentPage` schemas; add `/v1/department_provider_assignments` (`get`, `post`) and `/v1/department_provider_assignments/{id}` (`patch`, `delete`); add optional `branch_id`/`department_id` query params on `GET /v1/providers` and `GET /v1/provider_assignments`.
  - In `tests/test_openapi_contract.py`: register the 2 new paths / 4 new ops (updating counts to `170` paths / `226` operations) and assert `DepartmentProviderAssignment` schema fields.
  - In `tests/test_staging_contract.py`: update Nginx regex expectation and add `/v1/department_provider_assignments` route assertions.
  - **Completion check**: `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

---

### Phase 4 — Backend Unit, Integration, N+1, and Concurrency Tests (US1, US2, US3)

- [x] **T006 [P] [US1]** Add pure domain unit tests in `apps/catalog/tests/test_department_provider_policy.py` (depends on T002):
  - Cover `validate_department_assignment_create` (valid with/without `is_primary`, missing required UUIDs, non-canonical UUIDs, unknown fields, non-bool `is_primary`) and `validate_department_assignment_patch` (valid bool `is_primary`, empty dict, unknown fields, non-bool `is_primary`).
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/catalog/tests/test_department_provider_policy.py` passes.

- [x] **T007 [US1][US2][US3]** Add real PostgreSQL integration, security, N+1, and concurrency tests in `apps/catalog/tests/test_department_provider_assignments.py` (depends on T005):
  - Session + Bearer (`catalog:read` / `catalog:write`) CRUD: create with `Idempotency-Key` replay & mismatch (`409 idempotency_key_reused`), missing `catalog:write` -> `403 permission_denied`, duplicate `(provider, department)` -> `409 conflict`, inactive provider -> `409 conflict`, archived/mismatched/cross-tenant `(branch_id, department_id)` -> `400 validation_error`, cross-tenant `provider_id`/`assignment_id` -> `404 not_found`.
  - `PATCH` `If-Match` missing (`428`), stale (`412`), no-op (`200`, unchanged version, 0 new events/audit), primary promotion atomically demoting prior primary, demotion to `false`, and `DELETE` (`204`).
  - Transactional `assignment.changed` outbox events + `WorkspaceAuditEntry` verification (assert zero PII keys such as `display_name`, `email`, `phone`, `token`; rolled-back writes emit 0 events/audit).
  - Fail-closed `ActorScope`: branch-scoped and department-scoped `receptionist`/`provider` on `GET /v1/providers`, `GET /v1/providers/{id}`, `GET /v1/provider_assignments`, `GET /v1/department_provider_assignments`; out-of-scope IDs and out-of-scope `branch_id`/`department_id` filters -> `404 not_found`; archived department -> fail closed `404`; non-owner write attempts -> `404`.
  - Deduplication & O(1) query-count guard (`CaptureQueriesContext`): provider assigned to 3 departments in one branch appears once in `GET /v1/providers?branch_id=...` with constant query count between 2 and 10 providers.
  - Real PostgreSQL `TransactionTestCase` concurrency test: two threads concurrently promoting two different departments of the same provider to `is_primary=True` serialize with zero deadlocks, zero `IntegrityError`s, and exactly 1 `is_primary=True` row at commit.
  - **Completion check**: `uv run python manage.py test apps.catalog.tests.test_department_provider_assignments apps.catalog.tests.test_providers` passes with 0 failures.

- [x] **T008** Run full backend gate for 070 (depends on T006, T007):
  - Run `uv run python manage.py makemigrations --check --dry-run && uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact && uv run pytest -p no:cacheprovider apps/catalog/tests/test_department_provider_policy.py tests/test_openapi_contract.py tests/test_staging_contract.py && uv run python manage.py test apps.catalog.tests.test_department_provider_assignments apps.catalog.tests.test_providers apps.workspaces.tests.test_organization`.

---

## FRONTEND LANE (`T009`–`T012`) — Parallel with Backend

**API Contract**: Implement strictly against [contracts/department-provider-assignments.md](contracts/department-provider-assignments.md).

- [x] **T009 [P] [US4]** Add department-provider assignment API client and org-scope filters in `frontend/src/workspaces/catalogApi.ts`:
  - Add `DepartmentProviderAssignmentRecord`, `DepartmentProviderAssignmentPage`, `DepartmentProviderAssignmentInput` types matching [contracts/department-provider-assignments.md](contracts/department-provider-assignments.md) §1–§3.
  - Extend `listProviders` and `listProviderAssignments` with optional `branchId?: string` and `departmentId?: string` query parameters.
  - Add `listDepartmentProviderAssignments`, `createDepartmentProviderAssignment` (with `Idempotency-Key`), `updateDepartmentProviderAssignment` (with `If-Match` from `etag` or `version`), and `deleteDepartmentProviderAssignment`.
  - **Completion check**: `cd frontend && npm run typecheck` passes.

- [x] **T010 [P] [US4]** Add EN/AR bilingual messages in `frontend/src/i18n/messages.ts`:
  - Add complete English and Arabic labels under `providersMessages` for branch/department filter controls, Department Assignments section heading, provider/branch/department selects, primary department checkbox and badge (`Primary` / `أساسي`), promote-to-primary / demote / remove buttons, solo-workspace empty state, and conflict/stale error messages.
  - **Completion check**: `cd frontend && npm run typecheck` passes.

- [x] **T011 [US4]** Integrate branch/department filtering and Department Assignments management into `frontend/src/workspaces/WorkspaceProviders.tsx` (depends on T009, T010):
  - Defensively load active branches (`listBranches`), active departments (`listDepartments`), and `listDepartmentProviderAssignments` (silently falling back to empty arrays if mocked tests or solo workspaces return `404`/transport error on org endpoints, without breaking `workspace-providers.spec.ts` or falsely triggering authority-loss on optional org endpoints; still dispatch `workspace-authority-lost` on `401`/`404` from primary provider/assignment endpoints).
  - Add optional Branch and Department filter selects above the provider list (passing `branchId`/`departmentId` to `listProviders`).
  - Add the Department Assignments section: cascading Branch -> Department select, Provider select, `is_primary` checkbox, submit button, assignment list with localized branch/department names + `Primary` badge, Promote/Demote button (`PATCH` with `If-Match`), and Remove button (`DELETE`).
  - Ensure responsive layout with zero horizontal overflow at 320px RTL.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` passes.

- [x] **T012 [US4]** Add bilingual Playwright E2E test suite in `frontend/tests/workspace-department-providers.spec.ts` (depends on T011):
  - Cover EN (LTR desktop) and AR (RTL 320px mobile + desktop):
    1. Filter providers by branch and department (verifying `GET /v1/providers?branch_id=...&department_id=...`).
    2. Create primary department assignment (`POST /v1/department_provider_assignments`) and secondary department assignment.
    3. Promote secondary department to primary (`PATCH /v1/department_provider_assignments/{id}` with `If-Match`) and verify primary badge updates.
    4. Remove assignment (`DELETE /v1/department_provider_assignments/{id}`).
    5. Verify `409 conflict` error alert on duplicate assignment and zero horizontal overflow at 320px RTL.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npx playwright test tests/workspace-department-providers.spec.ts tests/workspace-providers.spec.ts` passes with 0 failures.

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
