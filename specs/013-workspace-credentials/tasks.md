# Implementation Tasks — Workspace API Credentials

**Feature** P2.01 · **Branch** `013-workspace-credentials`

[Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [Application contract](contracts/application.md) · [HTTP contract](contracts/http.md) · [Browser contract](contracts/browser-ui.md) · [Quickstart](quickstart.md)

Follow the phases in order. Marked tasks in the same phase can run independently after their prerequisites.

## Phase 1 — Setup

- [X] T001 Establish the local baseline with `scripts/verify-backend.sh` and `frontend/package.json`. **Prerequisite** none. **Done when** `bash scripts/verify-backend.sh` and `cd frontend && npm run test:e2e` pass the existing suites, or preexisting failures are recorded.

## Phase 2 — Shared foundation

- [X] T002 [P] Define normalization, mask conversion and lifecycle status rules in `apps/integrations/domain/credentials.py` and exercise them in `apps/integrations/tests/test_credential_policy.py`. **Prerequisite** T001. **Done when** tests cover NFC labels in Arabic and English, limits and excluded characters, all three scope selections, invalid scope shapes, revoked precedence and the exact expiry boundary.
- [X] T003 [P] Add owner authority in `apps/workspaces/domain/permissions.py` and `apps/workspaces/application/permissions.py` with focused coverage in `apps/workspaces/tests/test_credential_owner_permission.py`. **Prerequisite** T001. **Done when** the [management authority contract](contracts/application.md#management-authority-and-ordering) returns the same verified membership in both modes, denies wrong/inactive memberships, and refuses locked mode outside a transaction.
- [X] T004 Add the two models and migration in `apps/integrations/models.py` and `apps/integrations/migrations/0002_workspace_credentials.py` from the [data model](data-model.md). **Prerequisite** T002. **Done when** the migration creates two empty tables with their specified checks and indexes, and the backend gate reports no drift.
- [X] T005 [P] Add token generation, verifier lookup input and the signed cursor adapter in `apps/integrations/infrastructure/credentials.py`. **Prerequisites** T002 and T004. **Done when** the adapter creates a 32-byte opaque prefixed token with a separate digest, rejects invalid token shape, and decodes only a valid cursor in the current workspace using the signing context in the [plan](plan.md#technical-context).
- [X] T006 [P] Add shared admission budgets to `modora/settings.py` and the adapter in `apps/integrations/infrastructure/credential_admission.py`. **Prerequisites** T002 and T004. **Done when** the adapter uses the existing atomic Redis script, exact [budget groups](contracts/application.md#shared-admission), privacy-safe keys and typed admission results.
- [X] T007 [P] Define immutable result/principal types and transport-neutral errors in `apps/integrations/application/credential_types.py`. **Prerequisites** T002 and T004. **Done when** the metadata follows the HTTP allowlist, retry results hold no plaintext, and implicit representations hide plaintext on first success.
- [X] T008 [P] Add `apps/integrations/tests/__init__.py` and enable its suite in `scripts/verify-backend.sh`. **Prerequisites** T002 and T004. **Done when** the isolated gate discovers Integrations policy tests alongside existing Identity, Workspaces and upgrade suites.
- [X] T009 Add PostgreSQL schema and adapter checks in `apps/integrations/tests/test_credential_storage.py` and `apps/integrations/tests/test_credential_admission.py`. **Prerequisites** T004–T008. **Done when** tests verify verifier uniqueness, allowed scopes/expiry, lifecycle shapes and unique rotation/retry relations, valid and invalid cursor input, shared multi-instance Redis limits, independent revoke budget and unavailable behavior.

**Blocking checkpoint.** Complete T002–T009 and run `bash scripts/verify-backend.sh`. Require the foundation tests and additive migration checks to pass.

## Phase 3 — User Story 1 · Issue and find a scoped credential

**Independent test.** An authorized owner issues one read-only credential, receives its secret once and finds its metadata in the list. Verify FR-001, FR-002, FR-003, FR-005, FR-007 and the issuance portion of SC-001.

- [X] T010 [US1] Add owner-scoped `list_credentials` in `apps/integrations/application/credentials.py`. **Prerequisites** T003, T005–T007 and the Phase 2 checkpoint. **Done when** authority precedes reads, ordering and page bounds match the [HTTP contract](contracts/http.md#input-and-pagination), and metadata excludes the secret and verifier.
- [X] T011 [US1] Add `issue_credential` in `apps/integrations/application/credentials.py` and bind it in `apps/integrations/bootstrap.py`. **Prerequisite** T010. **Done when** normalized input, fresh authority and shared admission precede writes, one audit row and credential commit together, same-key replay returns metadata with no new write, and key reuse with changed content conflicts.
- [X] T012 [US1] Implement browser list and issue transport in `apps/integrations/api/credentials.py`, `apps/integrations/api/transport.py`, `apps/integrations/api/urls.py`, `modora/urls.py` and `apps/identity/api/session_transport.py`. **Prerequisite** T011. **Done when** routes reject bearer management, require the scoped live owner session and POST CSRF, and map status, no-store headers, request IDs and one-time result shape per the [HTTP contract](contracts/http.md). Preserve existing browser auth behavior.
- [X] T013 [P] [US1] Verify issue/list, replay, no-op denial and transport in `apps/integrations/tests/test_credential_management.py`. **Prerequisite** T012. **Done when** tests cover both owners, wrong session/scope, malformed inputs, key mismatch, stable forward and backward pages and no secret in list/replay/errors or unauthorized outcomes.
- [X] T014 [P] [US1] Add issue-only dashboard list, pager and form in `frontend/src/workspaces/credentialApi.ts`, `frontend/src/workspaces/WorkspaceCredentials.tsx`, `frontend/src/workspaces/WorkspacePage.tsx`, and `frontend/src/i18n/messages.ts`. **Prerequisite** T012. **Done when** the guarded section is usable in Arabic and English, retries reuse an unchanged command key, and one-time state clears in all [browser contract](contracts/browser-ui.md#one-time-secret-and-retry) cases.
- [X] T015 [P] [US1] Route the credential browser requests in `frontend/vite.config.ts` and `deploy/staging/nginx.conf`, with assertions in `tests/test_staging_contract.py` and a live probe in `scripts/verify-staging-local.py`. **Prerequisite** T012. **Done when** local Vite forwards credential requests and reviewer staging serves management behind Basic authentication while stripping its Authorization header and replacing trusted proxy source headers. Apply the same protected locations to the forthcoming rotate/revoke paths. Assert unauthenticated management is denied, a reviewer request without a platform session reaches Django and returns its JSON 401, and reviewer-authenticated self-inspection returns 404 at the proxy.

**Blocking checkpoint.** Complete T010–T015. Run `bash scripts/verify-backend.sh` and `cd frontend && npm run typecheck && npm run build`. Verify issue and list acceptance before adding other operations.

## Phase 4 — User Story 2 · Verify a credential

**Independent test.** A real local bearer credential sees only its own metadata, and scope checks recognize only granted permissions. Covers FR-002, FR-003, FR-004, FR-008 and SC-002.

- [X] T016 [US2] Implement `authenticate_credential`, `require_scope` and self-inspection in `apps/integrations/application/credential_auth.py`; bind admission and verifier functions in `apps/integrations/bootstrap.py`. **Prerequisites** T005–T007 and the Phase 3 checkpoint. **Done when** malformed input takes no credential lookup, well-formed input uses one indexed credential query, inactive credentials fail and successful scope comes only from the verified row. Check source budget before lookup and verified budgets before success.
- [X] T017 [US2] Add the self-inspection handler in `apps/integrations/api/credentials.py`, and its URL and transport helpers in `apps/integrations/api/urls.py` and `apps/integrations/api/transport.py`. **Prerequisite** T016. **Done when** bearer input is accepted only on this external route, mixed auth and explicit workspace override are rejected, and the response always uses the safe metadata and specified protections.
- [X] T018 [US2] Add `apps/integrations/tests/test_credential_auth.py` for real local self-inspection, invalid/expired inputs, cross-workspace isolation, scope checks, query bounds and admission outages. **Prerequisite** T017. **Done when** each supported grant and the uniform failure matrix passes, and safe response headers/metadata appear without secrets. Confirm the existing settings browser route still rejects bearer authorization.

**Blocking checkpoint.** Complete T016–T018 and run `bash scripts/verify-backend.sh` for SC-002.

## Phase 5 — User Story 3 · Rotate or revoke a credential

**Independent test.** The old credential fails immediately after rotation, the one successor works with unchanged scope until revoked, and failures leave no partial state. Covers FR-001, FR-003, FR-005, FR-006, FR-007, FR-008 and SC-003.

- [X] T019 [US3] Add `rotate_credential` in `apps/integrations/application/credentials.py`. **Prerequisites** T011 and the Phase 4 checkpoint. **Done when** an exact retry precedes target state checks, fresh rotation revokes the old credential and inserts the new same-scope credential and journal row atomically, and wrong-workspace or inactive targets match the contract.
- [X] T020 [US3] Add `revoke_credential` in `apps/integrations/application/credentials.py`. **Prerequisite** T019. **Done when** it uses the independent admission group, appends one history row on an active target, and takes no further action when called again or when targeting an expired or rotated predecessor.
- [X] T021 [US3] Publish rotation and revocation routes in `apps/integrations/api/credentials.py` and `apps/integrations/api/urls.py`. **Prerequisite** T020. **Done when** the routes follow the same owner/scope and CSRF rules as issuance, including exact replay, conflict and no-store responses.
- [X] T022 [P] [US3] Add race and rollback coverage in `apps/integrations/tests/test_credential_concurrency.py`. **Prerequisite** T021. **Done when** separate PostgreSQL connections prove one issue for the same key, one successor for competing rotations, no successor when revoke wins first, old-target no-op when rotate wins first, and no history or committed partial state after a forced journal failure. Verify authority revalidation and use bounded coordination.
- [X] T023 [P] [US3] Add safe lifecycle HTTP tests to `apps/integrations/tests/test_credential_lifecycle.py`. **Prerequisite** T021. **Done when** tests verify old and revoked bearer denial, same-scope successor success, replay after later revocation, cross-workspace indistinguishability and sanitized failures. Assert the lifecycle entries carry attribution and Integration delivery events remain unchanged.
- [X] T024 [P] [US3] Add rotate and revoke confirmations and recovery in `frontend/src/workspaces/WorkspaceCredentials.tsx`, `frontend/src/workspaces/credentialApi.ts` and `frontend/src/i18n/messages.ts`. **Prerequisites** T014 and T021. **Done when** the UI describes immediate invalidation, refreshes on state conflict, and handles successful rotation, metadata-only replay and revocation per the [browser contract](contracts/browser-ui.md).
- [X] T025 [US3] Exercise issue, list, rotate, revoke and one-time disclosure in `frontend/tests/workspace-credentials.spec.ts`. **Prerequisite** T024. **Done when** English and Arabic tests pass for the complete workflow, lost-response retry, keyboard operation, hidden-page/authority cleanup, and ignored late success responses.

**Blocking checkpoint.** Complete T019–T025 and run `bash scripts/verify-backend.sh` and `cd frontend && npm run test:e2e`. Require SC-001 and SC-003 to pass.

## Phase 6 — Compatibility, privacy and evidence

**Independent test.** Synthetic secrets never survive disclosure in a persistent application surface, and upgrade preserves existing data. Verify SC-004 and SC-005.

- [X] T026 [P] Add the upgrade scenario in `tests/test_migration_upgrade.py`. **Prerequisites** T004 and the Phase 5 checkpoint. **Done when** seeded workspace, membership and event values survive upgrading Integrations, credential and journal tables start empty, and the existing cleanup restores the latest schema.
- [X] T027 [P] Verify non-disclosure across HTTP, persisted records and logs in `apps/integrations/tests/test_credential_privacy.py`. **Prerequisites** T021 and the Phase 5 checkpoint. **Done when** fixture secrets are absent from captured logs, errors, list/self, durable retry storage and journal rows, and the digest is absent from all response paths. Validate trusted-source handling and Redis outage denial before side effects.
- [X] T028 Run all [quickstart](quickstart.md) commands and record evidence in `docs/project-status.md`. **Prerequisites** T026 and T027. **Done when** SC-001 through SC-005 have local evidence, including the private proxy probe and locked dependency audit. Keep secrets out of the evidence.

## Dependencies and implementation strategy

- T002 and T003 can run in parallel. T005–T008 can run in parallel after T004. Complete the foundation checkpoint before issuing keys.
- T013–T015 can run in parallel after the issue/list HTTP contract is wired. The first increment lets an owner issue and list a scoped credential.
- T016–T018 add real bearer verification independently of business endpoint authorization. After T021, T022–T024 can run in parallel, then T025 verifies the full dashboard flow.
- T026 and T027 can run in parallel after the lifecycle checkpoint. T028 closes the feature only after all stories and both final checks pass.
