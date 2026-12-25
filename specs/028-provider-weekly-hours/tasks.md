# Tasks: Weekly provider hours

## Setup and foundational checks

- [x] T001 [P] Add the boolean entitlement and explicit operator grant in `apps/workspaces/domain/entitlements.py`, `apps/workspaces/models.py`, `apps/workspaces/migrations/0005_appointment_entitlement.py`, `apps/workspaces/application/entitlements.py`, and `apps/workspaces/management/commands/grant_appointment_booking.py`. Enable `schedule.updated` in `apps/integrations/domain/webhooks.py`. Verify enabled and disabled grants.
- [x] T002 [P] Add the pure weekly interval normalizer in `apps/catalog/domain/schedules.py`, the unique row in `apps/catalog/models.py` and schema in `apps/catalog/migrations/0005_provider_schedule.py`. Verify sort, adjacency, overlap and midnight.

## User Story 1

- [x] T003 Implement reads and locked writes in `apps/catalog/application/schedules.py` after T001–T002. Apply FR-001–004 and record exactly one event on a change.
- [x] T004 Implement dual-channel schedule transport in `apps/catalog/api/schedule_views.py` and mount in `apps/catalog/api/urls.py` after T003. Verify the frozen contract.
- [x] T005 [P] Implement the dashboard panel in `frontend/src/workspaces/WorkspaceSchedule.tsx`, `frontend/src/workspaces/scheduleApi.ts`, `frontend/src/workspaces/WorkspacePage.tsx`, `frontend/src/i18n/messages.ts`, and `frontend/src/styles.css`. Add `frontend/tests/workspace-schedule.spec.ts` for bilingual editing and stale recovery. Run frontend lint and type checking.
- [x] T006 [P] Describe and route the frozen contract in `modora/api/openapi.py`, `tests/test_openapi_contract.py`, `deploy/staging/nginx.conf`, and `tests/test_staging_contract.py`. Verify contract tests.
- [x] T007 Add domain and normal entry-point tests in `apps/catalog/tests/test_schedules.py` after T004. Verify rollback, tenant scope, credentials and a concurrent first edit on PostgreSQL.
- [x] T008 After T004–T007 run database, staging, and browser checks from `quickstart.md`. Use `frontend/tests/workspace-schedule-live.spec.ts`, `tests/staging_schedule_fixture.py`, and `scripts/verify-staging-local.py` for the real bilingual browser flow. Resolve security findings and update `docs/project-status.md` on verified completion.
