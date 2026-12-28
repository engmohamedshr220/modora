# Feature Specification: Authorize Cross-Workspace Free/Busy Sharing (P13.02)

**Feature Branch**: `057-lead-capture` (shared working tree; do not switch branches)  
**Milestone**: P13.02 — Organization scheduling  
**Created**: 2026-12-27  
**Status**: Ready for implementation  
**Dependencies**: P6.02 (`050-branch-department-scoping`), P6.03 (`051-multi-location-schedule-coordination`), P7.01–P7.02 (`052`/`053`), P13.01 (`070-department-provider-assignments`)

## Overview

Partner organizations (such as a hospital network collaborating with an outpatient clinic, or two co-located medical centers sharing specialist doctors or diagnostic rooms) need to check whether a shared provider or bookable room/equipment is free or busy in a partner workspace **before** coordinating appointments, transfers, or referrals—without ever exposing private booking details, customer identities, service names, locations, branches, departments, or workspace names across tenant boundaries.

### What P13.02 Adds Beyond P6.03 (`051-multi-location-schedule-coordination`)

- **Already delivered in P6.03 (reused, not duplicated)**:
  - Automatic double-booking prevention for a single person whose own verified platform account is linked to `Provider` rows in two workspaces (`Provider.linked_account_id`).
  - Intra-workspace multi-location schedule coordination (`GET /v1/schedule_coordination`) with pure-Python `merge_half_open_intervals` and `validate_coordination_range`.
- **Added by P13.02**:
  1. **Explicit Bilateral `FreeBusyGrant` (`apps/booking`)**: A grantor workspace (`source_workspace`) explicitly offers a free/busy sharing grant for one of its own active `provider_id` OR `resource_id` (`provider_id` XOR `resource_id`) to a specific partner `target_workspace` (`pending` status, optional `expires_at` up to 365 days). The partner `target_workspace` must explicitly **accept** (`pending -> active`) before any free/busy read is permitted, and **either** workspace can **revoke** (`pending|active -> revoked`) with immediate effect.
  2. **Dedicated Privacy-Hardened Read Endpoint (`GET /v1/cross_workspace_free_busy`)**: Authorized operators in `target_workspace` query an `active`, unexpired grant for a bounded 1–7 day window and receive **ONLY** merged UTC opaque busy intervals (`{occupied_start, occupied_end, reason: "unavailable"}`). Zero appointment IDs, customer data, service details, locations, branches, departments, booking statuses, or grantor workspace/provider/resource names are ever disclosed.
  3. **Privacy & Security Audit Trail**: Every grant lifecycle transition (`free_busy_grant.created`, `free_busy_grant.accepted`, `free_busy_grant.revoked`) records a PII-free `WorkspaceAuditEntry` and webhook outbox event strictly inside the acting workspace's transaction.
  4. **Bilingual AR/EN RTL/LTR Cross-Workspace Free/Busy UI**: New `WorkspaceFreeBusySharing.tsx` panel mounted in `WorkspacePage.tsx` (owner manages outgoing/incoming grants with accept/revoke dialogs; authorized operators query opaque partner busy intervals for active incoming grants).

## Privacy Review & Mandatory Privacy Invariants

1. **Zero Private Booking Disclosure**: `GET /v1/cross_workspace_free_busy` MUST return strictly `{grant_id, subject_type, subject_id, start_date, end_date, opaque_busy_intervals: [{occupied_start, occupied_end, reason: "unavailable"}]}`. Adjacent or overlapping bookings (confirmed, checked-in, or unexpired requested) are coalesced into indistinguishable half-open UTC intervals via `merge_half_open_intervals`.
2. **Zero Grantor Metadata Leakage**: Grant list/detail responses NEVER include grantor or grantee workspace names/slugs, provider `display_name`, resource `name`/`code`, location/branch/department names, or booking counts. Only UUIDs, `subject_type`, `status`, `expires_at`, `version`, and timestamps are returned.
3. **Bilateral Consent & Instant Revocation**: A `pending` grant CANNOT be queried (`404 not_found`). Revoking an `active` grant immediately denies subsequent free/busy queries (`404 not_found`). Expired grants (`expires_at <= now`) immediately fail closed (`404 not_found`) with no cron delay required.
4. **No Cross-Workspace Write Side Effects**: Creating, accepting, or revoking a grant emits outbox events and `WorkspaceAuditEntry` rows ONLY in the acting workspace (strict single-tenant transactional boundary).
5. **No Cross-Tenant Enumeration**: Attempting to read, accept, revoke, or query a grant belonging to unrelated workspaces returns uniform `404 not_found`.

## Clarifications (Resolved Autonomously)

1. **Bilateral handshake vs unilateral grant**: *Decision*: Bilateral (`pending -> active` via target workspace `accept`; either party can `revoke`). Prevents unsolicited cross-tenant data coupling and satisfies the roadmap's explicit privacy review mandate.
2. **Subject types supported**: *Decision*: Either `provider` (`provider_id`) OR `resource` (`resource_id`) — strictly XOR, validated via `apps/catalog/application/` selectors (`active_provider_exists` / `active_resource_exists`) with zero cross-app ORM joins. Resource grants require `resource_management` entitlement in the grantor workspace on creation; all grants require `appointment_booking` entitlement.
3. **RBAC & API Credential Scopes**: *Decision*:
   - Session RBAC: `READ_FREE_BUSY_GRANTS = "free_busy_grants:read"` (`owner`, `receptionist`, `provider`), `MANAGE_FREE_BUSY_GRANTS = "free_busy_grants:manage"` (`owner` only). Querying `GET /v1/cross_workspace_free_busy` uses `READ_APPOINTMENTS` (`owner`, `receptionist`, `provider`) + `appointment_booking` entitlement.
   - Bearer API credentials: reuse `appointments:read` for reads (`GET /v1/free_busy_grants`, `GET /v1/free_busy_grants/{id}`, `GET /v1/cross_workspace_free_busy`) and `appointments:write` for mutations (`POST /v1/free_busy_grants`, `POST /v1/free_busy_grants/{id}/accept`, `POST /v1/free_busy_grants/{id}/revoke`).
4. **Provider busy intervals across grantor's shared accounts**: *Decision*: For a `provider` grant, query occupied intervals for `shared_provider_context(source_workspace_id, grant.provider_id)` so the partner sees accurate unavailability if the provider is busy at any location/linked account, still strictly coalesced into opaque `{occupied_start, occupied_end, reason: "unavailable"}`.
5. **Duplicate active/pending grant for same `(source, target, subject)`**: *Decision*: Enforce partial unique constraints preventing more than one non-revoked (`pending` or `active`) grant for the same `(source_workspace, target_workspace, provider_id)` or `(source_workspace, target_workspace, resource_id)` — duplicate creation returns `409 conflict`. Re-granting after revocation is allowed.

## User Scenarios & Testing

### User Story 1 — Offer, Accept, and Revoke Cross-Workspace Free/Busy Grants (Priority: P1)

A grantor workspace owner creates a `pending` free/busy grant for one of their active providers or bookable resources targeting a partner workspace. The partner workspace owner lists incoming grants and explicitly accepts the grant (`pending -> active`). Either workspace owner can revoke the grant (`pending|active -> revoked`) at any time with `If-Match` concurrency protection.

**Why this priority**: Bilateral authorization and instant revocation are the foundation of privacy-safe cross-organization scheduling.

**Independent Test**: Workspace A creates a grant for Provider P1 -> Workspace B (`201`, `status: "pending"`). Verify Workspace B cannot yet query free/busy (`404`). Workspace B lists incoming grants, accepts with `If-Match` (`200`, `status: "active"`). Workspace A revokes with `If-Match` (`200`, `status: "revoked"`). Verify Workspace B immediately receives `404` on free/busy query.

**Acceptance Scenarios**:

1. **Given** an owner of Workspace A with `appointment_booking` enabled and an active provider `P1`, **When** they submit `POST /v1/free_busy_grants` with `{target_workspace_id: B, subject_type: "provider", subject_id: P1}` and `Idempotency-Key`, **Then** a `pending` grant is created (`201`, `ETag`), and `free_busy_grant.created` outbox event + audit entry are recorded in Workspace A.
2. **Given** a `pending` grant targeting Workspace B, **When** Workspace A (the grantor) tries to call `/accept`, **Then** it is rejected with `404 not_found` (only `target_workspace` may accept).
3. **Given** a `pending` grant targeting Workspace B, **When** Workspace B's owner calls `POST /v1/free_busy_grants/{id}/accept` with matching `If-Match`, **Then** status transitions to `active`, `version` increments, and `free_busy_grant.accepted` event + audit entry are recorded in Workspace B.
4. **Given** an `active` or `pending` grant, **When** either Workspace A's owner or Workspace B's owner calls `POST /v1/free_busy_grants/{id}/revoke` with matching `If-Match`, **Then** status transitions to `revoked` and `free_busy_grant.revoked` event + audit entry are recorded in the acting workspace.
5. **Given** Workspace A tries to create a grant with `target_workspace_id == A` (self-grant), invalid `expires_at` (in the past or `> 365` days), nonexistent `target_workspace_id`, or unknown/inactive `provider_id`/`resource_id`, **Then** self-grant/invalid `expires_at`/nonexistent target returns `400 validation_error`, and missing/inactive subject returns `404 not_found` or `409 conflict`.
6. **Given** a third unrelated Workspace C, **When** it calls `GET`, `/accept`, `/revoke`, or `/v1/cross_workspace_free_busy` with the grant ID, **Then** every call returns uniform `404 not_found`.

---

### User Story 2 — Query Strictly Opaque Cross-Workspace Free/Busy Intervals (Priority: P1)

Once a grant is `active` and unexpired, authorized operators (`owner`, `receptionist`, `provider`, or `appointments:read` Bearer client) in `target_workspace` query `GET /v1/cross_workspace_free_busy` for a 1–7 day date range and receive only coalesced opaque busy UTC intervals.

**Why this priority**: Enables cross-organization scheduling while mathematically guaranteeing zero disclosure of private booking details.

**Independent Test**: Workspace A has confirmed, checked-in, unexpired requested, cancelled, and completed appointments for Provider P1 (and for Resource R1). Workspace B queries `GET /v1/cross_workspace_free_busy` under an active grant and verifies ONLY confirmed/checked-in/unexpired-requested intervals appear, coalesced into 3-key `{occupied_start, occupied_end, reason: "unavailable"}` objects with zero customer/service/location/appointment metadata, in O(1) SQL queries.

**Acceptance Scenarios**:

1. **Given** an `active`, unexpired provider grant from Workspace A to Workspace B, **When** Workspace B queries `GET /v1/cross_workspace_free_busy?grant_id=<id>&start_date=2026-12-28&end_date=2026-12-30`, **Then** the response returns `200 OK` with `opaque_busy_intervals` containing merged UTC intervals of active commitments (excluding `cancelled`, `declined`, `expired`, `no_show`, `completed`), with strictly 3 keys per interval (`occupied_start`, `occupied_end`, `reason`).
2. **Given** an `active`, unexpired resource grant from Workspace A to Workspace B, **When** Workspace B queries `GET /v1/cross_workspace_free_busy`, **Then** it returns merged UTC intervals of active `AppointmentResource` commitments for that resource with zero booking metadata.
3. **Given** a grant that is `pending`, `revoked`, or past `expires_at`, **When** Workspace B queries `GET /v1/cross_workspace_free_busy`, **Then** it returns `404 not_found` with zero intervals.
4. **Given** a date range `> 7` days or `end_date < start_date`, **When** queried, **Then** it returns `400 validation_error`.

---

### User Story 3 — Concurrent Revocation, Accept-vs-Revoke Race & Dual-Channel Parity (Priority: P1)

On real PostgreSQL `TransactionTestCase`, racing `POST /v1/free_busy_grants/{id}/revoke` (from Workspace A) against `POST /v1/free_busy_grants/{id}/accept` (from Workspace B) or against `GET /v1/cross_workspace_free_busy` serializes cleanly with zero deadlocks, zero split-brain states, and immediate post-revocation denial.

**Why this priority**: Proves cross-organization authorization cannot leak intervals or deadlock under concurrent operations.

**Independent Test**: Run PostgreSQL `TransactionTestCase` racing Grantor revoke vs Grantee accept (asserting zero deadlocks and deterministic final state) and Grantor revoke vs Grantee free/busy query (asserting immediate `404` on any read after revocation commits).

---

### User Story 4 — Bilingual Arabic/English RTL/LTR Free/Busy Sharing UI (Priority: P2)

Workspace owners and operators manage cross-workspace free/busy grants and inspect opaque partner busy blocks in English (LTR) and Arabic (RTL) on desktop and mobile (320px) via a dedicated `WorkspaceFreeBusySharing` panel in `WorkspacePage`.

**Why this priority**: Provides operators with a clear, privacy-safe interface to authorize/revoke partner sharing and check partner free/busy blocks.

**Independent Test**: Run Playwright E2E in EN (LTR desktop) and AR (RTL 320px mobile + desktop): create outgoing grant, view incoming grant and accept with `If-Match`, query opaque free/busy blocks (verifying only time ranges and "Unavailable" / "غير متاح" labels appear), revoke via `<dialog>`, and verify zero horizontal overflow at 320px RTL.

## Functional Requirements

- **FR-001 (Persistence & DB Invariants)**: Add `FreeBusyGrant` model in `apps/booking/models.py` (`id`, `source_workspace` FK, `target_workspace` FK, `provider_id` nullable UUID, `resource_id` nullable UUID, `status` in `pending`/`active`/`revoked`, `expires_at` nullable DateTime, `version` PositiveInteger, `accepted_at` nullable DateTime, `revoked_at` nullable DateTime, `revoked_by_workspace_id` nullable UUID, `created_at`, `updated_at`) with DB constraints: `source_workspace != target_workspace`, XOR `provider_id` vs `resource_id`, valid status, positive version, partial unique constraints for active/pending `(source, target, provider_id)` and `(source, target, resource_id)`, and cursor indexes. Migration: `apps/booking/migrations/0013_free_busy_grant.py`.
- **FR-002 (Pure Domain Validation)**: Add `apps/booking/domain/free_busy.py` (stdlib-only) with `validate_grant_create`, `can_accept_grant`, `can_revoke_grant`, `is_grant_effective(status, expires_at, now)`, `MAX_GRANT_LIFETIME_DAYS = 365`.
- **FR-003 (Catalog Active-Subject Selectors)**: Add lightweight read-only selectors `active_provider_exists(workspace_id, provider_id) -> bool` in `apps/catalog/application/providers.py` and `active_resource_exists(workspace_id, resource_id) -> bool` in `apps/catalog/application/resources.py` so `apps/booking` never imports `apps.catalog.models`.
- **FR-004 (Permissions, Audit & Webhooks)**:
  - Add `READ_FREE_BUSY_GRANTS` (`_STAFF_OPERATIONAL`) and `MANAGE_FREE_BUSY_GRANTS` (`_OWNER_ONLY`) in `apps/workspaces/domain/permissions.py`.
  - Add `FREE_BUSY_GRANT_CREATED`, `FREE_BUSY_GRANT_ACCEPTED`, `FREE_BUSY_GRANT_REVOKED` in `apps/workspaces/domain/audit.py`, `apps/workspaces/models.py`, `apps/workspaces/migrations/0020_free_busy_grant_audit.py`, `apps/workspaces/application/audit.py:record_free_busy_audit`, and `apps/integrations/domain/webhooks.py:ALLOWED_EVENT_TYPES`.
- **FR-005 (Application Service & Lock Order)**: Implement `FreeBusyService` in `apps/booking/application/free_busy.py` wired in `apps/booking/bootstrap.py`:
  - `list_grants`, `get_grant`, `create_grant`, `accept_grant`, `revoke_grant`, `query_free_busy` (all dual-channel session + Bearer).
  - Lock order: acting `Workspace` (+ `Membership` for session) -> `IdempotencyRecord` -> `FreeBusyGrant.objects.select_for_update()`. NEVER lock the other workspace's `Workspace` row!
  - O(1) SQL queries on `query_free_busy` (strictly `<= 4` queries) returning ONLY `{grant_id, subject_type, subject_id, start_date, end_date, opaque_busy_intervals}` with 3-key opaque items.
- **FR-006 (HTTP Views, URLs, Transport, Staging Proxy & OpenAPI)**:
  - Endpoints in `apps/booking/api/free_busy_views.py` + `apps/booking/api/urls.py`:
    - `GET/POST /v1/free_busy_grants`
    - `GET /v1/free_busy_grants/{id}`
    - `POST /v1/free_busy_grants/{id}/accept`
    - `POST /v1/free_busy_grants/{id}/revoke`
    - `GET /v1/cross_workspace_free_busy`
  - Register in `apps/identity/api/session_transport.py`, `deploy/staging/nginx.conf`, `modora/api/openapi.py` (`+5` paths -> `175` total paths, `+6` ops -> `232` total operations), `tests/test_openapi_contract.py`, `tests/test_staging_contract.py`.
- **FR-007 (Bilingual UI & Playwright E2E)**: Build `frontend/src/workspaces/freeBusyApi.ts` and `frontend/src/workspaces/WorkspaceFreeBusySharing.tsx`, mount in `frontend/src/workspaces/WorkspacePage.tsx`, add EN/AR messages in `frontend/src/i18n/messages.ts`, and add `frontend/tests/workspace-free-busy.spec.ts`.

## Success Criteria

- **SC-001**: Bilateral grant lifecycle (`create -> accept -> revoke` + expiry) works via both Session and Bearer API with `If-Match`, `Idempotency-Key`, PII-free audit/events, and zero cross-tenant metadata leakage.
- **SC-002**: `GET /v1/cross_workspace_free_busy` returns ONLY merged 3-key opaque busy intervals for active unexpired grants in O(1) SQL queries; pending/revoked/expired/unrelated grants return `404 not_found`.
- **SC-003**: Real PostgreSQL `TransactionTestCase` concurrency tests prove zero deadlocks on Grantor-revoke vs Grantee-accept and immediate post-revocation denial.
- **SC-004**: All quality gates pass (`makemigrations --check`, `ruff`, `gitleaks`, OpenAPI 175 paths / 232 ops, staging contract, PostgreSQL+Redis tests, frontend format/lint/typecheck/build + Playwright E2E in EN LTR & AR RTL 320px).
