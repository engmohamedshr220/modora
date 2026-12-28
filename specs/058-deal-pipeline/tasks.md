# Tasks: Move Deals Through a Pipeline (P9.02)

**Input**: `specs/058-deal-pipeline/`
**Prerequisites**: `spec.md`, `plan.md`, `data-model.md`, `contracts/deals.md`, `quickstart.md`

## Execution rules

- Complete tasks in ID order except explicit parallel tasks. Do not start a later phase before its checkpoint passes.
- Tests are required by the P9 request. Add regression coverage before implementation in each story.
- [P] means the task can run independently after named prerequisites because ownership is limited to distinct files.
- Run all commands from the repository root unless the command changes directory.

## Phase 1: Foundations

**Purpose**: Define permissions, persistence, and integration extensions before use cases.

- [x] T001 Add pure domain tests for stage code and bilingual label validation, default and version-zero pipeline behavior, active ordering and archive rules, title validation, ETag parsing, allowed stage transitions, and no-op semantics in apps/crm/tests/test_deal_policy.py and apps/crm/tests/test_pipeline_policy.py. Add importable minimal signatures in apps/crm/domain/deals.py and apps/crm/domain/pipeline.py so tests execute. Completion: focused tests fail on expected missing rules, not fixture/import errors.
- [x] T002 [P] Add `deals:read`, `deals:write`, and owner-only `pipeline:write` role permissions and least-privilege tests in `apps/workspaces/domain/permissions.py`, `apps/workspaces/application/permissions.py`, and `apps/workspaces/tests/test_permissions_policy.py`. Preserve existing role grants. Completion: owners/receptionists write deals, visible staff read, and only owners configure pipeline.
- [x] T003 [P] Add Deal, Pipeline, PipelineStage, and DealActivity models and constraints in `apps/crm/models.py` plus `apps/crm/migrations/0002_deals_and_pipeline.py`. Add unique deal-per-lead and workspace stage-code constraints, protected relationships, positive revisions, order indexes and activity paging index. Completion: migration applies and `python manage.py makemigrations --check --dry-run` reports no model drift.
- [x] T004 [P] Add new `deals:read`, `deals:write`, and `pipeline:write` credential bit assignments in `apps/integrations/domain/credentials.py`, and deal/pipeline event allowlist entries in `apps/integrations/domain/webhooks.py`. Extend `apps/integrations/models.py`, create apps/integrations/migrations/0017_deal_credential_scopes.py, and add credential/webhook domain tests. Keep all old bit values unchanged. Completion: old and new scope masks round-trip and the three event types validate.
- [x] T005 [P] Add allowlisted deal/pipeline audit action constants and public recording functions in apps/workspaces/domain/audit.py and apps/workspaces/application/audit.py, with the audit action constraint migration in apps/workspaces/migrations/0014_deal_pipeline_audit.py. Test exact allowed metadata in apps/workspaces/tests/test_audit_policy.py. Reject titles, labels, contact data and unrecognized fields. Completion: audit policy tests accept only technical metadata and existing audit tests pass.
- [x] T006 Add CRM deal actors, outcomes, dependency error mapping, application permission resolution through the public Workspaces interface, lock-time authority rechecks, and shared admission wiring in `apps/crm/application/ports.py`, `apps/crm/application/authority.py`, `apps/crm/infrastructure/rate_limits.py`, and `apps/crm/bootstrap.py`. Call public Workspaces/Identity/Integrations interfaces only. Completion: application imports do not import CRM API or adapter implementations, and permission/entitlement/revocation tests show fail-closed results.
- [x] T007 Implement pure stage and deal rules in `apps/crm/domain/pipeline.py` and `apps/crm/domain/deals.py` after T001. Completion: T001 passes, including terminal transitions, archived target rejection, Unicode validation, and strong version tags.

**Foundation checkpoint**: Run CRM domain and Workspaces/Integrations policy tests and migration drift check. Do not begin story work until T002–T007 pass.

## Phase 2: User Story 1 — Convert a lead into a deal (Priority P1)

**Goal**: Convert one visible lead once, preserve scope and link, and replay safely.

**Independent test**: Convert through session and Bearer, reload lead and deal, retry the original attempt, and race two distinct callers.

- [x] T008 [US1] Add conversion integration and PostgreSQL concurrency tests in `apps/crm/tests/test_deal_conversion.py` and `apps/crm/tests/test_deal_concurrency.py`. Cover one deal per lead, inherited scope/assignee, different-key conflict, same-key identical receipt, changed-body key reuse, mixed-channel race, revocation before replay, archived lead scope, and rollback injection. Completion: new tests reach the expected missing-feature errors.
- [x] T009 [US1] Implement virtual version-zero defaults, transactionally materialized default stages, scoped lead-to-deal conversion and minimal receipt in `apps/crm/application/deals.py` and `apps/crm/application/pipeline.py` after T008. Lock Workspace/authority, then Pipeline, then visible Lead; use durable IdempotencyService and unique `Deal.lead_id`. Write DealActivity, audit and outbox in the same transaction. Completion: T008 passes and no GET creates rows.
- [x] T010 [US1] Add conversion request/response validation, POST view and URL in `apps/crm/api/deal_views.py` and `apps/crm/api/urls.py` after T009. Require `Idempotency-Key`, enforce body bounds, return minimal receipt, Location, ETag, no-store and localized safe errors. Completion: session and Bearer API tests pass for create, replay, conflict, denial and dependency outage.
- [x] T011 [US1] Extend OpenAPI, the additive related Link header on visible lead detail in `apps/crm/api/lead_views.py`, and staging route policy in `modora/api/openapi.py`, `deploy/staging/nginx.conf`, `tests/test_openapi_contract.py` and `tests/test_staging_contract.py`. Completion: documented route, schemas, scopes, headers and failures match `contracts/deals.md` and staging exposes the route only through the private shell.

**US1 checkpoint**: Run deal domain, conversion, concurrency, Workspaces and Integrations tests, OpenAPI and staging contract tests. Verify SC-001 and the conversion portion of SC-002/SC-006 before T012.

## Phase 3: User Story 2 — Browse and progress deals (Priority P1)

**Goal**: Read scoped deals and history, move stages atomically, and prevent stale or terminal changes.

**Independent test**: Page through mixed-scope deals and activity, move one deal twice, race two stale writers, and verify one history record per committed move.

- [x] T012 [US2] Add scoped list/detail/activity and movement tests in `apps/crm/tests/test_deal_browse.py`, `apps/crm/tests/test_deal_movement.py`, and `apps/crm/tests/test_deal_concurrency.py`. Cover filters, stable signed cursor context, page bounds, constant query count, hidden UUID equivalence, read-only role, current-stage no-op, stale ETag, terminal rejection, same-key replay, cross-channel race and rollback. Completion: tests demonstrate the expected absent behavior.
- [x] T013 [US2] Implement bounded scoped Deal and DealActivity selectors plus lock-protected stage movement in `apps/crm/application/deals.py` after T012. Recheck authority, resolve the target in the same workspace pipeline, compare revision, and atomically update Deal, activity, audit, outbox and idempotency receipt. Completion: T012 passes with no N+1 query growth and replay/rejection/no-op emits no duplicates.
- [x] T014 [US2] Add GET deals, GET deal detail, GET activity and PATCH stage views in `apps/crm/api/deal_views.py` and `apps/crm/api/urls.py` after T013. Enforce exact query/body fields, signed actor-bound cursors, `If-Match`, idempotency, no-store and safe error mapping. Completion: transport tests pass for session and Bearer.
- [x] T015 [US2] Complete OpenAPI operations/schemas for deal browse, detail, history and stage movement in `modora/api/openapi.py` and `tests/test_openapi_contract.py`. Completion: contract test verifies the exact added paths, methods, scopes, cursor and precondition/error responses.

**US2 checkpoint**: Run CRM deal browse/movement/concurrency tests, API contracts and `ruff check apps/crm apps/workspaces apps/integrations`. Verify SC-002, SC-003 and the movement portion of SC-006 before T016.

## Phase 4: User Story 3 — Configure the workspace pipeline (Priority P2)

**Goal**: Let owners update a bilingual ordered stage set with occupancy and stale-edit protection.

**Independent test**: Configure one workspace, reject an occupied archive, move a deal out, archive/restore, and verify another workspace is unchanged.

- [x] T016 [US3] Add pipeline configuration and concurrency tests in `apps/crm/tests/test_pipeline_config.py`. Cover v0 read without writes, first update materialization, complete-stage-set validation, unique codes, reserved terminal stages, order, label limits, occupied archival, last-active-stage rule, archived restoration, stale revisions, key replay, workspace isolation and rollback. Completion: tests fail only on unimplemented behavior.
- [x] T017 [US3] Implement full-replacement pipeline configuration in `apps/crm/application/pipeline.py` after T016. Lock workspace authority/configuration, enforce `If-Match` and durable idempotency, validate active occupancy before writes, and record only technical audit/event data. Completion: T016 passes; no-op and stale/conflicting attempts leave version and side effects unchanged.
- [x] T018 [US3] Add GET and PUT pipeline API views in `apps/crm/api/pipeline_views.py` and `apps/crm/api/urls.py` after T017. Return the virtual v0 default without persistence, require owner/pipeline permission and bounded complete stage payload for writes, and localize errors. Completion: session/Bearer tests verify owner-only update, version-zero, stale and occupied responses.
- [x] T019 [US3] Add pipeline OpenAPI schemas and extend migration/staging verification for the pipeline endpoint in `modora/api/openapi.py`, `tests/test_openapi_contract.py` and `tests/test_staging_contract.py`. Completion: pipeline write scope, ETag/idempotency and stage response schemas pass exact contract assertions.

**US3 checkpoint**: Run pipeline policy/configuration tests, CRM tests, OpenAPI, staging and migration-upgrade tests. Verify SC-005 and pipeline portions of SC-002/SC-006 before UI integration.

## Phase 5: Dashboard and end-to-end integration

**Purpose**: Deliver the real bilingual lead-to-deal workflow and stage editor.

- [x] T020 [P] Use Stitch MCP to design the responsive deal pipeline, detail/history and owner stage editor screens. Record the chosen layout and Stitch screen references in specs/058-deal-pipeline/design.md, then reuse existing workspace component/design patterns. Completion: Stitch output covers a compact 320px layout, desktop stage browsing, keyboard-operable movement, owner configuration, empty/denied/conflict states and both writing directions.
- [x] T021 [P] Implement the typed API client and deals dashboard in `frontend/src/workspaces/dealApi.ts`, `frontend/src/workspaces/WorkspaceDeals.tsx`, `frontend/src/workspaces/WorkspaceLeads.tsx`, `frontend/src/workspaces/WorkspacePage.tsx`, `frontend/src/i18n/messages.ts`, and `frontend/src/workspaces/WorkspaceCredentials.tsx`. Integrate real API calls, lead conversion/link, deal filter/detail/history/move, owner stage editor, explicit scopes, cache invalidation and authority epoch guards. Completion: format, typecheck, lint and build pass.
- [x] T022 Add Playwright coverage in `frontend/tests/workspace-deals.spec.ts` and `frontend/tests/workspace-deals-live.spec.ts` for English and Arabic, keyboard conversion/movement/configuration, 320px/1280px, stale conflicts, occupied archive and denied-cache clearing. Completion: focused browser tests pass against real API routes and assert UI/API agreement.
- [x] T023 Add isolated synthetic deal fixtures and staging runner integration in `tests/crm_staging_fixture.py`, `scripts/verify-staging-local.py`, and `scripts/verify-backend.sh`. Completion: private same-origin staging runs conversion, movement, history, configuration and two-workspace isolation, and disposable resources are removed.

## Phase 6: P9.02 acceptance and documentation

- [x] T024 Run applicable backend test, lint, format, migration-drift, OpenAPI, staging-contract, frontend format/typecheck/lint/build, focused Playwright, full frontend E2E and local staging commands from `specs/058-deal-pipeline/quickstart.md`. Record exact environment/results in `specs/058-deal-pipeline/verification.md`. Completion: all specified checks pass; no failures are reclassified as skips.
- [x] T025 After all T024 checks pass, request an independent read-only Sol security, DDD, concurrency, and frontend integration review of the P9.02 diff and recorded evidence. Fix findings and rerun their affected checks. Completion: reviewer approves or documents a specific remaining blocker; no completion claim is made while a finding remains open.
- [x] T026 After T024 and T025 pass, update docs/project-status.md, docs/domain-model.md, docs/roadmap.md, AGENTS.md, and completed boxes in this task list. Completion: P9.02 is marked complete only with evidence links and P9.03 remains planned.

## Dependency order

T001 precedes T007. T002–T005 may run independently after T001. T006 follows T002 and T004. T007 and the foundation checkpoint follow T001–T006. Story order is US1 (T008–T011), US2 (T012–T015), US3 (T016–T019), then dashboard/integration (T020–T023), acceptance (T024), independent review (T025), and documentation (T026). T020 may run after T016 in parallel with T017–T019. T021 may run in parallel with backend API work after T020 because the accepted HTTP contract is its input and it owns only frontend paths. T022 live verification and T023 staging integration wait until T019 is complete.

## Strategy

Complete foundations first, then deliver conversion as the first usable increment, deal browse/movement as the second, and pipeline customization as the third. The dashboard and live acceptance follow only after backend contracts stabilize. No completion status is published until test, runtime, and independent review evidence is recorded.
