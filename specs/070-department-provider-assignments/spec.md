# Feature Specification: Manage Departments and Provider Assignments (P13.01)

**Feature Branch**: `057-lead-capture` (shared working tree; do not switch branches)  
**Milestone**: P13.01 — Organization scheduling  
**Created**: 2026-12-27  
**Status**: Ready for implementation  
**Dependencies**: P3.04 (`024-provider-assignments`), P6.02 (`050-branch-department-scoping`), P6.03 (`051-multi-location-schedule-coordination`), P7.01–P7.02 (`052`/`053`)

## Overview

Multi-department organizations (such as medical centers, clinics, and training institutes) organize staff and locations under `Workspace -> Branch -> Department` (delivered in P6.02) and map providers to `(service, location)` offerings (delivered in P3.04). However, organizations currently cannot affiliate providers directly with one or more departments, designate a provider's primary department, filter providers or service-location assignments by branch/department, or enforce `ActorScope` isolation on provider and assignment reads.

### What P13.01 Adds Beyond P3.04, P6.02, and P6.03

- **Already delivered (reused, not duplicated)**:
  - `workspaces.Branch` and `workspaces.Department` CRUD/archive (`/v1/branches`, `/v1/departments`) and `ActorScope` resolution (`P6.02`).
  - `catalog.Location` optional `(branch_id, department_id)` (`P6.02`).
  - `catalog.Provider` (`display_name`, `membership_id`, `linked_account_id`, `is_active`) and `catalog.ProviderAssignment` (`provider, service, location`) (`P3.04`, `P6.03`).
- **Added by P13.01**:
  1. **Many-to-many `DepartmentProviderAssignment` (`apps/catalog`)**: Assign any active workspace provider to one or more active `(branch_id, department_id)` pairs with an optional `is_primary` designation (at most one primary department per provider per workspace, enforced by PostgreSQL partial unique constraint and atomic demotion on promotion).
  2. **Dual-channel department-provider assignment API (`/v1/department_provider_assignments`, `/v1/department_provider_assignments/{id}`)**: Cursor-paginated list with `provider_id`, `branch_id`, `department_id`, `is_primary` filters; idempotent create; `If-Match`-protected `PATCH` for primary-department updates; atomic `DELETE`; and transactional PII-free `assignment.changed` outbox events + `WorkspaceAuditEntry` audit records.
  3. **Fail-closed `ActorScope` enforcement & org-scope filters on existing provider APIs**:
     - `GET /v1/providers` and `GET /v1/providers/{id}` gain optional `branch_id` and `department_id` filters and enforce `ActorScope` for branch/department-scoped staff (`receptionist`/`provider`), returning uniform `404 not_found` for out-of-scope providers or filter targets.
     - `GET /v1/provider_assignments` gains optional `branch_id` and `department_id` filters (matching `location.branch_id` / `location.department_id`) and enforces `ActorScope` for scoped staff.
  4. **Bilingual AR/EN RTL/LTR Department-Provider Assignments UI**: Integrated into `WorkspaceProviders` and `WorkspaceOrganization` (or a cohesive panel within `WorkspaceProviders`) so owners can assign providers to departments, toggle primary department, filter by branch/department, and remove assignments, while scoped staff see only their authorized department's providers.

## Clarifications (Resolved Autonomously)

1. **Multi-department vs single-department provider affiliation**: *Decision*: Many-to-many `DepartmentProviderAssignment` with at most one `is_primary=True` per `(workspace, provider)`. Real medical centers and multi-branch organizations routinely have doctors/specialists working in two departments (e.g., Cardiology + Internal Medicine, or Cairo Dental + Alex Dental). Solo workspaces require zero rows.
2. **Department archival with existing `DepartmentProviderAssignment` rows**: *Decision*: Archiving a department via P6.02 `POST /v1/departments/{id}/archive` continues to succeed without breaking P6.02 contracts. Creating a *new* `DepartmentProviderAssignment` targeting an archived department fails with `400 validation_error`. Existing assignments referencing an archived department remain readable to owners (for audit/cleanup) and fail closed for scoped staff because `resolve_membership_scope` already returns `None` when a member's department is archived.
3. **API credential scopes & entitlements**: *Decision*: Reuse `catalog:read` and `catalog:write` API scopes and `READ_PROVIDERS` / `WRITE_PROVIDERS` RBAC permissions (matching `Provider` and `ProviderAssignment`). No new module entitlement is required so any workspace using branches/departments and providers can manage department assignments immediately without entitlement migration friction.
4. **Webhook event & audit action naming**: *Decision*: Emit `assignment.changed` (per `docs/roadmap.md` developer contract table) with PII-free payload (`object: "department_provider_assignment"`, `action: "assigned" | "updated" | "unassigned"`, `id`, `provider_id`, `branch_id`, `department_id`, `is_primary`, `version`, `updated_at`) and record a matching `WorkspaceAuditEntry` (`action="assignment.changed"`) atomically in the same transaction.
5. **ActorScope visibility of providers**: *Decision*: A branch/department-scoped staff member (`receptionist` or `provider`) can read a provider if and only if that provider has at least one `DepartmentProviderAssignment` matching `ActorScope` OR at least one `ProviderAssignment` whose `location` matches `ActorScope`. Owners, unscoped staff, and workspace Bearer credentials retain full workspace-wide visibility.

## User Scenarios & Testing

### User Story 1 — Assign Providers to Departments and Manage Primary Department (Priority: P1)

A workspace owner (or `catalog:write` Bearer integration) assigns active providers to one or more active departments inside active branches, optionally marks one department as the provider's primary department, promotes/demotes the primary flag with optimistic concurrency (`ETag`/`If-Match`), and removes department assignments.

**Why this priority**: Department-to-provider affiliation is the core organizational scheduling building block for P13.01–P13.03.

**Independent Test**: Create Branch `cairo` with Departments `cardiology` and `internal_med`, create active Provider Dr. Salma, assign her to `cardiology` (`is_primary: true`) and `internal_med` (`is_primary: false`), promote `internal_med` to `is_primary: true` via `PATCH` with `If-Match` (verifying `cardiology` is atomically demoted to `is_primary: false`), verify duplicate `(provider, department)` returns `409 conflict`, and delete the `cardiology` assignment cleanly.

**Acceptance Scenarios**:

1. **Given** an active provider and an active `(branch_id, department_id)` pair in the same workspace, **When** the owner submits `POST /v1/department_provider_assignments` with an `Idempotency-Key`, **Then** the assignment is created (`201`) with `ETag`, and an `assignment.changed` (`action: "assigned"`) outbox event and `WorkspaceAuditEntry` are recorded atomically.
2. **Given** the same `Idempotency-Key` and identical payload is retried, **When** submitted again, **Then** the cached `201` response is replayed with `Idempotent-Replayed: true` and zero duplicate rows/events; reusing the key with a different payload returns `409 idempotency_key_reused`.
3. **Given** a provider already has a primary department (`cardiology`), **When** the owner assigns the provider to `internal_med` with `is_primary: true` (or `PATCH`es `internal_med` to `is_primary: true` with valid `If-Match`), **Then** `cardiology` is atomically updated to `is_primary: false` and `internal_med` becomes `is_primary: true` in one transaction with zero constraint violations.
4. **Given** an owner submits an archived or cross-tenant `branch_id`/`department_id`, or a `department_id` belonging to a different branch, **When** `POST /v1/department_provider_assignments` is called, **Then** it fails with `400 validation_error` without leaking cross-tenant existence.
5. **Given** an inactive provider or a cross-tenant/nonexistent `provider_id`, **When** `POST /v1/department_provider_assignments` is called, **Then** a nonexistent/cross-tenant provider returns `404 not_found` and an inactive provider returns `409 conflict`.
6. **Given** an owner updates an assignment with a missing or stale `If-Match` header, **When** `PATCH /v1/department_provider_assignments/{id}` is called, **Then** missing returns `428 precondition_required` and stale returns `412 precondition_failed`.
7. **Given** an existing department assignment, **When** the owner calls `DELETE /v1/department_provider_assignments/{id}`, **Then** the row is deleted (`204 No Content`) and an `assignment.changed` (`action: "unassigned"`) event and audit entry are recorded atomically.

---

### User Story 2 — Filter Providers and Assignments by Branch/Department with Fail-Closed ActorScope (Priority: P1)

Workspace operators and API clients filter `/v1/providers`, `/v1/provider_assignments`, and `/v1/department_provider_assignments` by `branch_id` and `department_id`, while branch- and department-scoped staff (`receptionist`, `provider`) only see providers and assignments within their authorized `ActorScope`.

**Why this priority**: Closes the multi-department privacy boundary before cross-workspace free/busy sharing (P13.02) and room/transfer/waitlist coordination (P13.03).

**Independent Test**: Assign Dr. Salma to `Cairo / Cardiology` and Dr. Omar to `Cairo / Pediatrics`. Scope Receptionist A to `Cairo / Cardiology`. Verify Receptionist A sees only Dr. Salma in `GET /v1/providers`, `GET /v1/department_provider_assignments`, and `GET /v1/provider_assignments`; receives `404 not_found` for `GET /v1/providers/{dr_omar}` and for `?department_id={pediatrics}`; and receives `404` on all reads if `Cardiology` is archived.

**Acceptance Scenarios**:

1. **Given** an owner or `catalog:read` Bearer credential, **When** querying `GET /v1/providers?branch_id=...&department_id=...`, **Then** only providers matching the requested branch/department (via `DepartmentProviderAssignment` or `ProviderAssignment.location`) are returned without duplicates and in O(1) SQL queries.
2. **Given** an owner or `catalog:read` Bearer credential, **When** querying `GET /v1/provider_assignments?branch_id=...&department_id=...`, **Then** only service-location assignments whose `location` matches the filter are returned.
3. **Given** a `receptionist` or `provider` scoped to `Branch 1 / Dept 1`, **When** they query `GET /v1/providers`, `GET /v1/providers/{id}`, `GET /v1/provider_assignments`, or `GET /v1/department_provider_assignments`, **Then** only records within `Branch 1 / Dept 1` are returned, and any out-of-scope resource ID or out-of-scope `branch_id`/`department_id` query filter returns uniform `404 not_found`.
4. **Given** a `receptionist` or `provider` attempting `POST`, `PATCH`, or `DELETE` on `/v1/department_provider_assignments`, **When** the request is processed, **Then** it fails with uniform `404 not_found` (owner-only write permission `WRITE_PROVIDERS`).
5. **Given** a solo workspace with zero branches and zero departments, **When** owners or unscoped staff query `/v1/providers` and `/v1/provider_assignments`, **Then** behavior is 100% backward compatible with zero regressions.

---

### User Story 3 — Dual-Channel External API, Concurrency & PII-Free Events/Audit (Priority: P1)

External integrations with `catalog:read` and `catalog:write` Bearer credentials manage department-provider assignments through the exact same application service, locks, idempotency, rate limits, audit logging, and webhook outbox as browser sessions, with safe concurrent primary-department switching on real PostgreSQL.

**Why this priority**: Modora requires API parity, transactional auditability, and deadlock-free concurrency.

**Independent Test**: On real PostgreSQL `TransactionTestCase`, race two concurrent `POST`/`PATCH` requests promoting different departments to `is_primary: true` for the same provider; verify zero deadlocks, zero integrity errors, and exactly one `is_primary=True` row at commit. Verify `assignment.changed` events and audit entries contain zero PII (`display_name`, email, phone, tokens).

**Acceptance Scenarios**:

1. **Given** a Bearer credential with `catalog:read` and `catalog:write`, **When** it creates, lists, updates, and deletes department-provider assignments, **Then** all operations succeed with `Cache-Control: no-store`, `ETag`, `Idempotent-Replayed`, and transactional `assignment.changed` outbox events + audit entries.
2. **Given** a Bearer credential missing `catalog:write` (e.g. only `catalog:read`), **When** it calls `POST`, `PATCH`, or `DELETE` on `/v1/department_provider_assignments`, **Then** it receives `403 permission_denied`.
3. **Given** two concurrent requests promoting two different departments of the same provider to `is_primary: true` on PostgreSQL, **When** executed simultaneously, **Then** deterministic row locking (`Workspace -> Membership -> Provider -> DepartmentProviderAssignment`) serializes both cleanly with zero deadlocks and exactly one primary department after completion.

---

### User Story 4 — Bilingual Arabic/English RTL/LTR Department-Provider Assignment UI (Priority: P2)

Workspace owners assign providers to active branches and departments, designate/switch primary departments, filter providers by branch/department, and remove department assignments in English (LTR) and Arabic (RTL) on desktop and mobile (320px) inside the existing `WorkspaceProviders` panel.

**Why this priority**: Gives organization owners a unified bilingual workflow alongside provider and service-location management without creating redundant navigation clutter.

**Independent Test**: Run Playwright E2E in English (LTR desktop) and Arabic (RTL 320px mobile + desktop): filter providers by branch/department, assign a provider to a department as primary, switch primary to a second department via `PATCH` (`If-Match`), remove an assignment via confirmation action, verify zero horizontal overflow at 320px RTL, and verify immediate concealment on `401`/`404` authority loss.

**Acceptance Scenarios**:

1. **Given** a workspace owner on the Providers panel in English or Arabic when active branches/departments exist, **When** they open the Department Assignments section, **Then** they can pick a provider, cascading active branch -> active department, optional "Primary department" toggle, submit, see localized badges (`Primary` / `أساسي`), promote another department to primary, or remove an assignment.
2. **Given** a workspace with zero branches/departments (solo workspace), **When** the owner views `WorkspaceProviders`, **Then** the Department Assignments section degrades gracefully with a concise empty-state notice and zero broken controls.
3. **Given** an Arabic RTL 320px mobile viewport, **When** viewing and interacting with provider department assignments, **Then** layout renders cleanly in RTL with zero horizontal overflow.

---

### Edge Cases

- **Passing `department_id` without `branch_id` on `GET /v1/providers`, `GET /v1/provider_assignments`, or `GET /v1/department_provider_assignments`**: Allowed! Filtering by `department_id` alone filters to that department (while still verifying `ActorScope`: if scoped staff passes a `department_id` outside their `ActorScope`, returns `404 not_found`).
- **Provider assigned to multiple departments in the same branch**: `GET /v1/providers?branch_id=<B>` MUST return that provider **once** (no duplicate rows in cursor pagination!).
- **Demoting the only primary department**: `PATCH /v1/department_provider_assignments/{id}` with `{"is_primary": false}` succeeds cleanly (a provider may have zero primary departments).
- **No-op `PATCH`**: `PATCH` with `{"is_primary": current_value}` and valid `If-Match` returns `200` with unchanged `version`/`ETag` and emits zero duplicate events/audit entries (matching `Provider` and `Branch` update semantics).
- **Cross-tenant IDs**: Any cross-tenant `provider_id`, `assignment_id` returns `404 not_found`; cross-tenant `branch_id`/`department_id` on `POST` returns `400 validation_error` without leaking existence (matching `Location` and `Membership` P6.02 semantics).

## Functional Requirements

- **FR-001 (Persistence & Constraints)**: Add `DepartmentProviderAssignment` model to `apps/catalog/models.py` (`id`, `workspace` FK `PROTECT`, `provider` FK `PROTECT`, `branch_id` `UUIDField`, `department_id` `UUIDField`, `is_primary` `BooleanField(default=False)`, `version` `PositiveIntegerField(default=1)`, `created_at`, `updated_at`) with `UniqueConstraint(workspace, provider, department_id)`, partial `UniqueConstraint(workspace, provider, condition=Q(is_primary=True))`, check constraints (`version >= 1`, `updated_at >= created_at`), and cursor/filter indexes. Generate migration `apps/catalog/migrations/0010_department_provider_assignment.py`.
- **FR-002 (Pure Domain Validation)**: Add pure Python validation functions in `apps/catalog/domain/providers.py` (`validate_department_assignment_create`, `validate_department_assignment_patch`) with zero Django/ORM imports.
- **FR-003 (Application Service & Lock Order)**: Implement `list_department_assignments`, `create_department_assignment`, `update_department_assignment`, and `delete_department_assignment` (session + Bearer credential parity) in `apps/catalog/application/providers.py` (or a dedicated `apps/catalog/application/department_assignments.py` imported by `bootstrap.py`). Acquire locks strictly in global order: `Workspace -> Membership -> Provider (select_for_update) -> DepartmentProviderAssignment (select_for_update)`. Validate `(branch_id, department_id)` via `apps/workspaces/application/permissions.py:validate_active_org_scope`.
- **FR-004 (Fail-Closed ActorScope on Providers & Assignments)**: Update `ProviderService.list_providers`, `read_provider`, and `list_assignments` to use `resolve_membership_scope(..., READ_PROVIDERS)` instead of `memberships_granting(...).exists()`. Add optional `branch_id` and `department_id` filters to `GET /v1/providers` and `GET /v1/provider_assignments`. Ensure zero duplicate providers in `GET /v1/providers` when a provider matches multiple assignments, and enforce O(1) SQL queries.
- **FR-005 (HTTP Endpoints, Session Transport & Staging Proxy)**: Expose `/v1/department_provider_assignments` (`GET`, `POST`) and `/v1/department_provider_assignments/{id}` (`PATCH`, `DELETE`) in `apps/catalog/api/`. Register paths in `apps/identity/api/session_transport.py` (`is_workspace_path`, `Vary`, CSRF/origin checks) and `deploy/staging/nginx.conf`.
- **FR-006 (Transactional Events & Audit)**: Add `"assignment.changed"` to `apps/integrations/domain/webhooks.py:ALLOWED_EVENT_TYPES`, `apps/workspaces/domain/audit.py`, `apps/workspaces/models.py`, `apps/workspaces/application/audit.py:record_org_assignment_audit`, and migration `apps/workspaces/migrations/0019_org_scheduling_audit.py`. Emit minimal PII-free `assignment.changed` events and audit entries atomically on create, primary update (only when changed), and delete.
- **FR-007 (OpenAPI 3.1.0 Contract)**: Publish `/v1/department_provider_assignments` and `/v1/department_provider_assignments/{id}` (plus `branch_id`/`department_id` query params on `/v1/providers` and `/v1/provider_assignments`) in `modora/api/openapi.py` and update `tests/test_openapi_contract.py` (`170` paths / `226` operations) and `tests/test_staging_contract.py`.
- **FR-008 (Bilingual UI & E2E)**: Extend `frontend/src/workspaces/catalogApi.ts`, `frontend/src/workspaces/WorkspaceProviders.tsx`, and `frontend/src/i18n/messages.ts` with department-provider assignment management and branch/department filtering; add Playwright E2E coverage in `frontend/tests/workspace-department-providers.spec.ts` (EN LTR desktop + AR RTL 320px/desktop).

## Key Entities

- **DepartmentProviderAssignment (`catalog.DepartmentProviderAssignment`)**: Links a `catalog.Provider` to an organizational `(branch_id, department_id)` inside the same workspace, with `is_primary` flag and optimistic-concurrency `version`.

## Success Criteria

- **SC-001**: Owners and `catalog:write` Bearer clients can create (idempotently), list (cursor-paginated + filtered), update (`If-Match` primary toggle with atomic demotion), and delete department-provider assignments with transactional PII-free `assignment.changed` events and audit records.
- **SC-002**: Branch- and department-scoped staff see ONLY providers and assignments inside their `ActorScope`; every out-of-scope target or filter returns uniform `404 not_found`; archived-department staff fail closed.
- **SC-003**: Concurrent primary-department promotions on real PostgreSQL `TransactionTestCase` serialize with zero deadlocks and preserve the DB invariant (at most 1 primary per provider).
- **SC-004**: `GET /v1/providers` and `GET /v1/department_provider_assignments` execute in O(1) bounded queries with zero N+1 and zero duplicate rows under multi-department assignments.
- **SC-005**: All quality gates pass: `makemigrations --check`, `ruff`, `gitleaks`, OpenAPI/staging contract tests, real PostgreSQL backend tests, and frontend format/lint/typecheck/build + Playwright E2E (EN LTR & AR RTL 320px).
