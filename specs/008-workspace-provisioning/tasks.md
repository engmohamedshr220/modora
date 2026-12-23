# Tasks: Create One Owned Workspace with Safe Retries

**Feature** P1.04 · **Branch** `008-workspace-provisioning` · [Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [Quickstart](quickstart.md)

## Format and execution

Start each task after the listed prerequisites. [P] identifies tasks in different files that can start together after their prerequisites pass. Paths are repository-relative. Tests are required by the repository. See the [browser API](contracts/browser-api.md), [UI](contracts/browser-ui.md) and [event](contracts/workspace-created-event.md) contracts.

## Phase 1 — Setup

- [X] T001 Create `apps/workspaces/__init__.py`, `apps/workspaces/apps.py`, `apps/workspaces/migrations/__init__.py`, `apps/workspaces/infrastructure/__init__.py`, `apps/workspaces/tests/__init__.py`, `apps/integrations/__init__.py`, `apps/integrations/apps.py` and `apps/integrations/migrations/__init__.py`. Register both apps in `modora/settings.py`. Check that Django imports both app configs and discovers the workspace test package.
- [X] T002 After T001, add `apps.workspaces.tests` to the explicit suite in `scripts/verify-backend.sh`. Create `apps/workspaces/tests/test_setup.py` with an app registration smoke check. Verify the suite is collected by the existing CI backend gate and the existing test labels remain listed.

**Blocking checkpoint A — T001–T002.** Run `bash scripts/verify-backend.sh`. The workspace smoke test, migration checks and existing identity suite must pass.

## Phase 2 — Foundational prerequisites

- [X] T003 [P] After A, add `current_account_id(token)` and transaction-only `locked_account_id(token)` in `apps/identity/application/sessions.py` per [plan](plan.md#transaction-and-locking). Use existing live checks and credential lock, return the platform account UUID, and preserve existing session payloads and deadlines. Extend `apps/identity/tests/test_session_lifecycle.py` to check the account ID, read-only deadlines and denial at both expiry boundaries and after revocation.
- [X] T004 [P] After A, define `Workspace`, `Membership` and `ProvisioningReceipt` in `apps/workspaces/models.py` and `apps/workspaces/migrations/0001_initial.py` per [data model](data-model.md). Use a named unique owner constraint for conflict handling and the prescribed foreign key and cardinality constraints. Verify no backfill for existing accounts and successful fresh and repeat migrations.
- [X] T005 [P] After A, implement NFC trim, name/locale validation and initial defaults in `apps/workspaces/domain/__init__.py` and `apps/workspaces/domain/provisioning.py`. Add `apps/workspaces/tests/test_provisioning_policy.py` to check Arabic and NFC-equivalent names, 120/121-code-point bounds, rejected Cc/Cs and bidi marks, and unsupported locales.
- [X] T006 After T004, create the event table in `apps/integrations/models.py` and `apps/integrations/migrations/0001_initial.py`. Add `apps/integrations/application/__init__.py` and `apps/integrations/application/events.py` with `record_workspace_created` per [event contract](contracts/workspace-created-event.md). Require an active transaction and use the supplied workspace and membership IDs. Add `apps/workspaces/tests/test_workspace_created_event.py` to check the transaction requirement, the emitted envelope and the unique event constraint. Verify migrations run in dependency order.
- [X] T007 After A, define the admission and transient locking interfaces and application error/result types in `apps/workspaces/application/__init__.py` and `apps/workspaces/application/ports.py`. Use admission outcomes with retry seconds and the nonblocking lock outcome in the [plan](plan.md#transaction-and-locking). Check that these types import no Redis, Django or HTTP code.
- [X] T008 [P] After T007, add the PostgreSQL lock and two-second transaction-local lock timeout in `apps/workspaces/infrastructure/locks.py`. Use the documented signed 64-bit digest and bound SQL parameter. Add `apps/workspaces/tests/test_provisioning_locks.py` to check with independent transactions that a matching key gets immediate contention and the lock releases on rollback.
- [X] T009 [P] After T007, extract the existing fixed-window script to `modora/redis_admission.py` and update its import in `apps/identity/infrastructure/rate_limits.py). Add `apps/workspaces/infrastructure/rate_limits.py` and settings in `modora/settings.py` for 10/account and 60/trusted-source per 60 seconds, with a separate namespace and bounded Redis timeouts. Add `apps/workspaces/tests/test_provisioning_rate_limits.py` to verify independent clients share windows, exhaustion reports retry time and Redis failure surfaces a dependency error. Existing identity limits must still pass.

**Blocking checkpoint B — T003–T009.** Run `bash scripts/verify-backend.sh`. Fresh and upgrade migrations, session regressions, name validation and shared Redis checks must pass.

## Phase 3 — User Story 1: Create my workspace (P1)

**Independent test.** Sign in as an eligible account, create a workspace and reopen it. Verify one workspace and active owner membership, with unrelated membership preserved (SC-001).

- [X] T010 [US1] After B, add the owner-only indexed read in `apps/workspaces/application/provisioning.py`. Resolve the account with T003, scope by `owner_id` and map the current workspace to the summary or `None`. Verify an account with only unrelated membership receives no workspace.
- [X] T011 [US1] After T010, add the create use case in `apps/workspaces/application/provisioning.py` and configure dependencies in `apps/workspaces/bootstrap.py`. Follow [transaction order](plan.md#transaction-and-locking), with admission, key and credential locking, receipt precedence, named unique-owner recovery, event and receipt inserts before commit. Verify a second valid request cannot replace, rename or duplicate the winner.
- [X] T012 [P] [US1] After T011, add checks in `apps/workspaces/tests/test_provisioning.py` for initial settings, one owner membership, owner-only lookup, unrelated membership retention, matching names across accounts, and the single event envelope. Assert the read creates no records.
- [X] T013 [P] [US1] After T011, implement workspace response metadata, localized problems and CSRF failure routing in `apps/workspaces/api/__init__.py`, `apps/workspaces/api/transport.py` and `apps/identity/api/session_transport.py`. Reuse current origin checks and trusted source handling. Verify no-store, Vary and request ID on responses from both new paths and preserve existing identity error shapes.
- [X] T014 [US1] After T013, implement requests and responses in `apps/workspaces/api/serializers.py`, `apps/workspaces/api/views.py`, `apps/workspaces/api/urls.py` and `modora/urls.py`. Use `modora_session`, enforced Django CSRF on POST, strict bounded JSON and application outcomes. Check a valid session sees an empty GET, a 201 on POST and the saved summary on GET.
- [X] T015 [P] [US1] After T014, proxy `/v1/workspaces` in `frontend/vite.config.ts` through the existing local Django target. Verify both contract paths forward to Django and avoid the SPA fallback.
- [X] T016 [P] [US1] After T014, add exact workspace API locations to `deploy/staging/nginx.conf` using the existing private reviewer boundary, trusted source rewrite and forwarding-header stripping. Extend `tests/test_staging_contract.py` to assert these proxy protections. Verify existing identity and SPA routing still pass.
- [X] T017 [P] [US1] After T014, implement same-origin reads and creates in `frontend/src/workspaces/api.ts`. Reuse CSRF acquisition through an exported helper in `frontend/src/session/api.ts`. Return typed success, stable problem codes and retry seconds. Check requests send the supplied key unchanged and mark private reads as no-store.
- [X] T018 [US1] After T015 and T017, add `frontend/src/workspaces/WorkspacePage.tsx` and wire its link and route in `frontend/src/session/AccountPage.tsx` and `frontend/src/App.tsx`. Add localized labels, errors and titles in `frontend/src/i18n/messages.ts` and `frontend/src/i18n/document.ts`. Implement authorized loading, form, validation and summary per the [UI contract](contracts/browser-ui.md#entry-and-private-rendering). Check keyboard access and layout at 320 pixels in each direction.
- [X] T019 [US1] After T018, add bilingual create and reopen fixtures at 320 and 1280 pixels in `frontend/tests/workspace-provisioning.spec.ts`. Verify required-field feedback, focus, summary and the submitted default locale.

**Blocking checkpoint C — T010–T019.** Run `bash scripts/verify-backend.sh` and `npm --prefix frontend run test:e2e -- workspace-provisioning.spec.ts` after [browser setup](quickstart.md#browser-fixtures). SC-001 must pass in the applicable suites.

## Phase 4 — User Story 2: Recover from duplicate or interrupted submissions (P2)

**Independent test.** Race two authenticated tabs. Exact retry and reopening recover the same workspace with one owner membership, event and receipt (SC-002, SC-004, SC-005).

- [X] T020 [P] [US2] After C, add PostgreSQL tests in `apps/workspaces/tests/test_provisioning_concurrency.py` with barriers and independent connections. Verify same-key 409 in progress then original 201, different keys yielding one winner, rollback after event insertion leaving zero rows, and recovery from the named unique owner constraint. Check one row of each expected kind after success.
- [X] T021 [P] [US2] After C, add HTTP cases in `apps/workspaces/tests/test_provisioning_contract.py`. Check 201 replay with a different request ID or interface language, changed normalized input returning 409, fresh-key ownership conflict, malformed and oversized bodies, localized field errors, 429 retry metadata and Redis outage 503 with zero writes and available owner read. Assert errors do not echo inputs.
- [X] T022 [P] [US2] After C, implement frozen retry commands, cooldown, distinct-attempt recovery and protection from obsolete results in `frontend/src/workspaces/WorkspacePage.tsx` per the [UI retry contract](contracts/browser-ui.md#submission-and-retry). Check toggling language retains the original payload and key, and a scoped reload recovers an existing workspace.
- [X] T023 [US2] After T022, extend `frontend/tests/workspace-provisioning.spec.ts` for response loss, exact retry, language switch during submission, rate-limit wait, ownership conflict and reload. Assert the request stays frozen and already owning accounts do not see a new create form.

**Blocking checkpoint D — T020–T023.** Run `bash scripts/verify-backend.sh` and `npm --prefix frontend run test:e2e -- workspace-provisioning.spec.ts`. SC-002, SC-004 and SC-005 must pass in the applicable suites.

## Phase 5 — User Story 3: Keep workspace setup private (P3)

**Independent test.** Exercise absent, expired, revoked and cross-account access from browser and API entry points. Verify zero foreign records disclosed and zero unauthorized writes (SC-003).

- [X] T024 [P] [US3] After D, add enforced-CSRF, session and account scope tests in `apps/workspaces/tests/test_provisioning_privacy.py`. Cover missing, expired, revoked or ineligible sessions, wrong host/origin, missing CSRF, supplied Authorization or workspace header, and two accounts using the same retry key. Verify only the current account's record is available and operations do not extend the session.
- [X] T025 [P] [US3] After D, add both orders of revocation and password reset racing provisioning in `apps/workspaces/tests/test_provisioning_concurrency.py` using T020's connection setup. Verify revocation or reset first denies the write with 401. If creation commits first, subsequent use of the revoked session must fail.
- [X] T026 [P] [US3] After D, complete page-hide, focus, back-forward cache, expiry and authentication loss in `frontend/src/workspaces/WorkspacePage.tsx` per the [private rendering contract](contracts/browser-ui.md#entry-and-private-rendering). Verify private information stays hidden during revalidation, stale async results are ignored and pending data clears on 401.
- [X] T027 [US3] After T026, extend `frontend/tests/workspace-provisioning.spec.ts` for unauthenticated deep links, pending responses during revalidation and account switch. Verify localized errors, no account-specific data in browser storage and sign-in redirect using history replacement.

**Blocking checkpoint E — T024–T027.** Run `bash scripts/verify-backend.sh` and `npm --prefix frontend run test:e2e -- workspace-provisioning.spec.ts`. SC-003 must pass, including the PostgreSQL races and browser privacy cases.

## Phase 6 — Integration and local evidence

- [X] T028 [P] After E, add `frontend/scripts/workspace-live.mjs` and connect a `--workspace` mode in `frontend/scripts/registration-live.mjs` and `scripts/verify-registration-local.py`. Reuse two verified fixture accounts, exercise the [live walkthrough](quickstart.md#live-browser-against-an-owned-stack) and sign out at the end. Check two workspaces, two active owner memberships, two events, two receipts, the existing six identity accounts and zero remaining sessions in the owned project. Emit counts and acceptance outcomes only.
- [X] T029 [P] After E, extend `scripts/verify-staging-local.py` to check both workspace API paths require reviewer credentials. With reviewer access, GET without a platform session must return the Django 401 problem and POST without CSRF must return the Django 403 problem. Verify request IDs, no-store, and the existing staging checks.
- [X] T030 After T028–T029, run the full [quickstart](quickstart.md), including the private local staging harness, and record dated local evidence for SC-001–SC-005 in `docs/project-status.md`. Verify the evidence names the isolated environment and indicates any unrun gate. Keep hosted evidence separate.

**Final checkpoint — T030.** Run both disposable live harnesses, the PostgreSQL/Redis gate, the full frontend gate and pre-commit per the quickstart. P1.04 local verification requires evidence for SC-001–SC-005. Hosted P0.04 acceptance and the authorized staging rehearsal remain release prerequisites.

## Dependencies & Execution Order

| Work | Blocking dependencies |
| --- | --- |
| Setup | T001 → T002 → A |
| Foundation | A → T003/T004/T005/T007 · T004 → T006 · T007 → T008/T009 · B after all foundation tasks |
| US1 | B → T010 → T011 · T011 → T012/T013 · T013 → T014 → T015/T016/T017 · T015 + T017 → T018 → T019 · C after T010–T019 |
| US2 | C → T020/T021/T022 · T022 → T023 · D after T020–T023 |
| US3 | D → T024/T025/T026 · T026 → T027 · E after T024–T027 |
| Integration | E → T028/T029 → T030 |

Vite routing, staging routing and the browser client can proceed together after T014. Contention tests, HTTP retry checks and browser retry behavior can proceed together after C. Privacy contract tests, database race tests and browser lifecycle work can proceed together after D.

## Implementation Strategy

US1 is the first end-to-end checkpoint. Its protected API already enforces ownership and durable retries. US2 proves contention and lost-response outcomes. US3 completes access-control acceptance. Release P1.04 after all three stories and the applicable delivery gates pass.
