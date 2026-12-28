# Feature Specification: Cases and Parties (P12.01)

**Feature Branch**: `feat/legal-cases-documents`  
**Spec ID**: `067-cases-and-parties`  
**Phase**: P12.01 — Legal / Cases & Documents (`apps/legal`)  
**Status**: Planned  
**Created**: 2026-12-27

## Goal

Enable workspaces with the `legal` module entitlement to create, organize, transition, and manage legal/advisory cases (`Case`) with collision-free workspace-scoped sequential case numbers (`CaseSequence`), associate case participants (`CaseParty`) optionally linked to workspace `Customer` records, enforce fail-closed tenant and organizational (`branch_id`/`department_id`) isolation, and record strictly PII-free audit entries and webhook events.

## User Stories & Acceptance Criteria

### US1 — Create and Browse Scoped Cases
- **As** an authorized workspace staff member or scoped API credential (`legal_cases:write` / `legal_cases:read`),
- **I want** to create cases with a workspace-sequential `case_number` (e.g. `CASE-2026-000001`), title, case type, optional summary, optional organizational scope (`branch_id`, `department_id`), and optional assigned lead (`lead_account_id`), and list/filter cases with signed cursor pagination,
- **So that** legal matters are tracked in an isolated, auditable workspace registry.
- **Acceptance Criteria**:
  1. `POST /v1/cases` requires `Idempotency-Key` (`1..128` printable ASCII chars), locks the workspace (`lock_workspace`), allocates the next `CaseSequence.next_number`, creates `Case` in status `open`, and returns `201 Created` with `ETag: "1"`.
  2. Replaying `POST /v1/cases` with the same `Idempotency-Key` and identical payload returns `201` with `Idempotent-Replayed: true` and the original case without allocating a second sequence number; reusing the key with different payload returns `409 idempotency_key_reused`.
  3. Concurrent `POST /v1/cases` calls in the same workspace produce distinct, monotonic `case_number` values with zero IntegrityErrors or lost increments (verified via PostgreSQL `TransactionTestCase`).
  4. `lead_account_id`, when provided, MUST reference an active `Membership` in the same workspace whose organizational scope covers the case's `(branch_id, department_id)`.
  5. `GET /v1/cases` supports signed cursor pagination (`limit` `1..50`, default `20`), `status`, `case_type`, `lead_account_id`, and fail-closed `ActorScope` filtering in O(1) queries (no N+1).
  6. Workspaces without the `legal` entitlement receive `403 entitlement_required`. Cross-tenant or out-of-scope case IDs return `404 not_found`.

### US2 — Update Cases and Execute Lifecycle Transitions
- **As** an authorized staff member or API credential (`legal_cases:write`),
- **I want** to edit case metadata and transition case status (`open` -> `in_progress` / `on_hold` / `closed` / `archived`, `closed` -> `open` reopen, etc.) with optimistic concurrency (`ETag`/`If-Match`),
- **So that** concurrent edits never silently overwrite each other and invalid transitions are rejected.
- **Acceptance Criteria**:
  1. `PATCH /v1/cases/{id}` and transition endpoints (`POST /v1/cases/{id}/{start,hold,close,reopen,archive}`) require `If-Match` matching the current `"<version>"`; missing returns `428 precondition_required`, stale returns `412 precondition_failed`.
  2. `archived` is terminal: editing or transitioning an `archived` case returns `409 invalid_state_transition`.
  3. Closing sets `closed_at = now`; reopening from `closed` to `open` clears `closed_at = None`.
  4. Every mutation atomically increments `version`, writes a PII-free `WorkspaceAuditEntry`, and emits a PII-free outbox `Event`.

### US3 — Manage Case Parties with Strict PII Containment
- **As** an authorized staff member or API credential (`legal_cases:write`),
- **I want** to add, update, list, and remove parties (`client`, `opposing`, `witness`, `counsel`, `other`) on a non-archived case, optionally linking a workspace `Customer`,
- **So that** all matter participants are tracked without leaking personal data into audit logs or webhooks.
- **Acceptance Criteria**:
  1. `POST /v1/cases/{id}/parties` validates `party_role`, `display_name` (`1..160`), optional `customer_id` (via `apps/customers/application/legal_customers.py`, strictly active & same-workspace), and optional `contact_email` / `contact_phone`.
  2. Adding, updating (`PATCH /v1/cases/{id}/parties/{party_id}`), or removing (`DELETE /v1/cases/{id}/parties/{party_id}`) a party on an `archived` case returns `409 invalid_state_transition`.
  3. `contact_email`, `contact_phone`, `display_name`, `title`, and `summary` are NEVER written to `WorkspaceAuditEntry.changed_fields`, `Event.data`, or logs.

### US4 — Bilingual Workspace Cases UI (AR/EN, RTL/LTR)
- **As** an authenticated workspace user,
- **I want** a bilingual `WorkspaceCases` panel inside `WorkspacePage` when `legal` is enabled,
- **So that** I can create cases, transition statuses, and manage parties in Arabic or English.

## Non-Functional & Security Requirements

- **Strict DDD**: `apps/legal/domain/` has zero Django/DRF imports. `apps/legal/api/` never imports `domain` or `models`. Cross-module reads go exclusively through `apps/workspaces/application/legal_members.py` and `apps/customers/application/legal_customers.py`.
- **Rate Limiting**: Shared Redis sliding-window limits (`LEGAL_RATE_NAMESPACE`, `LEGAL_LIMITS`).
- **Privacy**: Zero PII in events, audit logs, or error messages. All endpoints return `Cache-Control: no-store` and `Modora-Request-Id`.
