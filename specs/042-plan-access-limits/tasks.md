# Tasks: Plan Access and Usage Limits (P5.02)

- [x] **T001** Create Spec Kit artifacts (`specs/042-plan-access-limits/spec.md`, `plan.md`, `tasks.md`).
- [x] **T002** Implement pure domain module `apps/workspaces/domain/plan_access.py` (zero Django/DRF imports).
- [x] **T003** Implement `PlanAccessService` in `apps/workspaces/application/plan_access.py` reusing `WorkspaceEntitlement` without direct cross-app model imports.
- [x] **T004** Implement `workspace_plan_access_endpoint` in `apps/workspaces/api/plan_access_views.py`.
- [x] **T005** Add unit and integration tests in `apps/workspaces/tests/test_plan_access.py`.
- [x] **T006** Add typed frontend API client `frontend/src/workspaces/planAccessApi.ts`.
- [x] **T007** Add bilingual AR/EN RTL/LTR component `frontend/src/workspaces/WorkspacePlanAccess.tsx`.
- [x] **T008** Add Playwright E2E spec `frontend/tests/workspace-plan-access.spec.ts` using route mocks.
- [x] **T009** Run `uv run ruff check` on all created Python files.

## Verification Checkpoints

- `uv run ruff check apps/workspaces/domain/plan_access.py apps/workspaces/application/plan_access.py apps/workspaces/api/plan_access_views.py apps/workspaces/tests/test_plan_access.py`
