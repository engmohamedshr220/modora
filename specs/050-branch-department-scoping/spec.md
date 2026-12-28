# Feature Specification: Scope Roles by Branch and Department (P6.02)

**Feature Branch**: `feat/teams-and-locations`  
**Milestone**: P6.02 — Teams and locations  
**Created**: 2026-12-26  
**Status**: Ready for implementation  
**Dependencies**: P6.01 (Invite and revoke staff), P3.02–P3.04 (Locations, Services, Providers), P4.01–P4.13 (Schedules, Availability, Appointments)

## Overview

Multi-location clinics, salons, and service businesses often organize operations into branches (for example, Cairo and Alexandria) and departments within a branch (for example, Dental and Dermatology). While workspace owners retain full visibility across the entire workspace and solo workspaces continue to operate without creating any branches or departments, owners of growing teams need to create branches and departments, optionally link service locations to a branch or department, and restrict non-owner staff (`receptionist` and `provider`) to an authorized branch or department.

This feature introduces optional organizational scoping (`Workspace -> Branch -> Department`) across staff invitations, memberships, service locations, schedules, availability, and appointments—enforcing strict backend scope boundaries on every read and write with immediate effect when a member's scope changes or is revoked, while preserving 100% backward compatibility for unscoped solo workspaces and unscoped workspace-wide staff.

## User Scenarios & Testing

### User Story 1 — Manage Workspace Branches and Departments (Priority: P1)

A workspace owner (or an external integration with organization write scope) creates, lists, updates, and archives branches and departments within their workspace. Each branch belongs to one workspace, and each department belongs strictly to one branch of the same workspace.

**Why this priority**: Branches and departments are the foundational organizational scopes that invitations, memberships, and locations reference.

**Independent Test**: An owner creates two branches (`cairo`, `alex`) and two departments (`dental`, `derma`) inside `cairo`, updates a branch name with concurrency protection, attempts to archive a branch that still has an active department (rejected as conflict), archives the department, and then archives the branch cleanly.

**Acceptance Scenarios**:

1. **Given** an authenticated workspace owner, **When** they create a branch with a localized name (Arabic and/or English) and a unique workspace code using a retry key, **Then** the branch is created in `active` status with a version tag, and a `branch.created` event and audit entry are recorded atomically.
2. **Given** an active branch in the workspace, **When** the owner creates a department inside that branch with a localized name and a code unique within that branch, **Then** the department is created in `active` status linked to both the workspace and that branch, and a `department.created` event and audit entry are recorded atomically.
3. **Given** an owner attempts to create a department referencing a branch from another workspace, a nonexistent branch, or an archived branch, **When** the request is submitted, **Then** the request is rejected as a validation error without leaking whether the branch exists in another workspace.
4. **Given** an owner updates a branch or department name/code with a stale version tag, **When** the request is submitted, **Then** the request fails with a precondition-failed error (`412`) and leaves the record unchanged.
5. **Given** an active branch that still has at least one active department, **When** the owner attempts to archive the branch, **Then** the request fails with a conflict error (`409`); once its departments are archived, archiving the branch transitions it to `archived` and records `branch.archived` atomically.

---

### User Story 2 — Assign Scope to Staff Invitations, Memberships, and Service Locations (Priority: P1)

A workspace owner optionally assigns a `branch_id` (and optionally a `department_id` belonging to that branch) when inviting staff, when updating an active non-owner member's scope, and when creating or updating service locations. Workspace owners always remain workspace-wide, and existing unscoped workspaces, staff, and locations continue to work without requiring branches or departments.

**Why this priority**: Linking staff and locations to branches/departments establishes the exact authorization boundary enforced on operational workflows.

**Independent Test**: An owner invites a receptionist scoped to Branch A / Department 1, verifies acceptance copies that exact scope onto the resulting active membership, updates the receptionist's scope to Branch B (with version precondition), assigns Location 1 to Branch A / Department 1 and Location 2 to Branch B, and verifies owner memberships reject any attempt to narrow their scope.

**Acceptance Scenarios**:

1. **Given** an owner invites a `receptionist` or `provider` with a valid active `branch_id` (and optional active `department_id` inside that branch), **When** the invitation is created and later accepted by the matching verified user, **Then** the resulting active membership inherits that exact `(branch_id, department_id)` scope.
2. **Given** an owner invites staff or updates a membership/location with a `department_id` without a `branch_id`, or with a `department_id` belonging to a different branch, or with an archived/cross-tenant branch or department, **When** the request is submitted, **Then** it is rejected as a validation error with zero partial changes.
3. **Given** an active non-owner membership (`receptionist` or `provider`), **When** the owner updates its scope (narrowing to a branch/department, moving to another active branch/department, or clearing scope back to workspace-wide) with an exact version precondition, **Then** the membership scope updates atomically, a `membership.scope_updated` event and audit entry are recorded, and the next request from that member obeys the new scope immediately.
4. **Given** a workspace's `owner` membership (or a `revoked` membership), **When** an owner or API credential attempts to update its scope, **Then** the operation is rejected with `409 invalid_state_transition` because owners are always workspace-wide and revoked memberships cannot be modified.
5. **Given** an owner creates or updates a service location with an optional active `branch_id` and `department_id`, **When** the location is saved, **Then** the location stores those scope references and exposes them in location reads and location events, while solo-workspace locations without scope continue working identically with `null` scope fields.

---

### User Story 3 — Enforce Branch and Department Scope Across Operations and Concurrent Changes (Priority: P1)

When a `receptionist` or `provider` is scoped to a branch or department, every operational read and mutation across locations, schedules, schedule exceptions, availability, appointment offerings, appointments (create, read, list, calendar, daily summary, confirm, decline, reschedule, cancel, check-in, complete, no-show), appointment notifications, and branch/department reads is strictly restricted to their authorized scope. Out-of-scope targets fail uniformly as not found (`404`), and concurrent scope narrowing or archival takes effect immediately under deterministic locking.

**Why this priority**: Scope restrictions are a multi-tenant and least-privilege security boundary; partial enforcement or race windows would expose unauthorized appointments or allow cross-branch mutations.

**Independent Test**: Scope Receptionist A to Branch 1 / Dept 1 and Receptionist B to Branch 1 (all departments). Verify Receptionist A sees and mutates only appointments/locations/schedules in Dept 1 and receives `404` for Dept 2 and Branch 2; verify Receptionist B sees all departments in Branch 1 and receives `404` for Branch 2; race an owner narrowing Receptionist B's scope to Branch 2 while Receptionist B confirms an appointment in Branch 1 on real PostgreSQL and verify deterministic serialization with zero unauthorized mutations.

**Acceptance Scenarios**:

1. **Given** a `receptionist` scoped to Branch 1 (no department restriction), **When** they list locations, appointment offerings, appointments, calendar entries, or daily summaries, **Then** only records belonging to locations in Branch 1 are returned (locations in Branch 2 and unscoped locations are excluded).
2. **Given** a `receptionist` or `provider` scoped to Branch 1 / Dept 1, **When** they attempt to read or mutate a location, schedule, availability query, appointment, or appointment notification belonging to Branch 1 / Dept 2, Branch 1 (unassigned department), Branch 2, or an unscoped location, **Then** the request is rejected with uniform `404 not_found`, zero state changes, zero events, and zero notifications.
3. **Given** a `receptionist` with no branch or department restriction (`branch_id = null, department_id = null`), **When** they perform permitted operational reads and writes, **Then** they retain workspace-wide operational access across all scoped and unscoped locations in the workspace (preserving P6.01 behavior).
4. **Given** a scoped staff member whose assigned branch or department is archived, **When** they attempt any operational read or write, **Then** access fails closed (`404 not_found`) until an owner reassigns their scope to an active branch/department or workspace-wide.
5. **Given** a concurrent race on PostgreSQL between an owner narrowing/changing a receptionist's membership scope from Branch 1 to Branch 2 and that receptionist mutating an appointment in Branch 1, **When** both execute simultaneously, **Then** deterministic locking ensures either the scope change commits first and the Branch 1 mutation fails with `404 not_found` (zero events), or the mutation commits first and the very next Branch 1 request from the receptionist fails immediately with `404 not_found`.

---

### User Story 4 — Dual-Channel External API, Credential Scopes, and Tenant Isolation (Priority: P2)

External integrations using Bearer API credentials with `branches:read` / `branches:write` and `memberships:read` / `memberships:write` can manage branches, departments, scoped invitations, membership scopes, and scoped locations through the exact same application services, idempotency guarantees, rate limits, audit capture, and minimal webhook events as the dashboard.

**Why this priority**: Modora's platform rule requires every domain capability to work through both the dashboard and the documented Developer API with signed outbound webhooks.

**Independent Test**: Issue a workspace credential with `branches:read`, `branches:write`, `memberships:write`, and `catalog:write`; create a branch and department, assign a location, invite scoped staff, update a membership scope, verify signed minimal events (`branch.created`, `department.created`, `membership.scope_updated`) contain zero PII, and verify cross-tenant IDs return `404 not_found` and missing scopes return `403 permission_denied`.

**Acceptance Scenarios**:

1. **Given** a Bearer API credential with `branches:read` and `branches:write`, **When** it lists, creates, updates, and archives branches and departments in its workspace, **Then** all operations succeed under the same validation, `If-Match`, `Idempotency-Key`, rate limits, audit capture, and outbox events as session calls.
2. **Given** a Bearer API credential missing `branches:write` (or attempting to target a branch/department/membership belonging to another workspace), **When** it invokes the operation, **Then** missing scope returns `403 permission_denied` and cross-tenant IDs return `404 not_found`.
3. **Given** a webhook endpoint subscribed to `branch.created`, `department.created`, or `membership.scope_updated`, **When** those transitions commit, **Then** minimal PII-free events are recorded in the same transaction; rolled-back transitions record zero events.

---

### User Story 5 — Bilingual Arabic/English RTL/LTR Organization & Scope UI (Priority: P2)

Workspace owners manage branches and departments, assign optional branch/department scopes to locations, staff invitations, and active staff memberships in Arabic (RTL) or English (LTR) on desktop and mobile (320px), and scoped staff members see their assigned scope clearly in their account and workspace views.

**Why this priority**: Owners and teams need an intuitive bilingual interface to configure organizational scopes and verify who has access to what.

**Independent Test**: Run Playwright E2E in English (LTR desktop) and Arabic (RTL 320px mobile & desktop): create a branch and department, archive a department via dialog, invite a staff member scoped to a branch/department, update an active member's scope, assign a location to a branch/department, and verify scoped staff badges and authority-loss concealment.

**Acceptance Scenarios**:

1. **Given** a workspace owner on the dashboard in English or Arabic, **When** they open the Branches & Departments panel, **Then** they can create, edit, and archive branches and departments with localized feedback, cursor pagination, and accessible confirmation dialogs.
2. **Given** a workspace owner on the Team panel, **When** they invite a staff member or edit an active non-owner member's scope, **Then** they can choose Workspace-wide, a specific active Branch, or a cascading active Department within that Branch, and see clear scope badges on every invitation and membership row.
3. **Given** a workspace owner on the Locations panel, **When** they create or edit a location, **Then** they can optionally link it to an active Branch and Department (or leave it unscoped).
4. **Given** a scoped staff member signed into the dashboard, **When** they view `/account` or `/account/workspace`, **Then** their assigned branch/department scope is displayed clearly, and if their scope is revoked or narrowed away from the active view, workspace content conceals immediately on authority loss.

---

### Edge Cases

- **Duplicate branch/department codes**: Creating two branches with the same normalized lowercase `code` in one workspace (or two departments with the same `code` inside the same branch) fails with `409 conflict`; reusing the same department `code` in two *different* branches of the same workspace is allowed.
- **Department moved or mismatched branch**: Updating a department cannot change its parent `branch_id` (parent branch is immutable after creation); passing a `department_id` whose `branch_id` differs from the supplied `branch_id` on an invitation, membership update, or location fails with `400 validation_error`.
- **Archived scope at invitation acceptance time**: If an owner archives the branch or department referenced by a `pending` invitation before the invitee accepts it, acceptance fails cleanly with `409 invalid_state_transition` (no membership created with an archived scope).
- **Re-inviting a previously revoked member with a new scope**: Accepting a new invitation for a previously revoked member reactivates their membership with the new invitation's `(role, branch_id, department_id)`.
- **Owner membership scope immutability**: Both DB constraints and application checks guarantee an `owner` membership ALWAYS has `branch_id = null` and `department_id = null`.
- **Public booking unaffected by internal staff scopes**: Public booking endpoints (`/v1/public/profiles/...`) resolve workspace and published locations directly without requiring staff scopes, so customers can book any published location whether scoped to a branch/department or unscoped.
- **Unscoped solo workspace backward compatibility**: Existing workspaces with zero branches and zero departments continue operating with zero required configuration changes; all existing `Location`, `Membership`, and `StaffInvitation` records default to `branch_id = null, department_id = null`.
- **Customer records in P6.02**: Customers remain workspace-scoped in P6.02 (scoped `receptionist` retains `customers:read`/`write` and `provider` retains `customers:read` within their workspace so they can record walk-in/phone appointments for customers at their assigned branch/department without breaking cross-branch repeat-customer matching).

## Functional Requirements

- **FR-001 (Branch & Department Entities and Integrity)**: Provide `Branch` (`workspace`, localized `name`, workspace-unique normalized `code`, `status` in `active`/`archived`, `version`) and `Department` (`workspace`, `branch`, localized `name`, branch-unique normalized `code`, `status` in `active`/`archived`, `version`) in `apps/workspaces`. Enforce Invariant I4 (`department.branch.workspace_id == department.workspace_id`) and prevent archiving a branch that still has `active` departments (`409 conflict`).
- **FR-002 (Branch & Department CRUD & Archive APIs)**: Expose dual-channel (session + Bearer) endpoints `GET/POST /v1/branches`, `GET/PATCH /v1/branches/{id}`, `POST /v1/branches/{id}/archive`, `GET/POST /v1/departments`, `GET/PATCH /v1/departments/{id}`, and `POST /v1/departments/{id}/archive` with cursor pagination, `ETag`/`If-Match` concurrency protection, required `Idempotency-Key` on creates/archives, optional `Idempotency-Key` on patches, shared Redis rate limiting, and `Cache-Control: no-store`.
- **FR-003 (Optional Scope on Staff Invitations & Memberships)**: Add optional `branch_id` and `department_id` to `StaffInvitation` and `Membership` with PostgreSQL check constraints ensuring `department_id` requires `branch_id` and `owner` memberships always have `branch_id = null, department_id = null`. Validate referenced branch/department belong to the workspace, match hierarchy, and are `active` on invitation creation, invitation acceptance, and membership scope updates.
- **FR-004 (Membership Scope Update Endpoint)**: Expose `PATCH /v1/memberships/{id}` (session `memberships:write` + CSRF or Bearer `memberships:write`) requiring `If-Match` and supporting optional `Idempotency-Key` to update `branch_id` and `department_id` on `active` non-owner memberships. Reject `owner` or `revoked` memberships with `409 invalid_state_transition`.
- **FR-005 (Cross-Module Location Scope Link)**: Add optional `branch_id` and `department_id` UUID fields (with hierarchy check constraint and composite index) to `catalog.Location`. Validate active workspace branch/department references strictly via `apps/workspaces` public application interface (`validate_active_org_scope`) without cross-app ORM joins. Support optional `branch_id`/`department_id` in `POST /v1/locations`, `PATCH /v1/locations/{id}`, `GET /v1/locations` filters, and location responses/events.
- **FR-006 (Centralized Scope Resolution & Fail-Closed Predicate)**: Extend `apps/workspaces/application/permissions.py` with `ActorScope`, `resolve_membership_scope(..., lock=False)`, and `scope_location_filter(scope, prefix="")`. Workspace-wide actors (`owner`, unscoped staff, workspace API credentials) pass all targets; branch-scoped staff match `target.branch_id == scope.branch_id`; department-scoped staff match `target.branch_id == scope.branch_id and target.department_id == scope.department_id`. Fail closed (`None` / `404`) if a scoped member's assigned branch or department is archived.
- **FR-007 (Operational Scope Enforcement Across Catalog & Booking)**: Enforce `ActorScope` across all operational endpoints for scoped `receptionist` and `provider` sessions:
  - `GET /v1/branches`, `GET /v1/branches/{id}`, `GET /v1/departments`, `GET /v1/departments/{id}` (scoped staff see only their authorized branch/department; out-of-scope IDs return `404`).
  - `GET /v1/locations`, `GET /v1/locations/{id}` (filtered/checked by scope; out-of-scope returns `404`).
  - `GET /v1/schedules/{provider_id}/{location_id}`, `/breaks`, `GET /v1/schedule_exceptions/{location_id}/{local_date}` (checked by target location scope; out-of-scope returns `404`).
  - `GET /v1/appointment_offerings`, `GET /v1/appointment_availability` (filtered/checked by target location scope; out-of-scope returns `404`).
  - `POST /v1/appointments`, `GET /v1/appointments`, `GET /v1/appointments/{id}`, `GET /v1/appointment_calendar`, `GET /v1/appointments/daily_summary`, `POST /v1/appointments/{id}/{confirm,decline,reschedule,cancel,check_in,complete,no_show}`, and `GET /v1/appointments/{id}/notifications` (filtered/checked by `location` scope under deterministic `Workspace -> Membership` lock on writes; out-of-scope returns `404`).
- **FR-008 (Transactional Audit Entries, Outbox Events & Credential Scopes)**: Add audit actions and webhook event types `branch.created`, `branch.updated`, `branch.archived`, `department.created`, `department.updated`, `department.archived`, and `membership.scope_updated` with minimal PII-free payloads recorded atomically with committed transitions. Add `branches:read` (`4096`) and `branches:write` (`8192`) API credential scopes (max scope mask `16383`).
- **FR-009 (OpenAPI 3.1.0, Session Transport & Staging Proxy)**: Register all 6 new paths and 11 new operations in `/v1/openapi.json` (updating totals from `83` paths / `107` operations to `89` paths / `118` operations), update `apps/identity/api/session_transport.py` (`is_workspace_path`, `Vary`, and `PATCH` origin checks for `/v1/branches/`, `/v1/departments/`, `/v1/memberships/`), and add `/v1/branches` and `/v1/departments` to `deploy/staging/nginx.conf`.
- **FR-010 (Bilingual Dashboard Organization & Scope UI)**: Build `WorkspaceOrganization` (Branches & Departments CRUD + archive dialogs), extend `WorkspaceTeam` (optional Branch/Department selectors on invite & membership scope update + scope badges), extend `WorkspaceLocations` (optional Branch/Department assignment), display scope badges on `AccountPage` and `WorkspacePage`, and cover EN (LTR) and AR (RTL, 320px + desktop) with Playwright E2E tests.

## Key Entities

- **Branch (`workspaces.Branch`)**: Workspace-owned organizational subdivision (`id`, `workspace`, bilingual `name`, workspace-unique `code`, `status`, `version`, timestamps).
- **Department (`workspaces.Department`)**: Branch-owned organizational subdivision (`id`, `workspace`, `branch`, bilingual `name`, branch-unique `code`, `status`, `version`, timestamps).
- **Membership (`workspaces.Membership`)**: Extended with optional `branch` and `department` FKs (always null for `owner`).
- **StaffInvitation (`workspaces.StaffInvitation`)**: Extended with optional `branch` and `department` FKs copied to `Membership` on acceptance.
- **Location (`catalog.Location`)**: Extended with optional `branch_id` and `department_id` UUID fields validated via `workspaces` application interface.
- **ActorScope (domain value object)**: Effective runtime authorization scope `(membership_id, role, branch_id, department_id, is_workspace_wide)` evaluated at every operational boundary.

## Success Criteria

- **SC-001 (Organizational Lifecycle & Integrity)**: Owners and authorized Bearer clients can create, list, update (with `ETag`/`If-Match`), and archive branches and departments with strict same-workspace/same-branch invariants, durable idempotency, transactional audit entries, and minimal PII-free outbox events.
- **SC-002 (End-to-End Scope Enforcement)**: Branch-scoped and department-scoped `receptionist` and `provider` staff can only view and mutate locations, schedules, availability, appointments, and notifications inside their assigned scope; every out-of-scope target returns uniform `404 not_found` with zero state changes or events; unscoped staff and owners retain full workspace-wide access.
- **SC-003 (Concurrency & Immediate Scope Effect)**: On real PostgreSQL `TransactionTestCase`, racing an owner changing/narrowing a receptionist's scope (or archiving their branch/department) against an in-flight appointment mutation serializes cleanly with zero split-brain writes and immediate denial on subsequent requests.
- **SC-004 (Backward Compatibility & Security)**: Existing solo-workspace P3–P5 workflows and unscoped P6.01 staff workflows pass with zero regressions; cross-tenant IDs return uniform `404 not_found`; owner memberships cannot be scoped; Redis rate limits fail closed on store outage.
- **SC-005 (Contract & Quality Gates)**: OpenAPI contract (`89` paths / `118` ops), staging Nginx contract, full backend PostgreSQL suite (`bash scripts/verify-backend.sh`), Ruff, Gitleaks, frontend format/lint/typecheck/build, and full Playwright E2E suite (including new AR/EN RTL/LTR organization & scoping tests) all pass with zero failures.

## Assumptions & Scope Boundaries

- **Included in P6.02**: Workspace `Branch` and `Department` lifecycle, optional scoping on `StaffInvitation`, `Membership`, and `catalog.Location`, operational scope enforcement across locations/schedules/availability/appointments/notifications/org reads, dual-channel API & credential scopes, transactional audit & events, and bilingual AR/EN RTL/LTR UI.
- **Deferred to P6.03**: Multi-location schedule coordination across authorized locations and shared-provider conflict detection across workspaces without disclosing other tenant details.
- **Out of Scope**: Branch-scoped API credentials (API credentials remain workspace-wide in v1 per `docs/domain-model.md`), branch-restricted CRM customers (customers remain workspace-scoped to preserve workspace identity/repeat policies), and deleting branches/departments with historical data (use archive).
