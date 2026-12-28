# Feature Specification: Case Tasks and Deadlines (P12.03)

**Feature Branch**: `feat/legal-cases-documents`  
**Spec ID**: `069-case-tasks-deadlines`  
**Phase**: P12.03 — Legal / Cases & Documents (`apps/legal`)  
**Status**: Planned  
**Created**: 2026-12-27

## Goal

Enable legal teams to create, assign, filter, and complete case-linked tasks and UTC deadlines (`CaseTask`) with a workspace-wide deadline queue (`GET /v1/case_tasks`) supporting signed cursor pagination and O(1) query performance, optimistic concurrency (`ETag`/`If-Match`), PII-free audit/events, and a full P12 Exit Check verifying the end-to-end Legal Practice workflow.

## User Stories & Acceptance Criteria

### US1 — Create and Manage Case-Linked Tasks
- **As** an authorized workspace staff member or scoped API credential (`legal_tasks:write`),
- **I want** to create tasks linked to a non-archived case with a title, optional description, priority (`low|normal|high|urgent`), UTC deadline (`due_at`), and optional assignee (`assignee_account_id`),
- **So that** court filings, client reviews, and filing deadlines are tracked on each case.
- **Acceptance Criteria**:
  1. `POST /v1/cases/{id}/tasks` supports optional `Idempotency-Key`, locks parent `Case` (rejecting `archived` cases with `409 invalid_state_transition`), validates `assignee_account_id` via `apps/workspaces/application/legal_members.py` (must be an active workspace member covering the case's org scope), and creates `CaseTask` in status `todo` with `version = 1` (`201 Created`, `ETag: "1"`).
  2. `GET /v1/cases/{id}/tasks` lists tasks for the case with signed cursor pagination (`limit` `1..50`, default `20`), `status`, and `priority` filters, ordered by `due_at ASC NULLS LAST, created_at ASC, id ASC`.

### US2 — Workspace Deadline Queue & Filtering
- **As** an authorized workspace staff member or API credential (`legal_tasks:read`),
- **I want** to browse a workspace-scoped deadline queue (`GET /v1/case_tasks`) with filters for `status`, `priority`, `assigned_to_me`, `due_before`, and `overdue`,
- **So that** lawyers can immediately see upcoming and overdue deadlines across all cases in their organizational scope.
- **Acceptance Criteria**:
  1. `GET /v1/case_tasks` uses `select_related("case")` (O(1) query count regardless of page size) and enforces fail-closed `ActorScope` on `case__branch_id`/`case__department_id`.
  2. `assigned_to_me=true` filters `assignee_account_id=actor_ctx.account_id` for session callers (returns `400 validation_error` for API credentials without an account identity).
  3. `overdue=true` filters `status__in=("todo", "in_progress")` and `due_at__lt=now` (UTC).
  4. `due_before=<ISO-8601 UTC>` filters `due_at__lte=<parsed_utc>`.
  5. Ordering is deterministic (`due_at ASC NULLS LAST, created_at ASC, id ASC`) with signed cursor pagination (`SignedCursorCodec("legal.tasks.cursor")`).

### US3 — Task Updates & State Machine Transitions
- **As** an authorized staff member or API credential (`legal_tasks:write`),
- **I want** to update task fields and execute explicit transitions (`start`, `complete`, `cancel`) with `ETag`/`If-Match` and optional `Idempotency-Key`,
- **So that** deadline completion is atomic, auditable, and safe under concurrent edits.
- **Acceptance Criteria**:
  1. State machine:
     - `todo` -> `in_progress`, `completed`, `cancelled`
     - `in_progress` -> `completed`, `cancelled`
     - `completed` -> terminal (none)
     - `cancelled` -> terminal (none)
  2. `PATCH /v1/case_tasks/{task_id}` and `POST /v1/case_tasks/{task_id}/{start,complete,cancel}` require `If-Match` (`428`/`412`), reject terminal states with `409 invalid_state_transition`, increment `version`, and set `completed_at = now` on `complete`.
  3. Every mutation writes a PII-free `WorkspaceAuditEntry` and outbox `Event` (`case_task.created`, `case_task.updated`, `case_task.completed`, `case_task.cancelled`) containing ONLY opaque IDs (`case_id`, `task_id`, `status`, `priority`, `version`, `actor_type`).

### US4 — Bilingual Case Tasks UI & P12 Exit Check
- **As** an authenticated workspace user,
- **I want** a bilingual `WorkspaceCaseTasks` deadline queue and case task panel inside `WorkspacePage`,
- **So that** legal teams can manage cases, parties, private documents, and deadlines end-to-end.
- **P12 Exit Check (`test_p12_exit_check.py`)**:
  - Verifies the full Legal Practice journey: enable `legal` entitlement -> create case (`CASE-YYYY-000001`) -> add client party linked to `Customer` -> upload `restricted` document -> verify non-owner staff denied (`403`) -> owner grants `read` -> staff downloads byte-exact file with security headers -> owner revokes grant -> staff denied (`403`) -> create case task with deadline -> verify in `GET /v1/case_tasks?overdue=...` -> start & complete task -> close case -> verify zero PII/filenames/storage_keys across all `WorkspaceAuditEntry` and `Event` records.
