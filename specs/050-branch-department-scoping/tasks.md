# Tasks: Scope Roles by Branch and Department (P6.02)

**Feature**: `050-branch-department-scoping`  
**Branch**: `feat/teams-and-locations`  
**Design references**: [spec.md](spec.md) · [data-model.md](data-model.md) · [contracts/branch-department-scoping.md](contracts/branch-department-scoping.md) · [plan.md](plan.md)

## Parallel Ownership Rules

- **Backend Implementer** owns ONLY files under `apps/`, `modora/`, `deploy/`, and `tests/` (`T001`–`T012`).
- **Frontend Implementer** owns ONLY files under `frontend/` (`T013`–`T016`).
- **Zero shared files** exist between Backend and Frontend tracks. Both tracks can execute in parallel immediately because every API path, header, payload, ETag format, and error code is locked in [contracts/branch-department-scoping.md](contracts/branch-department-scoping.md).
- **Strict DDD Guardrails**:
  - `apps/*/domain/` MUST NOT import Django, DRF, Celery, or Redis.
  - `apps/*/api/` MUST NOT import `domain/`, ORM `models`, or `infrastructure/` (import any permission constants/helpers from `application/`).
  - `apps/*/application/` MUST NOT import `infrastructure/` directly (wire via `bootstrap.py`).
  - Zero cross-app ORM ForeignKeys between `catalog.Location` and `workspaces.Branch`/`Department` (use UUID fields + `apps/workspaces/application/permissions.py` public interface).

---

## Phase 1 — Pure Domain Rules, Persistence & Integrations Catalog (Backend Track)

**Goal**: Implement pure organization/scope domain rules, PostgreSQL models and migrations (`Branch`, `Department`, scoped `Membership`/`StaffInvitation`/`Location`), credential scopes, audit actions, and webhook event types.

- [ ] **T001 [P]** Implement pure organization & scope domain rules and update workspace/catalog domain modules in `apps/workspaces/domain/organization.py`, `apps/workspaces/domain/permissions.py`, `apps/workspaces/domain/audit.py`, `apps/workspaces/domain/support_access.py`, and `apps/catalog/domain/locations.py`:
  - In `apps/workspaces/domain/organization.py` (new, pure Python — zero Django/DB/Redis imports): define `ORG_STATUSES = ("active", "archived")`, `CODE_PATTERN`, `MAX_NAME_LENGTH = 120`, frozen dataclass `ActorScope(membership_id, role, branch_id, department_id, is_workspace_wide)`, and `WORKSPACE_WIDE_SCOPE`. Implement `validate_org_name`, `validate_org_code`, `validate_org_status_filter`, `validate_scope_hierarchy`, `format_org_etag`, `parse_org_etag`, `scope_allows_target`, `scope_allows_branch`, and `scope_allows_department` matching [data-model.md](data-model.md) §5.3.
  - In `apps/workspaces/domain/permissions.py`: add `READ_BRANCHES = "branches:read"` and `READ_DEPARTMENTS = "departments:read"` (`_STAFF_OPERATIONAL`), plus `WRITE_BRANCHES = "branches:write"` and `WRITE_DEPARTMENTS = "departments:write"` (`_OWNER_ONLY`).
  - In `apps/workspaces/domain/audit.py` and `apps/workspaces/domain/support_access.py`: add `BRANCH_CREATED`, `BRANCH_UPDATED`, `BRANCH_ARCHIVED`, `DEPARTMENT_CREATED`, `DEPARTMENT_UPDATED`, `DEPARTMENT_ARCHIVED`, and `MEMBERSHIP_SCOPE_UPDATED` constants and register all 7 in `ALLOWED_AUDIT_ACTIONS`.
  - In `apps/catalog/domain/locations.py`: allow optional `"branch_id"` and `"department_id"` (canonical UUID string or `None`) in `CREATE_FIELDS` and `PATCH_FIELDS`, validating hierarchy (`department_id` requires `branch_id` when both provided on create).
  - **Completion check**: `uv run python -c "import apps.workspaces.domain.organization, apps.workspaces.domain.permissions, apps.catalog.domain.locations"` succeeds with zero Django imports inside `domain/organization.py`.

- [ ] **T002 [P]** Extend credential scopes, webhook events, and integration migration in `apps/integrations/domain/credentials.py`, `apps/integrations/domain/webhooks.py`, `apps/integrations/models.py`, `apps/integrations/migrations/0013_branch_credential_scopes.py`, `apps/integrations/application/events.py`, and `apps/integrations/tests/test_credential_storage.py`:
  - In `apps/integrations/domain/credentials.py`: add `BRANCHES_READ = "branches:read"` (`4096`) and `BRANCHES_WRITE = "branches:write"` (`8192`) to `SCOPE_BITS`.
  - In `apps/integrations/models.py` and `apps/integrations/migrations/0013_branch_credential_scopes.py`: update `api_cred_valid_scopes` constraint on `ApiCredential` to `scope_mask__gte=1, scope_mask__lte=16383`.
  - In `apps/integrations/domain/webhooks.py`: add `"branch.created"`, `"branch.updated"`, `"branch.archived"`, `"department.created"`, `"department.updated"`, `"department.archived"`, `"membership.scope_updated"` to `ALLOWED_EVENT_TYPES`.
  - In `apps/integrations/application/events.py`: add transactional helpers `record_branch_event`, `record_department_event`, and `record_membership_scope_updated`, and add optional `branch_id=None, department_id=None` fields to `record_membership_invited` and `record_membership_accepted` per [contracts/branch-department-scoping.md](contracts/branch-department-scoping.md) §3.
  - In `apps/integrations/tests/test_credential_storage.py`: update out-of-range check `self.reject(scope_mask=4096)` to `self.reject(scope_mask=16384)`.
  - **Completion check**: `uv run python manage.py makemigrations integrations --check --dry-run` passes.

- [ ] **T003** Add `Branch`, `Department`, and scope columns/constraints/migrations in `apps/workspaces/models.py`, `apps/workspaces/migrations/0008_branches_departments_and_scopes.py`, `apps/catalog/models.py`, `apps/catalog/migrations/0007_location_branch_department.py`, and `tests/test_migration_upgrade.py` (depends on T001):
  - In `apps/workspaces/models.py` + migration `0008_branches_departments_and_scopes.py`: add `Branch` and `Department` with all constraints/indexes, add nullable `branch` / `department` FKs + `ws_membership_scope_hierarchy` & `staff_inv_scope_hierarchy` constraints and `ws_membership_ws_scope_idx` index, and expand `WorkspaceAuditEntry.workspace_audit_valid_action` with the 7 new P6.02 actions per [data-model.md](data-model.md).
  - In `apps/catalog/models.py` + migration `0007_location_branch_department.py`: add nullable `branch_id` and `department_id` UUIDFields + `catalog_location_scope_hierarchy` constraint + `catalog_loc_ws_scope_idx` index on `Location`.
  - In `tests/test_migration_upgrade.py`: in `AuditUpgradeTests`, assert upgraded `Membership` rows also preserve `branch_id is None` and `department_id is None`.
  - **Completion check**: `uv run python manage.py makemigrations --check --dry-run` passes cleanly.

**Checkpoint (Phase 1)**: All schemas, constraints, migrations, scopes, and event types are in place.

---

## Phase 2 — Scope Resolution, Organization Service & Scoped Staff Updates (Backend Track)

**Goal**: Implement centralized fail-closed scope resolution (`ActorScope`), `OrganizationService` (Branches & Departments), and scoped invitations + `PATCH /v1/memberships/{id}`.

- [ ] **T004 [US1][US2][US3]** Implement centralized scope resolution and audit support in `apps/workspaces/application/permissions.py` and `apps/workspaces/application/audit.py` (depends on T001, T003):
  - In `apps/workspaces/application/permissions.py`:
    - Re-export `ActorScope`, `WORKSPACE_WIDE_SCOPE`, `scope_allows_target`, `scope_allows_branch`, `scope_allows_department` from `apps.workspaces.domain.organization`.
    - Implement `resolve_membership_scope(account_id, workspace_id, permission: str, *, lock=False) -> ActorScope | None`: locks `Workspace` then granting `Membership` when `lock=True`, verifies any assigned `branch` is `status="active"` & same workspace and any assigned `department` is `status="active"` & same `(workspace, branch)` (failing closed -> `None` otherwise), and returns `ActorScope`.
    - Implement `validate_active_org_scope(workspace_id, branch_id, department_id) -> bool`.
    - Implement `scope_location_filter(scope: ActorScope, *, prefix: str = "") -> Q`.
  - In `apps/workspaces/application/audit.py`: extend `record_staff_audit` (or add `record_org_audit`) to accept the 7 new P6.02 audit actions with strictly PII-free `changed_fields` inside `connection.in_atomic_block`.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/workspaces/tests/test_membership_permissions.py apps/workspaces/tests/test_audit.py` passes.

- [ ] **T005 [US1][US2][US4]** Implement `OrganizationService`, rate limits, and extend `StaffManagementService` in `apps/workspaces/infrastructure/rate_limits.py`, `modora/settings.py`, `apps/workspaces/application/organization.py`, `apps/workspaces/application/staff.py`, and `apps/workspaces/bootstrap.py` (depends on T002, T004):
  - In `modora/settings.py` and `apps/workspaces/infrastructure/rate_limits.py`: add `WORKSPACE_ORG_RATE_NAMESPACE`, `WORKSPACE_ORG_LIMITS`, `"write"` bucket in `WORKSPACE_STAFF_LIMITS`, and `OrganizationAdmission`.
  - In `apps/workspaces/application/organization.py` (new): re-export `READ_BRANCHES`, `WRITE_BRANCHES`, `READ_DEPARTMENTS`, `WRITE_DEPARTMENTS` and implement `OrganizationService` covering all 10 Branch/Department operations (`list_branches`, `get_branch`, `create_branch`, `update_branch`, `archive_branch`, `list_departments`, `get_department`, `create_department`, `update_department`, `archive_department`) with `ActorScope` read filtering, `IdempotencyService.run_atomic`, `If-Match` version checks, active-department archive guard (`409 conflict`), audit capture, and outbox events per [contracts/branch-department-scoping.md](contracts/branch-department-scoping.md).
  - In `apps/workspaces/application/staff.py`:
    - Include `branch_id` and `department_id` in `membership_body`, `invitation_body`, and `list_accessible_workspaces`.
    - Extend `create_invitation` to accept/validate optional `branch_id`/`department_id` via `validate_active_org_scope`, include in idempotency fingerprint, save on `StaffInvitation`, and emit in `membership.invited`.
    - Extend `accept_invitation` to verify invitation's `branch_id`/`department_id` are still active (`InvalidStaffTransition` if archived) and copy them onto the created/reactivated `Membership`.
    - Add `update_membership_scope(actor, workspace_id, membership_id, *, patch, expected_etag, idempotency_key=None, request_id=None)` enforcing required `If-Match`, owner/revoked protection (`InvalidStaffTransition`), `validate_active_org_scope`, deterministic `Workspace -> Membership` locking, and transactional `membership.scope_updated` audit + event.
  - In `apps/workspaces/bootstrap.py`: add `organization_service()`.
  - **Completion check**: `uv run python -c "from apps.workspaces.bootstrap import organization_service, staff_management_service; organization_service(); staff_management_service()"` succeeds.

---

## Phase 3 — Cross-Module Scope Enforcement in Catalog & Booking (Backend Track)

**Goal**: Enforce `ActorScope` consistently across every `catalog` location/schedule read and every `booking` operational read/write without breaking solo workspaces or unscoped staff.

- [ ] **T006 [US2][US3]** Enforce scope and add location branch/department linkage in `apps/catalog/application/locations.py`, `apps/catalog/api/serializers.py`, `apps/catalog/application/schedules.py`, and `apps/catalog/application/schedule_exceptions.py` (depends on T003, T004):
  - In `apps/catalog/application/locations.py` and `apps/catalog/api/serializers.py`:
    - Include `branch_id` and `department_id` in `location_body` and `_emit_location_event`.
    - Validate optional `branch_id` / `department_id` on `create_location` / `update_location` via `validate_active_org_scope` under `Workspace` lock (`LocationValidation` on invalid/mismatched/archived/cross-tenant scope).
    - Support optional `branch_id` / `department_id` query filters in `parse_location_list_query` and `build_location_page_link`.
    - On `list_locations` and `get_location`, resolve `ActorScope` via `resolve_membership_scope(account_id, workspace_id, READ_LOCATIONS)` (or `WORKSPACE_WIDE_SCOPE` for Bearer); filter lists with `scope_location_filter(scope)` and raise `LocationNotFound` for out-of-scope single reads.
  - In `apps/catalog/application/schedules.py` and `apps/catalog/application/schedule_exceptions.py`:
    - Return `ActorScope` from `ScheduleService._authorize` using `resolve_membership_scope(..., READ_SCHEDULES)` for session reads (`WORKSPACE_WIDE_SCOPE` for Bearer).
    - Verify target `Location(workspace_id, location_id)` satisfies `scope_allows_target(scope, branch_id=loc.branch_id, department_id=loc.department_id)` in `ScheduleService.read` and `read_date_rule`; raise `ScheduleNotFound` otherwise.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/catalog/tests/test_locations.py apps/catalog/tests/test_schedules.py apps/catalog/tests/test_schedule_exceptions.py` passes.

- [ ] **T007 [US3]** Enforce `ActorScope` across all booking operations in `apps/booking/application/authority.py`, `availability.py`, `reservations.py`, `decisions.py`, `calendar.py`, `rescheduling.py`, `cancellations.py`, `outcomes.py`, `notifications.py`, and `daily_summary.py` (depends on T003, T004):
  - In `apps/booking/application/authority.py`: add `authorize_scoped(actor, workspace_id, permission, *, write=False, lock=False) -> tuple[str, UUID, ActorScope]` using `resolve_membership_scope(account, workspace_id, permission, lock=lock)` for `BookingSession` and `WORKSPACE_WIDE_SCOPE` for `BookingCredential`; keep `authorize()` returning `(actor_type, actor_id)` for backward compatibility.
  - Enforce `scope` via `scope_location_filter(scope, prefix="location__")` on list/aggregate reads (`DecisionService.list_appointments`, `CalendarService.list_calendar`, `DailySummaryService`, `AvailabilityService.offerings`) and `scope_allows_target(scope, branch_id=location.branch_id, department_id=location.department_id)` under lock on single-target reads/writes (`AvailabilityService.availability`, `ReservationService.reserve` & `.read`, `DecisionService.decide`, `RescheduleService.reschedule`, `CancellationService.cancel`, `OutcomeService.record_outcome`, `NotificationHistoryService.list_for_appointment`), raising `BookingNotFound` (`404`) when out of scope.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/booking/tests/` passes with zero regressions.

---

## Phase 4 — HTTP Endpoints, Session Transport, OpenAPI 3.1.0 & Staging Proxy (Backend Track)

**Goal**: Expose all 6 new paths / 11 new operations cleanly via thin API views, update session transport origin/Vary rules, publish OpenAPI 3.1.0 (`89` paths / `118` ops), and update staging Nginx routing.

- [ ] **T008 [US1][US2][US4]** Implement thin HTTP views, URL routing, session transport, OpenAPI 3.1.0, and staging Nginx updates in `apps/workspaces/api/organization_views.py`, `apps/workspaces/api/staff_views.py`, `apps/workspaces/api/urls.py`, `apps/identity/api/session_transport.py`, `modora/api/openapi.py`, `deploy/staging/nginx.conf`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py` (depends on T005, T006, T007):
  - In `apps/workspaces/api/organization_views.py` (new — import ONLY from `application/`, NEVER `domain/` or ORM `models`!): implement `branches_collection_endpoint`, `branch_detail_endpoint`, `branch_archive_endpoint`, `departments_collection_endpoint`, `department_detail_endpoint`, `department_archive_endpoint` with dual-channel session + Bearer, CSRF, `Cache-Control: no-store`, `ETag`, `If-Match`, `Idempotency-Key`, `Idempotent-Replayed`, and Problem Details mapping.
  - In `apps/workspaces/api/staff_views.py`: extend `membership_detail_endpoint` to handle `PATCH /v1/memberships/{id}` (`If-Match` required, optional `Idempotency-Key`, body subset of `{"branch_id", "department_id"}`) and extend `staff_invitations_endpoint` (`POST`) to allow optional `"branch_id"` and `"department_id"`.
  - In `apps/workspaces/api/urls.py`: register `branches`, `branches/<uuid:branch_id>`, `branches/<uuid:branch_id>/archive`, `departments`, `departments/<uuid:department_id>`, `departments/<uuid:department_id>/archive`.
  - In `apps/identity/api/session_transport.py`: add `/v1/branches` and `/v1/departments` (exact and prefix `/`) to `is_workspace_path`, `Vary` (`Authorization`, `Modora-Workspace`), and `permitted()` (`Modora-Workspace` + `PATCH` `Origin` check for `/v1/branches/`, `/v1/departments/`, `/v1/memberships/`).
  - In `modora/api/openapi.py` and `tests/test_openapi_contract.py`: register `Branch`, `BranchCreate`, `BranchPatch`, `BranchPage`, `Department`, `DepartmentCreate`, `DepartmentPatch`, `DepartmentPage`, `MembershipScopePatch`, extended `Membership`/`StaffInvitation`/`Location` schemas, and all 6 new paths + 11 new ops (`89` paths / `118` operations).
  - In `deploy/staging/nginx.conf` and `tests/test_staging_contract.py`: include `branches|departments` in the private `/v1/...` proxy regex block behind staging basic auth and verify in `tests/test_staging_contract.py`.
  - **Completion check**: `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

---

## Phase 5 — Backend Verification Suite (Backend Track)

**Goal**: Prove every domain invariant, scope boundary, dual-channel contract, and real PostgreSQL concurrency race.

- [ ] **T009 [P] [US1][US2][US3]** Add pure domain policy tests in `apps/workspaces/tests/test_organization_policy.py` (depends on T001):
  - Test `validate_org_name`, `validate_org_code`, `validate_scope_hierarchy`, `format_org_etag`/`parse_org_etag`, full `scope_allows_target` truth table (workspace-wide, branch-scoped, dept-scoped, unscoped target, cross-branch/sibling-dept), `scope_allows_branch`, `scope_allows_department`, and `roles_granting` for `READ_BRANCHES`, `WRITE_BRANCHES`, `READ_DEPARTMENTS`, `WRITE_DEPARTMENTS`.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/workspaces/tests/test_organization_policy.py` passes.

- [ ] **T010 [P] [US1][US2][US3][US4]** Add comprehensive PostgreSQL API, RBAC, scope-enforcement, dual-channel, and tenant-isolation tests in `apps/workspaces/tests/test_branch_department_scoping.py` (depends on T008):
  - Branch & Department CRUD + archive via session AND Bearer (`branches:read`, `branches:write`), `If-Match` `428`/`412`, duplicate code `409`, branch archive blocked by active department `409`, same dept code allowed in different branches, cross-tenant `404` & `400` validation without leakage, audit entries & minimal PII-free outbox events.
  - Scoped staff invitation -> acceptance copies `(branch_id, department_id)` to `Membership`; archiving branch/dept before acceptance rejects acceptance with `409`; `PATCH /v1/memberships/{id}` updates scope with `If-Match`, blocks `owner` and `revoked` with `409`, clears scope back to workspace-wide.
  - Location assignment (`POST`/`PATCH /v1/locations` with `branch_id`/`department_id`, `GET /v1/locations?branch_id=...&department_id=...`, invalid/archived/cross-tenant rejected).
  - Full operational scope enforcement for branch-scoped and department-scoped `receptionist` and `provider` across `branches`, `departments`, `locations`, `schedules`, `schedule_exceptions`, `appointment_offerings`, `appointment_availability`, `appointments` (create, read, list, confirm, decline, reschedule, cancel, check-in, complete, no-show), `appointment_calendar`, `daily_summary`, and `notifications` — verifying uniform `404` on out-of-scope targets, fail-closed `404` when assigned branch/department is archived, and full backward compatibility for unscoped staff, owners, and public booking!
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/workspaces/tests/test_branch_department_scoping.py` passes.

- [ ] **T011 [US3]** Add real PostgreSQL `TransactionTestCase` concurrency tests in `apps/workspaces/tests/test_scope_concurrency.py` (depends on T008):
  - **Race 1 (Scope narrowing vs. in-flight appointment mutation)**: Owner narrows receptionist from Branch 1 to Branch 2 via `PATCH /v1/memberships/{id}` concurrently with receptionist confirming/reserving an appointment in Branch 1. Assert deterministic serialization: if scope update commits first, Branch 1 mutation fails with `404` and records zero events; if mutation commits first, the very next Branch 1 read/write from that receptionist fails immediately with `404`.
  - **Race 2 (Branch/Department archive vs. invitation acceptance)**: Owner archives department concurrently with invitee accepting an invitation scoped to that department. Assert deterministic serialization with zero active membership pointing to an archived department.
  - **Race 3 (Concurrent duplicate branch/department code creation with distinct idempotency keys)**: Exactly one returns `201`, the other returns `409 conflict`.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/workspaces/tests/test_scope_concurrency.py` passes on PostgreSQL.

- [ ] **T012** Run full backend verification gate (depends on T009, T010, T011):
  - Run `uv run ruff check . && uv run ruff format --check . && bash scripts/verify-backend.sh && gitleaks detect --no-git --source . --redact`.

---

## Phase 6 — User Story 5: Bilingual AR/EN RTL/LTR Organization & Scope UI (Frontend Track — Parallel with Backend)

**Goal**: Deliver Branches & Departments management UI, optional Branch/Department selectors on Team invites, active membership scope editing, Location scope assignment, scoped staff badges, and full Playwright E2E coverage.

- [ ] **T013 [P] [US5]** Add `organizationApi.ts`, extend `staffApi.ts` and `catalogApi.ts`, and add bilingual messages in `frontend/src/workspaces/organizationApi.ts`, `frontend/src/workspaces/staffApi.ts`, `frontend/src/workspaces/catalogApi.ts`, and `frontend/src/i18n/messages.ts`:
  - In `frontend/src/workspaces/organizationApi.ts` (new): typed client for `listBranches`, `createBranch`, `updateBranch`, `archiveBranch`, `listDepartments`, `createDepartment`, `updateDepartment`, `archiveDepartment` with defensive `results: Array.isArray(data?.results) ? data.results : []` normalization, `If-Match`, `Idempotency-Key`, and `OrganizationApiError`.
  - In `frontend/src/workspaces/staffApi.ts`: add `branch_id: string | null`, `department_id: string | null` to `Membership`, `StaffInvitation`, and `AccessibleWorkspaceItem.membership`; extend `createStaffInvitation` with optional `branch_id`/`department_id`; add `updateMembershipScope(locale, workspaceId, membershipId, patch, etag, idempotencyKey)`.
  - In `frontend/src/workspaces/catalogApi.ts`: add optional `branch_id: string | null`, `department_id: string | null` to `Location` type and create/patch payloads.
  - In `frontend/src/i18n/messages.ts`: add complete EN/AR `organizationMessages` and scope labels/controls in `staffMessages` and `locationMessages`.
  - **Completion check**: `cd frontend && npm run typecheck` passes.

- [ ] **T014 [P] [US5]** Build `WorkspaceOrganization.tsx` and update `WorkspaceTeam.tsx` and `WorkspaceLocations.tsx` in `frontend/src/workspaces/WorkspaceOrganization.tsx`, `frontend/src/workspaces/WorkspaceTeam.tsx`, and `frontend/src/workspaces/WorkspaceLocations.tsx` (depends on T013):
  - In `frontend/src/workspaces/WorkspaceOrganization.tsx` (new): owner-only bilingual EN/AR RTL/LTR panel for creating, editing (`If-Match`), and archiving (`<dialog>` confirmation) Branches and Departments with cursor pagination, retry-safe `Idempotency-Key`, and `workspace-authority-lost` dispatch on `401`/`404`.
  - In `frontend/src/workspaces/WorkspaceTeam.tsx`: load active branches & departments defensively; add optional Branch selector and cascading Department selector to Invite Staff form (freezing `branch_id` and `department_id` inside `PendingInviteAttempt` so retries preserve the exact idempotency fingerprint!); render localized scope badge on every invitation and membership row; add "Edit scope" dialog on active non-owner memberships calling `updateMembershipScope` with `If-Match` + `Idempotency-Key`.
  - In `frontend/src/workspaces/WorkspaceLocations.tsx`: add optional Branch & cascading Department selectors when creating or editing a location and show assigned scope badge on each location row (gracefully tolerating empty/absent org responses).
  - **Completion check**: `cd frontend && npm run typecheck && npm run lint` passes.

- [ ] **T015 [US5]** Wire `WorkspaceOrganization` and scoped staff badges in `frontend/src/workspaces/WorkspacePage.tsx` and `frontend/src/session/AccountPage.tsx` (depends on T014):
  - In `frontend/src/workspaces/WorkspacePage.tsx`: mount `<WorkspaceOrganization locale={locale} workspace={workspace.id} />` for workspace owners; for scoped staff members, display their assigned scope badge cleanly in the workspace header (and immediately conceal on authority loss).
  - In `frontend/src/session/AccountPage.tsx`: display localized scope badge alongside the role badge for scoped staff memberships in the accessible workspaces list.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` passes.

- [ ] **T016 [US5]** Update schedule mock routes and add bilingual Playwright E2E suite in `frontend/tests/workspace-schedule.spec.ts` and `frontend/tests/workspace-organization.spec.ts` (depends on T015):
  - In `frontend/tests/workspace-schedule.spec.ts`: add `case "/v1/branches":` and `case "/v1/departments":` to the empty-page mock block alongside `/v1/memberships` and `/v1/staff_invitations` so eagerly-mounted owner panels never trigger `404` revalidation loops.
  - In `frontend/tests/workspace-organization.spec.ts` (new): test EN (LTR desktop) and AR (RTL, 320px mobile with zero horizontal overflow + desktop):
    1. Owner creates a branch and department, edits the branch, attempts/completes department archive via dialog, and archives branch.
    2. Owner invites a `receptionist` scoped to Branch/Department, sees the scope badge, updates an active member's scope via dialog (`PATCH /v1/memberships/{id}` with `If-Match`), and assigns a location to Branch/Department.
    3. Scoped staff member views `/account` and `/account/workspace` showing their scope badge, and verifies immediate UI concealment when authority loss (`404`) occurs after scope narrowing/revocation.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes with **0 failed** across the entire Playwright suite.
