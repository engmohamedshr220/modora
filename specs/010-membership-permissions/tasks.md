# Implementation Tasks — Workspace Membership and Role Permissions

**Feature** P1.06 · **Branch** `010-membership-permissions`

[Specification](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [Authorization contract](contracts/authorization.md) · [Quickstart](quickstart.md)

Complete the phases in order. Each task lists its exact prerequisites and completion check. Tasks marked `[P]` use different files from other tasks at the same checkpoint.

## Phase 1 — Setup

- [x] T001 Confirm the P1.04 and P1.05 inputs in `apps/workspaces/models.py`, `apps/workspaces/application/provisioning.py`, `apps/workspaces/application/settings.py` and `apps/workspaces/api/urls.py`. **Prerequisites:** none. **Done when** the existing workspace and membership schema, owned discovery route, and current settings GET/PATCH with the P1.05 transaction are present. Run `bash scripts/verify-backend.sh` from the repository root to establish the local baseline and record any pre-existing failure separately.

## Phase 2 — Shared permission foundation

- [x] T002 [P] Implement the role table in `apps/workspaces/domain/permissions.py` per [Role grants](data-model.md#role-grants). Define `READ_SETTINGS` and `WRITE_SETTINGS` and `roles_granting(permission)`. **Prerequisite:** T001. **Done when** either exact supported permission yields `frozenset({"owner"})` and any other action yields an empty set. The module imports no framework code.
- [x] T003 [P] Add dependency-free unit tests in `apps/workspaces/tests/test_permissions_policy.py` for both exact permissions, case variants, an empty string, an unknown action and a wildcard. **Prerequisite:** T001. **Done when** the suite passes with T002 via `python3 -m unittest apps.workspaces.tests.test_permissions_policy`.
- [x] T004 Implement `memberships_granting` in `apps/workspaces/application/permissions.py` per [Shared Workspaces application rules](contracts/authorization.md#shared-workspaces-application-rules). Accept concrete workspace IDs and the discovery `OuterRef`. **Prerequisites:** T002 and T003. **Done when** the lazy Membership queryset requires the verified account, requested workspace, active status, a role granted by the domain and matching workspace owner. It supports `Exists`, `select_related("workspace")`, and `select_for_update(of=("self",))` at its call sites.

**Blocking checkpoint.** Complete T001–T004. Run `python3 -m unittest apps.workspaces.tests.test_permissions_policy` to verify the domain policy before adopting the selector.

## Phase 3 — User Story 1 · Use workspace settings as the owner

**Independent test.** An owner with an active membership elsewhere can discover, read and edit the owned workspace. An account with only another workspace membership receives creation discovery. Covers FR-001, FR-002, FR-004, FR-006 and SC-001.

- [x] T005 [P] Update `read_owned_workspace` in `apps/workspaces/application/provisioning.py` to annotate the owned row with `Exists(memberships_granting(account_id, OuterRef("pk"), READ_SETTINGS))`. Maintain the existing body and failure mappings. **Prerequisite:** T004. **Done when** absent ownership yields `workspace: null`, an owned row with no grant yields `404 not_found`, and an active owner receives the current resource through one workspace query after authentication. Keep the create and receipt code paths on their existing contract.
- [x] T006 [P] Update `SettingsService.read` in `apps/workspaces/application/settings.py` to use the shared `READ_SETTINGS` lookup and fetch the authorized workspace through `select_related("workspace")`. Keep the current snapshot and ETag format. **Prerequisite:** T004. **Done when** a matching owner gets the snapshot after one Workspaces statement, an empty result raises `SettingsNotFound`, and the existing database failure handling applies.
- [x] T007 Update PATCH authorization in `apps/workspaces/application/settings.py` per the [write lookup and ordering](contracts/authorization.md#shared-workspaces-application-rules). Use `WRITE_SETTINGS` for both checks, remove the superseded `owned_settings` selector, and keep Redis outside the transaction. **Prerequisites:** T004 and T006. **Done when** both write checks use the shared lookup, the locked check follows the Identity and workspace locks, and a changed PATCH uses the locked membership as event actor. Preserve no-op, ETag, rollback, timeout and dependency outcomes.
- [x] T008 Add success coverage in `apps/workspaces/tests/test_membership_permissions.py` for owning one workspace and belonging to another, member-only discovery, a saved settings edit with the correct event actor, and create replay after an edit. Assert the one-query scoped read and discovery behavior after session resolution using the existing application test patterns. **Prerequisites:** T005 and T007. **Done when** all cases pass on the backend gate and match SC-001.

**Blocking checkpoint.** Complete T005–T008 and run `bash scripts/verify-backend.sh`. Require SC-001 and the existing provisioning and settings suites to pass before extending the denial matrix.

## Phase 4 — User Story 2 · Keep workspace settings private

**Independent test.** Compare private settings GET and PATCH against an unknown workspace using otherwise valid transport for each ineligible relationship. Covers FR-001 through FR-004, FR-007 and SC-002.

- [x] T009 Extend `apps/workspaces/tests/test_membership_permissions.py` with the signed-in denial matrix from [Browser behavior](contracts/authorization.md#browser-behavior) and [SC-002](quickstart.md#backend-acceptance). Include an owner with missing or inactive membership, non-owner member, unknown role/status, unrelated account, owner mismatch, and a role in the wrong workspace. **Prerequisite:** T008. **Done when** every GET and PATCH case yields the same hidden status, code, text and shape as a random UUID apart from request IDs, with no settings/ETag or change/event. Also verify inactive owned discovery is hidden.
- [x] T010 Extend `apps/workspaces/tests/test_membership_permissions.py` for missing, expired, revoked and ineligible session outcomes and known dependency failure. Inject the dependency failure through the existing application boundary. **Prerequisite:** T009. **Done when** well-formed requests receive `401 authentication_required` for invalid sessions and `503 service_unavailable` for the simulated outage, with zero writes, settings disclosure or events.

**Blocking checkpoint.** Complete T009–T010 and run `bash scripts/verify-backend.sh`. SC-002 requires both the hidden scope and authentication matrices to pass.

## Phase 5 — User Story 3 · Apply membership changes during active use

**Independent test.** Commit a membership change while a save is waiting. In a second test, hold the save after it locks the membership, verify another connection cannot obtain the row lock, then commit the save and revoke access. Covers FR-005 through FR-007 and SC-003 through SC-004.

- [x] T011 [P] Implement a PostgreSQL `TransactionTestCase` for membership-first ordering in `apps/workspaces/tests/test_membership_permissions_concurrency.py`. Follow the bounded worker and connection isolation pattern in `apps/workspaces/tests/test_settings_concurrency.py`. Pause the save after preflight at the admission boundary, deactivate the membership in another connection, commit, and release the worker. **Prerequisite:** T010. **Done when** the save raises `SettingsNotFound` and settings, version and scoped event count are unchanged.
- [x] T012 Add save-first ordering in `apps/workspaces/tests/test_membership_permissions_concurrency.py`. Pause the saver inside the real event recorder wrapper after insertion and before commit. Follow [SC-003](quickstart.md#backend-acceptance) for the separate nonblocking lock attempt and subsequent deactivation. **Prerequisite:** T011. **Done when** the row lock attempt yields `55P03`, the winning update commits with exactly one scoped event, the membership change then commits, and fresh reads and saves are denied with the session still eligible.
- [x] T013 [P] Extend `frontend/tests/workspace-settings.spec.ts` with a same-account loss of access case in both interface languages. Use the existing fixture's held save response, change the owned discovery result to `404 not_found`, trigger focus revalidation, then release the old response. **Prerequisite:** T010. **Done when** both variants show the existing localized unavailable state and the released response cannot restore the settings, draft, or edit control.

**Blocking checkpoint.** Complete T011–T013. Run `bash scripts/verify-backend.sh` for SC-003 and `npm run test:e2e -- workspace-settings.spec.ts` from `frontend/` for SC-004 after the Playwright setup in the quickstart.

## Phase 6 — Verification and evidence

- [x] T014 Run the full [quickstart](quickstart.md), including `python3 scripts/verify-registration-local.py --workspace` and `pre-commit run --all-files`. Record the revision, command, environment and result for each SC in `docs/project-status.md`. **Prerequisites:** T012, T013 and the Phase 5 checkpoint. **Done when** all four acceptance criteria have local evidence and any separate hosted or staging evidence is labeled by environment.

## Dependencies and implementation strategy

- T001 enables T002 and T003 in parallel. T004 requires both and enables T005 and T006 in parallel. T007 follows T006 since both edit settings. T008 requires both entry points.
- The story checkpoints run in order so isolation and concurrency tests cover the integrated path. T011 followed by T012 can run alongside T013 because the backend and frontend tests use separate files.
- The first demonstrable increment is the owner workflow in US1. The P1.06 acceptance gate includes US2 and US3 before release evidence is recorded.
