# Feature Specification: Register Bookable Resources (P7.01)

**Feature Branch**: `feat/exclusive-resources`  
**Milestone**: P7.01 — Exclusive resources  
**Created**: 2026-12-26  
**Status**: Ready for implementation  
**Dependencies**: P1.06–P1.08 (RBAC, Entitlements, Audit), P2.01–P2.06 (Credentials, OpenAPI, Rate Limits, Idempotency, Webhooks), P3.02 (Service Locations), P6.02 (Branch & Department Scoping)

## Overview

Service businesses and venues—such as sports clubs renting football pitches and padel courts, coworking spaces renting private meeting rooms, medical centers allocating examination rooms and shared equipment, car workshops scheduling service bays, and salons sharing chairs—must register their exclusive bookable assets before reservations can check and lock them against double-booking.

This feature introduces the workspace-owned **Bookable Resource** registry under the `resource_management` module entitlement. Owners register exclusive physical assets (rooms, courts, equipment, chairs, bays, tables, or other assets) attached to an active workspace service location, with optional branch/department scoping aligned to P6.02 `ActorScope`, explicit lifecycle transitions (`active`, `inactive`, `archived`), optimistic concurrency (`ETag`/`If-Match`), optional durable retry keys (`Idempotency-Key`), dual-channel Session and Developer API access, minimal PII-free transactional events and audit entries, and a bilingual Arabic/English RTL/LTR dashboard experience.

Actual reservation attachment, multi-asset conflict prevention, and the venue booking workflow build directly on this registry in **P7.02** (`specs/053-exclusive-resource-reservations/`).

## User Scenarios & Testing

### User Story 1 — Register and Maintain Bookable Resources (Priority: P1)

A workspace owner with the `resource_management` entitlement enabled registers exclusive bookable resources (for example, `Pitch 1` of type `court`, `Meeting Room A` of type `room`, or `Ultrasound Unit 1` of type `equipment`) at an active service location in their workspace, edits resource metadata safely with version preconditions, and browses filtered, paginated lists of resources.

**Why this priority**: The resource catalog is the foundational prerequisite for P7.02 exclusive resource reservations and venue workflows.

**Independent Test**: Enable `resource_management` for a workspace with two locations (`Cairo Venue`, `Giza Venue`), create `pitch-1` (`court`) and `room-a` (`room`) at `Cairo Venue` and `pitch-1` (`court`) at `Giza Venue`, attempt a duplicate `pitch-1` at `Cairo Venue` (rejected as `409 conflict`), update `room-a` with exact `If-Match` (and verify a stale `If-Match` returns `412 precondition_failed`), and paginate/filter by `location_id`, `resource_type`, and `status`.

**Acceptance Scenarios**:

1. **Given** an authenticated workspace owner whose workspace has `resource_management` enabled and an active location `L1`, **When** they create a resource with localized `name` (Arabic and/or English), unique location `code`, `resource_type` (`room`, `court`, `equipment`, `chair`, `bay`, `table`, or `other`), `location_id`, and optional localized `description`, **Then** the resource is created in `active` status with version `1`, returns `201` with an `ETag`, and records `resource.created` in both the transactional outbox and workspace audit history.
2. **Given** an existing resource with `code = "pitch-1"` at location `L1`, **When** an owner attempts to create another resource with `code = "PITCH-1"` (case-insensitive normalized) at `L1`, **Then** the request fails with `409 conflict` and leaves no duplicate record or event; creating `code = "pitch-1"` at a different active location `L2` in the same workspace succeeds.
3. **Given** an existing `active` or `inactive` resource, **When** an owner updates editable fields (`name`, `code`, `resource_type`, `description`, `location_id`, `branch_id`, `department_id`) with a matching `If-Match` ETag, **Then** the resource updates atomically, increments `version`, returns the new `ETag`, and records `resource.updated` in the outbox and audit log; a missing `If-Match` returns `428 precondition_required` and a stale `If-Match` returns `412 precondition_failed`.
4. **Given** an owner submits a `PATCH` containing `status` or targeting a nonexistent, inactive, or cross-workspace `location_id`, **When** the request is validated, **Then** it is rejected with `400 validation_error` without modifying state or leaking whether the foreign location exists.
5. **Given** a workspace where `resource_management` is disabled (or never granted), **When** an authorized owner, staff member, or scoped API credential accesses any resource endpoint, **Then** the backend returns `403 entitlement_required` with zero data exposure; unauthenticated callers still receive `401` and foreign-workspace callers still receive `404` before entitlement lookup.

---

### User Story 2 — Manage Resource Lifecycle Explicitly (Active / Inactive / Archived) (Priority: P1)

A workspace owner transitions a bookable resource through guarded, explicit lifecycle actions: temporarily deactivating an asset during maintenance or resurfacing (`active -> inactive`), reactivating it when ready (`inactive -> active`), or permanently retiring it (`active -> archived` or `inactive -> archived`) while preserving historical references for audit and future bookings.

**Why this priority**: Exclusive assets routinely go offline for maintenance or permanent retirement, and Modora contract conventions forbid writing `status` through `PATCH`.

**Independent Test**: Create an `active` court, deactivate it (`active -> inactive`), edit its description while `inactive`, reactivate it (`inactive -> active`), attempt an invalid transition (`activate` while `active` -> `409 invalid_state_transition`), archive it (`active -> archived`), and verify `PATCH`, `activate`, `deactivate`, and `archive` on the archived resource all fail with `409 invalid_state_transition`.

**Acceptance Scenarios**:

1. **Given** an `active` resource, **When** the owner invokes the deactivate action, **Then** the resource transitions to `inactive`, increments `version`, returns the updated resource with a new `ETag`, and atomically records `resource.deactivated` (with `previous_status: "active"`) in the outbox and audit log.
2. **Given** an `inactive` resource whose `location` is active and whose `(branch_id, department_id)` scope (if set) is active, **When** the owner invokes the activate action, **Then** the resource transitions to `active`, increments `version`, and atomically records `resource.activated` (with `previous_status: "inactive"`).
3. **Given** an `inactive` resource whose parent `location` is inactive or whose assigned branch/department has been archived, **When** the owner invokes the activate action, **Then** the request is rejected with `409 invalid_state_transition` so an active bookable asset never points to an inactive location or archived organizational scope.
4. **Given** an `active` or `inactive` resource, **When** the owner invokes the archive action, **Then** the resource transitions permanently to `archived`, increments `version`, and atomically records `resource.archived`; any subsequent `PATCH`, `activate`, `deactivate`, or `archive` on that resource fails with `409 invalid_state_transition` and records zero events.
5. **Given** two concurrent lifecycle requests race on the same resource on real PostgreSQL (for example, `deactivate` vs `archive` with distinct retry keys), **When** both execute simultaneously, **Then** deterministic locking serializes them cleanly with consistent version increments, no lost updates, and exact audit/event parity with committed state.

---

### User Story 3 — Location, Branch, and Department Scoping with Fail-Closed ActorScope (Priority: P1)

Bookable resources inherit their location's optional branch/department scope by default (or can be narrowed to an active department inside a branch-scoped location), and non-owner staff (`receptionist` and `provider`) can read only resources within their authorized P6.02 `ActorScope` while remaining strictly blocked from mutating resources.

**Why this priority**: Multi-branch clinics, salons, and venues must ensure receptionists and providers only see rooms/courts/equipment in their assigned branch or department, while solo workspaces continue operating with zero branches or departments.

**Independent Test**: Create Branch A (`Dept 1`, `Dept 2`) and Branch B, attach Location 1 to Branch A (no department), create Resource 1 narrowed to `(Branch A, Dept 1)`, Resource 2 narrowed to `(Branch A, Dept 2)`, and Resource 3 at Location 2 in Branch B. Verify a receptionist scoped to `(Branch A, Dept 1)` sees ONLY Resource 1 in list/detail reads, receives uniform `404 not_found` for Resources 2 and 3, receives `404` if their assigned department is archived, and receives `404` when attempting to create/edit/archive any resource.

**Acceptance Scenarios**:

1. **Given** a solo workspace with no branches or departments and an unscoped location `L1`, **When** the owner registers a resource at `L1` without specifying `branch_id` or `department_id`, **Then** the resource is stored with `branch_id = null` and `department_id = null` and works without requiring organizational setup.
2. **Given** a location `L1` scoped to `(branch_id = B1, department_id = null)`, **When** the owner creates a resource at `L1` omitting scope fields, **Then** the resource inherits `(B1, null)`; if the owner explicitly passes an active `department_id = D1` belonging to `B1` with `branch_id = B1`, the resource is scoped to `(B1, D1)`; passing a different `branch_id = B2` or clearing `branch_id` to `null` is rejected with `400 validation_error`.
3. **Given** a location `L2` scoped to `(branch_id = B1, department_id = D1)`, **When** the owner creates or updates a resource at `L2` with a conflicting `branch_id` or `department_id`, **Then** the request is rejected with `400 validation_error`.
4. **Given** a `receptionist` or `provider` scoped to Branch `B1` (or Branch `B1` / Department `D1`), **When** they list or inspect resources, **Then** only resources matching their `ActorScope` are returned, and any out-of-scope resource ID returns uniform `404 not_found`; if their assigned branch or department is archived, access fails closed with `404 not_found`.
5. **Given** a `receptionist` or `provider` attempts to create, update, activate, deactivate, or archive a resource, **When** they send the write request, **Then** it fails uniformly (owners only hold `resources:write`) with zero state changes and zero events.

---

### User Story 4 — Dual-Channel External Developer API, Durable Retries & Signed Webhooks (Priority: P2)

External integrations authenticating with Bearer API credentials scoped with `catalog:read` and `catalog:write` can list, read, register, update, and transition bookable resources through the exact same application services, entitlement checks, rate limits, optional `Idempotency-Key` replay semantics, and minimal PII-free signed webhook events as the dashboard.

**Why this priority**: Modora's platform delivery rule requires every domain capability to work end-to-end through both the dashboard and the documented `/v1` Developer API with signed outbound webhooks.

**Independent Test**: Issue a workspace credential with `catalog:read` and `catalog:write` and register a webhook subscribed to `resource.created`, `resource.updated`, `resource.deactivated`, `resource.activated`, and `resource.archived`. Register a court with `Idempotency-Key`, replay the same key and verify identical `201` + `Idempotent-Replayed: true` without creating a second row, reuse the key with a different payload (`409 idempotency_key_reused`), transition the court through `deactivate -> activate -> archive`, verify all minimal webhook events carry zero free-text PII, verify missing scope returns `403 permission_denied`, and verify cross-tenant IDs return `404 not_found`.

**Acceptance Scenarios**:

1. **Given** a Bearer credential with `catalog:read` and `catalog:write` in an entitled workspace, **When** it calls `GET/POST /v1/resources`, `GET/PATCH /v1/resources/{id}`, and `POST /v1/resources/{id}/{activate,deactivate,archive}`, **Then** every operation succeeds with identical validation, `ETag`/`If-Match`, optional `Idempotency-Key`, audit capture (`actor_type = "api_credential"`), and outbox events as session calls.
2. **Given** a Bearer credential holding only `catalog:read`, **When** it calls any write or lifecycle endpoint on `/v1/resources`, **Then** it is rejected with `403 permission_denied`.
3. **Given** a Bearer credential from Workspace B requests a resource ID belonging to Workspace A (or passes a `location_id` belonging to Workspace A on create), **When** the request is processed, **Then** detail/action endpoints return `404 not_found` and create/patch returns `400 validation_error` without confirming existence in Workspace A.
4. **Given** a write fails due to validation, stale `If-Match`, duplicate code, invalid state transition, or revoked credential, **When** the transaction rolls back, **Then** zero `Event` rows and zero `WorkspaceAuditEntry` rows are committed.

---

### User Story 5 — Bilingual Arabic/English RTL/LTR Bookable Resources UI (Priority: P2)

Workspace owners manage bookable resources (create, edit, filter, paginate, deactivate, reactivate, and archive via accessible confirmation dialog) in Arabic (RTL) or English (LTR) on desktop and mobile (320px), and staff members view their authorized resources in read-only mode with clear entitlement and authority-loss handling.

**Why this priority**: Venue, clinic, salon, and workshop owners need a clear bilingual interface to register and maintain their bookable assets alongside locations, services, and providers.

**Independent Test**: Run Playwright E2E in English (LTR desktop) and Arabic (RTL 320px mobile + desktop): verify disabled entitlement banner (`403 entitlement_required` without authority loss), register a court, room, and equipment at a location, edit with `If-Match` and recover from `412`, filter by type/status, deactivate -> reactivate -> archive via `<dialog>` confirmation, and verify scoped staff read-only list and immediate concealment on `404` authority loss.

**Acceptance Scenarios**:

1. **Given** an owner whose workspace does not yet have `resource_management` enabled, **When** they open the workspace dashboard, **Then** the Bookable Resources section renders a clear localized entitlement-unavailable notice without hiding the rest of the workspace or triggering session/authority loss.
2. **Given** an owner whose workspace has `resource_management` enabled, **When** they register a resource in English or Arabic, **Then** they select an active location, enter localized name(s), code, resource type, optional description, and optional branch/department scope (defaulting to the selected location's scope), and see the created resource immediately in the list.
3. **Given** an owner edits or transitions a resource, **When** they click Deactivate, Activate, or Archive (with a native `<dialog>` confirmation for irreversible archive), **Then** the UI sends `If-Match` and a retry-safe `Idempotency-Key`, updates the list on success, and displays localized recovery guidance on `412` stale conflict or `409` duplicate code / invalid transition.
4. **Given** a scoped staff member (`receptionist` or `provider`) views the workspace dashboard, **When** the Bookable Resources panel loads, **Then** they see only their authorized read-only resource list (no create/edit/lifecycle buttons), and if authority is lost (`401`/`404`), workspace content conceals immediately.

---

### Edge Cases

- **Case-insensitive code normalization**: Codes are trimmed and lowercased (`^[a-z0-9][a-z0-9_-]{0,31}$`). `"Court-1"` and `"court-1"` normalize to `"court-1"` and conflict (`409 conflict`) at the same location, while `"court-1"` at two different locations in the same workspace is allowed.
- **Moving a resource to another location via `PATCH`**: Allowed while `active` or `inactive` if the target `location_id` belongs to the workspace and is `is_active=True`, the resulting `(branch_id, department_id)` is coherent with the target location's scope (when `branch_id` and `department_id` are omitted in the same patch that changes `location_id`, the resource inherits the new location's `(branch_id, department_id)` unless explicitly specified!), and `(workspace, target_location, code)` does not collide (`409 conflict`).
- **Inactive location at create/update/activate time**: Creating a resource at an inactive location (`is_active=False`) or moving a resource to an inactive location fails with `400 validation_error` (`location_id`). Activating an `inactive` resource whose current location was subsequently deactivated fails with `409 invalid_state_transition`.
- **Archived branch or department**: Creating/updating a resource with an archived branch/department fails with `400 validation_error`. Activating an `inactive` resource whose assigned branch/department was archived fails with `409 invalid_state_transition`. A staff member scoped to an archived branch/department fails closed (`404 not_found`).
- **No-op `PATCH`**: Submitting a `PATCH` where every supplied field equals its current persisted value returns `200` with the unchanged `version` and `ETag`, emitting zero events and zero audit entries.
- **Concurrent credential revocation**: Bearer write transactions lock `Workspace` and re-verify `ApiCredential` active status under lock (`require_active_credential(..., lock=True)`), preventing a credential revoked concurrently from committing a resource mutation.
- **No clinical or sensitive fields (Invariant I12)**: `BookableResource` stores only administrative asset metadata (`name`, `code`, `resource_type`, `description`, `location_id`, `branch_id`, `department_id`, `status`). Neither webhook payloads nor audit entries include `name` or `description`.

## Functional Requirements

- **FR-001 (`resource_management` Entitlement Module)**: Register `RESOURCE_MANAGEMENT = "resource_management"` as a boolean (unlimited, `unit_limit = None`) entitlement in `apps/workspaces/domain/entitlements.py`, `apps/workspaces/domain/plan_access.py` (`KNOWN_MODULES` & bilingual `MODULE_LABELS`), `WorkspaceEntitlement` DB constraint (`apps/workspaces/migrations/0009_resource_management_entitlement_and_audit.py`), `apps/workspaces/application/entitlements.py` (`grant_resource_management`), and operator management command `grant_resource_management`. Enforce `require_module_access(workspace_id, RESOURCE_MANAGEMENT)` on every resource endpoint AFTER actor authentication and workspace/RBAC checks.
- **FR-002 (`BookableResource` Entity & Integrity)**: Add `BookableResource` to `apps/catalog/models.py` (`apps/catalog/migrations/0009_bookable_resource.py`) with `id`, `workspace` (FK `PROTECT`), `location` (FK `PROTECT`), bilingual `name`, `code`, `resource_type` (`room`, `court`, `equipment`, `chair`, `bay`, `table`, `other`), optional bilingual `description`, `status` (`active`, `inactive`, `archived`), nullable `branch_id` and `department_id` UUIDs (strict DDD, no cross-app FK), `version`, `created_at`, and `updated_at`. Enforce PostgreSQL constraints for `(workspace, location, code)` uniqueness, valid `resource_type`, valid `status`, `version >= 1`, `updated_at >= created_at`, and scope hierarchy (`department_id` requires `branch_id`), plus cursor, location/status, scope, and type/status indexes.
- **FR-003 (RBAC Permissions & Dual-Channel Auth)**: Add `READ_RESOURCES = "resources:read"` (`owner`, `receptionist`, `provider`) and `WRITE_RESOURCES = "resources:write"` (`owner` only) to `apps/workspaces/domain/permissions.py`. Support dual-channel authentication on all resource endpoints: Session + `Modora-Workspace` (+ CSRF + `Origin` on writes) OR Bearer API credential (`catalog:read` on reads, `catalog:write` on writes with lock-time revocation recheck).
- **FR-004 (Resource CRUD & Explicit Lifecycle APIs)**: Expose 5 paths / 7 operations under `/v1/resources`:
  - `GET /v1/resources`: cursor-paginated (`limit` 1–100 default 25, `(created_at, id)` order), allow-listed indexed filters (`location_id`, `resource_type`, `status`, `branch_id`, `department_id`), filtered by `ActorScope`.
  - `POST /v1/resources`: create in `active` status, optional `Idempotency-Key`, returns `201` + `ETag`.
  - `GET /v1/resources/{id}`: scoped single read returning `200` + `ETag` (uniform `404` if out of scope or cross-tenant).
  - `PATCH /v1/resources/{id}`: requires `If-Match` (`428`/`412`), optional `Idempotency-Key`, rejects `status` in body (`400`), rejects `archived` records (`409 invalid_state_transition`), updates metadata and increments `version` on real change.
  - `POST /v1/resources/{id}/deactivate`: `active -> inactive` (optional `If-Match`, optional `Idempotency-Key`, body `{}`).
  - `POST /v1/resources/{id}/activate`: `inactive -> active` (requires active `location` and active org scope; optional `If-Match`, optional `Idempotency-Key`, body `{}`).
  - `POST /v1/resources/{id}/archive`: `active|inactive -> archived` terminal retirement (optional `If-Match`, optional `Idempotency-Key`, body `{}`).
- **FR-005 (Location & Organizational Scope Coherence)**: Validate on create and update that `location_id` belongs to the workspace and is `is_active=True`, that `(branch_id, department_id)` is active in the workspace via `apps/workspaces/application/permissions.py` (`validate_active_org_scope`), and that resource scope never contradicts its location's `(branch_id, department_id)`. Default omitted scope fields to the target location's `(branch_id, department_id)`. Enforce `resolve_membership_scope` + `scope_location_filter` / `scope_allows_target` on all staff reads with fail-closed `404`.
- **FR-006 (Transactional Events & Audit Capture)**: Register `resource.created`, `resource.updated`, `resource.activated`, `resource.deactivated`, and `resource.archived` in `apps/integrations/domain/webhooks.py` (`ALLOWED_EVENT_TYPES`), `apps/integrations/application/events.py` (`record_resource_event`), `apps/workspaces/domain/audit.py`, `apps/workspaces/domain/support_access.py`, `apps/workspaces/models.py`, and `apps/workspaces/application/audit.py` (`record_resource_audit`). Record minimal PII-free event and audit records inside the same database transaction as every committed mutation; rollbacks record zero events and zero audit entries.
- **FR-007 (Rate Limiting, Transport, OpenAPI 3.1.0 & Staging Proxy)**: Add `ResourceAdmission` (`CATALOG_RESOURCE_RATE_NAMESPACE`, `CATALOG_RESOURCE_LIMITS`, failing closed with `429`/`503`), add `/v1/resources` to `is_catalog_path` in `apps/identity/api/session_transport.py`, register all 5 paths / 7 operations in `modora/api/openapi.py` (`90 -> 95` paths, `119 -> 126` operations), and add `resources` to `deploy/staging/nginx.conf`.
- **FR-008 (Application Read Interface for P7.02)**: Expose a clean application-level read selector in `apps/catalog/application/resources.py` (`get_active_resources_for_booking`) returning immutable DTOs so P7.02 (`apps/booking`) can validate and lock active resources for a workspace/location without importing `apps/catalog/models.py`.
- **FR-009 (Bilingual AR/EN RTL/LTR Dashboard UI)**: Build `frontend/src/workspaces/resourceApi.ts` and `frontend/src/workspaces/WorkspaceResources.tsx`, extend `planAccessApi.ts`, `WorkspacePage.tsx`, and `frontend/src/i18n/messages.ts`, update `frontend/tests/workspace-schedule.spec.ts` route mocks, and add Playwright E2E coverage in `frontend/tests/workspace-resources.spec.ts` for EN (LTR) and AR (RTL, 320px + desktop).

## Key Entities

- **BookableResource (`catalog.BookableResource`)**: Workspace-owned exclusive asset situated at a `catalog.Location` (`id`, `workspace`, `location`, bilingual `name`, location-unique `code`, `resource_type`, bilingual `description`, `status` in `active`/`inactive`/`archived`, optional `branch_id`/`department_id`, `version`, `created_at`, `updated_at`).
- **WorkspaceEntitlement (`workspaces.WorkspaceEntitlement`)**: Extended to recognize `resource_management` (`unit_limit = None`) alongside `professional_profile`, `service_catalog`, and `appointment_booking`.
- **WorkspaceAuditEntry (`workspaces.WorkspaceAuditEntry`)**: Extended with `resource.created`, `resource.updated`, `resource.activated`, `resource.deactivated`, `resource.archived`.

## Success Criteria

- **SC-001 (Full Resource Lifecycle & Integrity)**: Authorized owners and Bearer credentials (`catalog:read`/`catalog:write`) can create, list, filter, paginate, update (with `ETag`/`If-Match`), deactivate, reactivate, and archive bookable resources across all 7 types (`room`, `court`, `equipment`, `chair`, `bay`, `table`, `other`), enforcing location-scoped code uniqueness, scope coherence, explicit state transitions, durable optional `Idempotency-Key` replays, and atomic PII-free events + audit entries.
- **SC-002 (Entitlement, RBAC & Fail-Closed Scope Isolation)**: Workspaces without `resource_management` receive `403 entitlement_required` after actor/workspace authorization; branch- and department-scoped staff see only in-scope resources in read-only mode, receive uniform `404 not_found` for out-of-scope or cross-tenant IDs, fail closed when their assigned branch/department is archived, and cannot perform write operations.
- **SC-003 (Real PostgreSQL Concurrency Safety)**: Under concurrent PostgreSQL `TransactionTestCase` execution, racing duplicate `(location, code)` creation with distinct keys produces exactly one `201` and one `409 conflict`; racing lifecycle transitions (`deactivate` vs `archive` or `PATCH` with same `If-Match`) serializes deterministically with zero lost updates or mismatched audit/event counts; racing credential revocation against a Bearer write denies the write cleanly when revocation wins.
- **SC-004 (Contract, Security & Regression Gates)**: OpenAPI (`95` paths / `126` operations), staging Nginx contract, migration checks, full backend PostgreSQL suite (`bash scripts/verify-backend.sh`), Ruff, Gitleaks, frontend format/lint/typecheck/build, and full Playwright E2E suite (including new AR/EN RTL/LTR resource tests at 320px and desktop) all pass with zero failures.

## Assumptions & Scope Boundaries

- **Included in P7.01**: `resource_management` entitlement module & operator grant command, `BookableResource` domain/model/API/events/audit/rate-limits/OpenAPI/staging proxy, location + `ActorScope` enforcement, P7.02 read selector DTOs, and bilingual AR/EN RTL/LTR dashboard UI.
- **Deferred to P7.02 (`specs/053-exclusive-resource-reservations/`)**: Binding resources to services or appointments, exclusive `[start, end)` resource conflict detection and PostgreSQL locking alongside required providers, resource-aware availability queries, and the end-to-end Venue workflow P7 Exit Check.
- **Out of Scope**: Finite-capacity/quantity pool inventory (that is P8 Capacity Reservations), per-resource independent business hours separate from location/provider schedules, public unauthenticated resource listing (public visitors see derived availability via public booking in P7.02, never private internal resource inventory), and hard deletion of resources (use `archive`).
