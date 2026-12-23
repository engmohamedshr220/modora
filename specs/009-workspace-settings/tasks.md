# Tasks for P1.05 Workspace Locale, Currency and Time Zone

**Inputs** [Specification](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [API](contracts/browser-api.md) · [UI](contracts/browser-ui.md) · [Event](contracts/workspace-updated-event.md) · [Acceptance quickstart](quickstart.md)

Follow the IDs in order. Tasks marked `[P]` may run together with another task in their group after both sets of prerequisites pass. All other work follows the listed dependencies and phase checkpoints. A planning checklist supplies no implementation evidence.

## Phase 1 — Setup

- [X] T001 Confirm the P1.04 baseline in `apps/workspaces/models.py`, `apps/workspaces/migrations/0001_initial.py`, `apps/workspaces/domain/provisioning.py` and `frontend/src/workspaces/WorkspacePage.tsx`. Start from the existing provisioning view, active owner membership and defaults. **Done when** the input owners' baseline is present, and `bash scripts/verify-backend.sh` passes its isolated database and migration checks.

**Checkpoint A** blocks T002–T005. T001 must pass before changing settings code.

## Phase 2 — Foundations

- [X] T002 [P] Implement pure default validation in `apps/workspaces/domain/settings.py` and checks in `apps/workspaces/tests/test_settings_policy.py`. Apply exact choices and field order from [Workspace](data-model.md#workspace). Validate only supplied fields and report all invalid choices without mutation. **Needs** T001. **Done when** the tests cover each choice, combined failures, omissions, wrong case, whitespace and offsets.
- [X] T003 [P] Add `record_workspace_updated` in `apps/integrations/application/events.py` against the existing Event model. Follow the [event contract](contracts/workspace-updated-event.md) and require an active transaction. Preserve the creation recorder. **Needs** T001. **Done when** the recorder accepts the authorized membership, scoped UUIDs, request ID and committed snapshot and has no delivery side effect.
- [X] T004 [P] Add settings not-found, stale version and field validation application outcomes and a settings admission interface in `apps/workspaces/application/ports.py`. Implement the settings budget in `apps/workspaces/infrastructure/rate_limits.py` and add its budgets in `modora/settings.py`. Reuse the atomic Redis admission script using the namespace and limits from [write ordering](plan.md#read-and-write-ordering). Accept a trusted source and account/workspace tuple. **Needs** T001. **Done when** two adapter instances share the settings budget, Redis exceptions become unavailable, and provisioning budgets and keys still match P1.04. T015 verifies this with Redis.
- [X] T005 [P] Extend `apps/identity/api/session_transport.py` for the exact `/v1/workspaces/current` path. Opt into the scope header on this operation, require a matching Origin on PATCH, and attach request ID, no-store, localized CSRF problems and the settings scope in Vary. Preserve current callers of the transport guard. **Needs** T001. **Done when** targeted transport inspection shows unchanged P1.04 guard behavior and all settings responses can use the shared middleware. T010 verifies through Django.

**Checkpoint B** blocks T006–T010. Finish T002–T005 and run `bash scripts/verify-backend.sh` to verify the baseline, pure validation and discovery of existing tests.

## Phase 3 — User Story 1 · Review the current defaults

**Independent test** Open Workspace as an existing owner in each interface language and read all three provisioned defaults. Check that member-only and former owner sessions with no active scope cannot see those defaults.

- [X] T006 [US1] Implement the scoped read and settings version representation in `apps/workspaces/application/settings.py` and wire the read in `apps/workspaces/bootstrap.py`. Reuse the existing workspace resource formatter and Identity's current account resolver. Check workspace UUID, account ownership and active owner membership in the read selector. **Needs** Checkpoint B. **Done when** one authorized read gives the existing resource fields and correct version, while missing and hidden scope produce the same outcome. T010 verifies this through HTTP.
- [X] T007 [US1] Add the current workspace GET view in `apps/workspaces/api/settings_views.py`, the route in `apps/workspaces/api/urls.py`, and scoped guard and errors in `apps/workspaces/api/transport.py`. Validate the canonical scope header and the bodyless GET per the [API contract](contracts/browser-api.md#operations-and-scope). Quote the strong ETag and preserve the P1.04 handlers. **Needs** T005 and T006. **Done when** a scoped owner response is 200 with required headers and a request under any hidden workspace ID receives the documented 404.
- [X] T008 [P] [US1] Add the scoped GET wrapper in `frontend/src/workspaces/api.ts` and the settings summary in `frontend/src/workspaces/WorkspaceSettings.tsx`. Mount it only after account lookup, owner discovery and scoped verification in `frontend/src/workspaces/WorkspacePage.tsx`. Add labels in `frontend/src/i18n/messages.ts`. **Needs** T007. **Done when** the UI renders all three values after verification in each language and keeps the creation flow for accounts with no owned workspace.
- [X] T009 [P] [US1] Proxy the exact current route through `deploy/staging/nginx.conf`. Extend `tests/test_staging_contract.py` and `scripts/verify-staging-local.py` for both methods. Follow the existing reviewer credential removal and trusted-source handling. Send a valid scope header on the authenticated probe and check the JSON GET 401 and CSRF PATCH 403. **Needs** T007. **Done when** the isolated staging check proves both methods reach Django behind reviewer authentication.
- [X] T010 [P] [US1] Add read, owner scope, response metadata and middleware tests in `apps/workspaces/tests/test_settings_contract.py` using existing session and workspace fixtures. Cover absent, malformed and unknown scope, non-owner and inactive membership, authorized owner with membership elsewhere, missing and stale sessions, origin and method guarding, P1.04 compatibility, and lack of session extension. **Needs** T007. **Done when** the valid response contains only the resource fields and all hidden cases give the same sanitized 404.

**Checkpoint C** blocks Phase 4. Finish T008–T010. Run `bash scripts/verify-backend.sh`, `python3 scripts/verify-staging-local.py`, and `cd frontend && npm run typecheck && npm run test:e2e`. Use the read and scope checks for SC-001, SC-002 and SC-005.

## Phase 4 — User Story 2 · Save validated defaults

**Independent test** Change one default and then change the other two together. Reload and verify the values and one event for each edit. An invalid mixed patch leaves all three values saved as before.

- [X] T011 [US2] Implement `update_workspace_settings` in `apps/workspaces/application/settings.py` and bind it through `apps/workspaces/bootstrap.py`. Follow [write ordering](plan.md#read-and-write-ordering), including pre-transaction admission, then locked session, workspace and membership. Compare versions before diffing, update changed fields and the monotonic timestamp, and insert the event. **Needs** T002–T004 and Checkpoint C. **Done when** no-op and stale attempts create no record and an injected event failure rolls back the settings and version, as exercised by T014.
- [X] T012 [US2] Add bounded PATCH parsing in `apps/workspaces/api/serializers.py` and connect the update in `apps/workspaces/api/settings_views.py`. Extend `apps/workspaces/api/transport.py` with localized problems and allowed methods. Enforce the [PATCH contract](contracts/browser-api.md#patch-request), including exact Origin and CSRF, a UTF-8 JSON object with at most 2048 bytes, duplicate rejection, strict keys and field shapes, one strong If-Match, and the error table. **Needs** T011. **Done when** a valid partial PATCH returns the committed resource and ETag, and transport failures never invoke a write.
- [X] T013 [P] [US2] Add conditional update to `frontend/src/workspaces/api.ts`. Add localized edit, Save and Cancel actions to `frontend/src/workspaces/WorkspaceSettings.tsx`, supported option labels and feedback to `frontend/src/i18n/messages.ts`, and save authorization handling to `frontend/src/workspaces/WorkspacePage.tsx`. Send only changed fields, preserve omitted settings, and map known outcomes per [Save and recovery](contracts/browser-ui.md#save-and-recovery) steps 1–3. Use the existing CSRF helper and protect against duplicate clicks. **Needs** T008 and T012. **Done when** an owner can save and reload through the actual view, while changing interface language preserves selections.
- [X] T014 [P] [US2] Add PostgreSQL behavior and rollback coverage in `apps/workspaces/tests/test_settings.py`. Test preservation of legacy untouched values, P1.04 defaults and exact replay after edits, unchanged no-op timestamp, monotonic clock behavior, event count and payload, write rollback after event insertion, and no updates to unrelated scope. **Needs** T003 and T011. **Done when** the existing receipt and creation event compare unchanged after a successful edit, and a failed edit leaves the resource and event counts unchanged.
- [X] T015 [P] [US2] Add PATCH and admission coverage in `apps/workspaces/tests/test_settings_contract.py` and `apps/workspaces/tests/test_settings_rate_limits.py`. Check guard and precondition statuses, key/body bounds and rejection, unauthorized writes, field errors, cooldown and Retry-After across clients, and rollback-safe dependency failures. Assert GET works during Redis outage and settings admission does not consume provisioning budgets. **Needs** T004, T010 and T012. **Done when** no rejected case changes rows or emits an event.
- [X] T016 [US2] Add read and save fixtures in `frontend/tests/workspace-settings.spec.ts`. Cover Arabic and English at 320 and 1280 CSS pixels, focus and status, initial defaults, valid partial PATCH, reloading, field errors, cooldown and owner scope concealment. **Needs** T013. **Done when** the fixtures assert both the exact conditional request and the visible saved state in each language.

**Checkpoint D** blocks Phase 5. Finish T014–T016. Run `bash scripts/verify-backend.sh` and `cd frontend && npm run typecheck && npm run test:e2e -- workspace-settings.spec.ts`. Covers SC-001, SC-002, SC-003 and SC-005 for the read/save increment.

## Phase 5 — User Story 3 · Recover from stale and interrupted edits

**Independent test** Submit two edits loaded from one version, then recover the losing draft explicitly. Drop one successful PATCH response and confirm a fresh read settles the outcome.

- [X] T017 [P] [US3] Add synchronized PostgreSQL `TransactionTestCase` checks in `apps/workspaces/tests/test_settings_concurrency.py` with separate connections. Assert one accepted edit against a given version, even for disjoint fields, and one stale response with no duplicate event. Exercise revoke-first, write-first then revoke, and held-row timeout with the correct retry hint. **Needs** T011, T012 and Checkpoint D. **Done when** the stored values and event counts match the winning transaction in each ordering.
- [X] T018 [P] [US3] Connect stale and uncertain recovery in `frontend/src/workspaces/WorkspacePage.tsx`, `frontend/src/workspaces/WorkspaceSettings.tsx` and `frontend/src/workspaces/api.ts` and localize it in `frontend/src/i18n/messages.ts`. Follow [Save and recovery](contracts/browser-ui.md#save-and-recovery) steps 4–6. Permit one explicit resubmission against a newly reviewed version, preserve only intended fields, and fence all responses by account, scope and generation. **Needs** T013 and Checkpoint D. **Done when** the latest state is shown before approving a stale draft, and a lost confirmation triggers read-only reconciliation before Save becomes available.
- [X] T019 [US3] Extend `frontend/tests/workspace-settings.spec.ts` for competing edits, successful and unsuccessful reconciliation, retrying a failed check, and stale responses after authority loss. **Needs** T016 and T018. **Done when** a draft cannot overwrite intervening data without review and no delayed response can restore the previous account's state.
- [X] T020 [US3] Extend `frontend/scripts/workspace-live.mjs` under the existing `scripts/verify-registration-local.py --workspace` harness. Exercise the [live acceptance walkthrough](quickstart.md#live-browser-and-reviewer-proxy), including two tabs, a committed but intercepted PATCH response, a revoked session and P1.04 replay. Use the existing harness to check scoped event counts in the owned Compose project. **Needs** T017–T019. **Done when** the live run reports verified state and count evidence with synthetic accounts.

**Checkpoint E** blocks Phase 6. Finish T017–T020. Run `bash scripts/verify-backend.sh`, `cd frontend && npm run test:e2e -- workspace-settings.spec.ts`, and from the root run `python3 scripts/verify-registration-local.py --workspace`. Covers SC-002, SC-003 and SC-004.

## Phase 6 — Acceptance evidence

- [X] T021 Run every applicable command in `specs/009-workspace-settings/quickstart.md`, including staging, all browser tests and pre-commit. Record the date, revision, environment and results for SC-001 through SC-005 in `docs/project-status.md`. Mark any failure with evidence and keep the hosted P0.04 delivery gate separate. **Needs** Checkpoint E. **Done when** the local P1.05 row matches the collected evidence and includes the local update event and P2 delivery boundary.

## Dependencies and execution

| Increment | Blocks |
| --- | --- |
| Baseline T001 | T002–T005 may run in parallel in separate files. |
| Foundations T002–T005 | US1. After T006 and T007, T008–T010 can run independently. |
| US1 checkpoint | US2. After T011 and T012, T013–T015 can run independently. T016 follows T013. |
| US2 checkpoint | US3. T017 and T018 can run in parallel. T019 follows T018, then T020 checks the integrated behavior. |
| US3 checkpoint | T021 checks completion across all stories. |

US1 provides a read-only increment. US1 and US2 form the smallest usable management flow. Complete US3 recovery and all acceptance checks before marking P1.05 locally verified.
