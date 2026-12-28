# Tasks: Case Tasks and Deadlines (P12.03)

**Feature**: `069-case-tasks-deadlines` | **Plan**: [plan.md](plan.md) | **Contract**: [contracts/tasks.md](contracts/tasks.md)  
**Prerequisite**: Phase 1 & Phase 2 from `specs/067-cases-and-parties/tasks.md` (`T001`–`T009`).

## Phase 1 — Domain Validation & Application Layer

- [x] **T001** Create `apps/legal/domain/task_validation.py` (stdlib-only): `validate_task_title`, `validate_task_description`, `validate_task_priority`, `validate_due_at` (ISO-8601 UTC aware datetime).
  - Check: `python -c "import apps.legal.domain.task_validation"`.
- [x] **T002** Create `apps/legal/application/task_selectors.py`:
  - `list_case_tasks(actor_ctx, workspace_id, *, case_id=None, status=None, priority=None, assigned_to_me=False, due_before=None, overdue=False, limit=20, cursor=None)` using `select_related("case")`, fail-closed `ActorScope` filter on `case__branch_id`/`case__department_id`, deterministic `due_at ASC NULLS LAST, created_at ASC, id ASC`, and `SignedCursorCodec("legal.tasks.cursor")`.
  - `get_case_task(actor_ctx, workspace_id, task_id)`.
- [x] **T003** Create `apps/legal/application/task_service.py`:
  - `create_task(...)`: locks parent `Case` (rejects `archived`), validates `assignee_account_id` via `apps/workspaces/application/legal_members.py`, supports optional `Idempotency-Key`, records PII-free `case_task.created` audit & event.
  - `update_task(...)`: `If-Match` precondition, rejects terminal states (`completed`/`cancelled`), validates `assignee_account_id`, increments `version`, records PII-free `case_task.updated` audit & event.
  - `transition_task(..., action="start"|"complete"|"cancel")`: `If-Match` precondition, optional `Idempotency-Key`, enforces `CASE_TASK_TRANSITIONS`, sets `completed_at` on `complete`, records PII-free `case_task.{updated,completed,cancelled}` audit & event.

## Phase 2 — API, OpenAPI & Integration Wiring

- [x] **T004** Create `apps/legal/api/task_serializers.py` and `apps/legal/api/task_views.py`.
- [x] **T005** Wire `task_service()` in `apps/legal/bootstrap.py`, add `/v1/cases/{id}/tasks` and `/v1/case_tasks` routes to `apps/legal/api/urls.py`, and add `_legal_schemas()` + `_legal_paths(...)` + `"legal"` tag to `modora/api/openapi.py`.
  - Check: `pytest modora/tests/test_openapi.py` (or existing OpenAPI test).

## Phase 3 — Tests, Frontend & P12 Exit Check

- [x] **T006** Write unit, API, and P12 Exit Check tests in `apps/legal/tests/{test_tasks_domain.py,test_tasks_api.py,test_p12_exit_check.py}`.
  - Check: `pytest apps/legal/tests/`.
- [x] **T007** [P] Create `frontend/src/workspaces/legalTasksApi.ts` and `frontend/src/workspaces/WorkspaceCaseTasks.tsx` (bilingual AR/EN deadline queue & case tasks), and wire Documents + Tasks panels into `frontend/src/workspaces/WorkspacePage.tsx`.
  - Check: `cd frontend && npm run typecheck && npm run lint && npm run build`.
- [x] **T008** Run full quality gates (`ruff check .`, `ruff format --check .`, `pytest apps/legal/ apps/workspaces/tests/test_entitlement_policy.py apps/workspaces/tests/test_permissions_policy.py apps/integrations/tests/test_credential_policy.py`).

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
