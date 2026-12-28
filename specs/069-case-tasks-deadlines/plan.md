# Implementation Plan: Case Tasks and Deadlines (P12.03)

**Feature**: `069-case-tasks-deadlines` (P12.03) | **Branch**: `feat/legal-cases-documents` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Implement `CaseTask` validation, O(1) deadline queue selectors with signed cursor pagination, atomic state transitions with `ETag`/`If-Match` and optional `Idempotency-Key`, dual-channel `/v1/cases/{id}/tasks` and `/v1/case_tasks` endpoints, OpenAPI registration for all P12 schemas/paths, bilingual `WorkspaceCaseTasks.tsx` UI, and the P12 Exit Check test suite.

## Data Model (`CaseTask` in `apps/legal/models.py`, created in `0001_initial.py`)

- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="legal_case_tasks")`
- `case`: `ForeignKey(Case, on_delete=models.PROTECT, related_name="tasks")`
- `title`: `CharField(max_length=200)`
- `description`: `TextField(blank=True, default="")`
- `priority`: `CharField(max_length=16, default="normal")` (`low | normal | high | urgent`)
- `status`: `CharField(max_length=16, default="todo")` (`todo | in_progress | completed | cancelled`)
- `due_at`: `DateTimeField(null=True, blank=True)` (UTC)
- `assignee_account_id`: `UUIDField(null=True, blank=True, db_index=True)`
- `completed_at`: `DateTimeField(null=True, blank=True)`
- `version`: `PositiveIntegerField(default=1)`
- `created_at`: `DateTimeField()`
- `updated_at`: `DateTimeField()`
- Constraints:
  - `case_task_valid_priority` (`priority__in=["low", "normal", "high", "urgent"]`)
  - `case_task_valid_status` (`status__in=["todo", "in_progress", "completed", "cancelled"]`)
  - `case_task_positive_version` (`version__gte=1`)
  - `case_task_valid_timestamps` (`updated_at__gte=F("created_at")`)
  - `case_task_completed_shape` (`(status="completed" & completed_at__isnull=False) | (~status="completed" & completed_at__isnull=True)`)
- Indexes:
  - `case_task_ws_due_idx(workspace, status, due_at, created_at, id)`
  - `case_task_case_due_idx(case, due_at, created_at, id)`
  - `case_task_ws_assignee_idx(workspace, assignee_account_id, status, due_at)`

## Pagination & Query Efficiency

- `GET /v1/case_tasks` and `GET /v1/cases/{id}/tasks` order by `F("due_at").asc(nulls_last=True), "created_at", "id"`.
- Signed cursor encodes `(has_due_at: bool, due_at_iso: str | None, created_at_iso: str, task_id: str)` bound to a `scope_key` capturing `(workspace_id, actor_scope, case_id, filters)`.
- Always uses `select_related("case")` so case metadata (`case_number`, `case_title`, `branch_id`, `department_id`) is fetched in a single SQL query (verified by `assertNumQueries`).

## OpenAPI & Frontend Integration

- `modora/api/openapi.py`: add `_legal_schemas()` and `_legal_paths(...)` covering all P12.01, P12.02, and P12.03 endpoints, plus tag `"legal"`.
- `frontend/src/workspaces/`:
  - `legalTasksApi.ts` + `WorkspaceCaseTasks.tsx` (bilingual AR/EN, RTL/LTR, filterable deadline queue + quick start/complete/cancel).
  - `WorkspacePage.tsx`: when `legal` entitlement is enabled, render Cases, Private Documents, and Case Tasks sections (or disabled notice when `legal` is disabled).

## Verification Strategy

1. Unit tests (`apps/legal/tests/test_tasks_domain.py`): zero Django imports, task state machine, priority/due_at validation.
2. API tests (`apps/legal/tests/test_tasks_api.py`): CRUD, `ETag`/`If-Match`, `Idempotency-Key`, `assigned_to_me`, `due_before`, `overdue`, `ActorScope` isolation, O(1) query count, PII-free audit/events.
3. P12 Exit Check (`apps/legal/tests/test_p12_exit_check.py`): full Legal Practice end-to-end flow across P12.01, P12.02, and P12.03.
4. Full repo checks: `ruff check .`, `ruff format --check .`, `pytest apps/legal/ apps/workspaces/ apps/integrations/`, and `cd frontend && npm run typecheck && npm run lint && npm run build`.
