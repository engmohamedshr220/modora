# Tasks — P1.03 Recover Account Access

**Input** [Specification](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [browser contract](contracts/browser-api.md), [OpenAPI](contracts/account-recovery.openapi.yaml) and [quickstart](quickstart.md)

**Execution** Work in task ID order. Each phase's checkpoint blocks the next phase. Tasks marked `[P]` use different files and can run concurrently after their listed prerequisites. All outcomes remain required for local acceptance.

## Phase 1 — Setup

- [X] T001 Verify implementation inputs and the local execution paths in `specs/007-account-recovery/quickstart.md`, `scripts/verify-backend.sh`, `scripts/verify-registration-local.py` and `frontend/package.json`.
  - **After** Planning handoff.
  - **Check** `.specify/scripts/bash/check-prerequisites.sh --json --require-tasks` returns this feature directory. Run `docker info --format '{{.ServerVersion}}'`, `node --version` and `npm --version` against the approved local toolchain. Check that the migration after `0002_platformsession` is the one specified in the data model.

## Phase 2 — Foundation

- [X] T002 [P] Define `PLATFORM_RECOVERY_LIMITS`, the isolated Redis namespace and `PLATFORM_RECOVERY_REPORT_TO` in `modora/settings.py` and `.env.example`.
  - **After** T001.
  - **Check** Values match the research admission table, with an empty default support address. Existing registration and sign-in settings retain their behavior.
- [X] T003 [P] Add the synthetic `PLATFORM_RECOVERY_REPORT_TO` value for both web and worker in `compose.registration.yaml`.
  - **After** T001.
  - **Check** The existing local overlay gives both services `support@modora.test` with no extra service or listener.
- [X] T004 [P] Add pure expiry, code grammar and retry rules in `apps/identity/domain/recovery_policy.py`.
  - **After** T001.
  - **Check** Code grammar accepts `r_` plus 24 URL-safe characters only. Expiry rejects at equality. Delivery stops at three claims or when the next retry reaches its deadline, using the documented lease and delays.
- [X] T005 [P] Add `PasswordRecoveryChallenge` in `apps/identity/models.py`.
  - **After** T001.
  - **Check** Fields, constraints and indexes match the data model. One unconsumed slot is allowed per account, and consumed rows can coexist with a new slot.
- [X] T006 Generate the additive migration at `apps/identity/migrations/0003_passwordrecoverychallenge.py` and extend compatibility coverage in `tests/test_migration_upgrade.py`.
  - **After** T005.
  - **Check** Migration from `0002_platformsession` preserves accounts, credentials, live sessions and pending registration challenges. A fresh migrated database has the planned constraints and a second migration run has no work.
- [X] T007 Reuse the atomic Redis admission operation for recovery in `apps/identity/infrastructure/rate_limits.py`.
  - **After** T002.
  - **Check** Recovery send and complete use the exact shared budgets, fixed windows and namespace in the research. Request and resend share all send counters, denial reports the largest relevant retry interval, and Redis loss maps to `DependencyUnavailable` without local fallback.
- [X] T008 [P] Define recovery's application errors and mail interface in `apps/identity/application/ports.py`.
  - **After** T001.
  - **Check** Add the three errors in the plan and localized code/notice methods to a recovery mail port. The notice method accepts recipient, locale and reset time without a password or code. Existing registration port signatures remain compatible.
- [X] T009 [P] Share the guarded browser parsing and response envelope in `apps/identity/api/session_transport.py` and `apps/identity/api/session_views.py`.
  - **After** T001.
  - **Check** The recovery prefix gets the request ID, no-store, Vary and CSRF failure mapping. Extract the existing method, origin and body helpers to the transport module, preserving session response behavior and the distinct registration endpoint behavior.
- [X] T010 Verify the foundation against `scripts/verify-backend.sh` and `tests/test_migration_upgrade.py`.
  - **After** T003, T004, T006, T007, T008 and T009.
  - **Check** Run `bash scripts/verify-backend.sh`. Confirm fresh and upgrade migrations, drift check and registration/session regression suites pass. This checkpoint blocks US1.

## Phase 3 — User Story 1, Reset a Forgotten Password (P1)

**Independent test** Request a code from sign-in, receive it in the verified inbox, reset using a distinct matching password, and sign in to the existing account with that password. Do the browser check in both languages. Covers FR-001 through FR-003, FR-005 through FR-011 and SC-001.

- [X] T011 [P] [US1] Write request and completion browser-contract tests in `apps/identity/tests/test_account_recovery_contract.py`.
  - **After** T010.
  - **Check** Cover 202/200 shapes, problem headers, no session cookie, CSRF/origin, duplicate/extra fields, query strings, 8,192-byte limit, method and media type errors, and both locales. Existing CSRF bootstrap is used.
- [X] T012 [P] [US1] Write reset behavior tests in `apps/identity/tests/test_account_recovery.py`.
  - **After** T010.
  - **Check** Cover canonical lookup, registered mailbox, exact expiry, cross-purpose codes, password confirmation, registration policy, NFC, significant whitespace, current-password rejection, successful reset, session revocation and one durable notice. Write the tests before implementing their paths.
- [X] T013 [P] [US1] Write request-to-reset UI fixtures in `frontend/tests/account-recovery.spec.ts`.
  - **After** T010.
  - **Check** Model existing CSRF bootstrap, generic acknowledgment, password errors, an English and Arabic keyboard flow and normal sign-in handoff. Verify a language switch preserves the current step and email without raising a request.
- [X] T014 [US1] Implement `RecoveryService.issue` in `apps/identity/application/recovery.py`.
  - **After** T011 and T012.
  - **Check** Capture the first account/credential snapshot, enforce shared admission, prepare the purpose-bound code and recheck the snapshot under the credential lock. Create or replace exactly one pending generation for an eligible unchanged account. Ineligible or stale snapshots leave current records intact. Expiry starts at write acceptance after locking. Browser calls perform zero broker or SMTP operations.
- [X] T015 [US1] Implement reset validation and replacement hash preparation in `apps/identity/application/recovery.py`.
  - **After** T014.
  - **Check** Enforce complete admission before proof/password work, use the documented code context, apply NFC and the existing password policy for the verified recipient, check confirmation and current-password reuse without upgrading the stored hash, and keep expensive work outside the transaction.
- [X] T016 [US1] Commit reset and notice state together in `apps/identity/application/recovery.py`.
  - **After** T015.
  - **Check** Lock credential before challenge, recheck exact proof generation, eligibility, password snapshot and deadline, and let invalid proof take priority over password errors. Update the password, invoke scoped revocation, clear/consume code and schedule the notice in the reset locale as one outcome. A repeat cannot give a second success or notice.
- [X] T017 [P] [US1] Implement localized mail methods in `apps/identity/infrastructure/mail.py`.
  - **After** T012.
  - **Check** Code mail shows the code and deadline guidance only. Reset notice has the reset time in UTC and reporting guidance with the configured `Reply-To`, and contains zero codes or passwords. Use the existing SMTP backend and redacted unavailable error.
- [X] T018 [US1] Implement short claim and result transactions in `apps/identity/application/recovery_delivery.py`.
  - **After** T016 and T017.
  - **Check** Select code or notice by consumption state. Recheck eligibility and recipient for code delivery. Store and check generation/lease identity in claim and finish, honor the relevant deadline and attempt bound, and perform SMTP after the claim transaction.
- [X] T019 [US1] Implement the due-work and cleanup sweep in `apps/identity/application/recovery_delivery.py`.
  - **After** T018.
  - **Check** Select up to 100 due and 100 cleanup rows with indexed filters and stable ordering. Clear expired code ciphertext, remove rows at deadline plus one hour and publish generation UUIDs outside transactions. Recover abandoned leases and publish failures on a later sweep.
- [X] T020 [US1] Bind recovery services and scheduling in `apps/identity/bootstrap.py`, `apps/identity/infrastructure/queue.py`, `apps/identity/tasks.py` and `modora/settings.py`.
  - **After** T007, T016, T017 and T019.
  - **Check** Use configured registration key and mail prerequisites, an independently validated support address, recovery Redis and existing `SessionService.revoke_account`. Schedule `identity.sweep_recovery` every 15 seconds with expiry 14 seconds. Publish `identity.deliver_recovery` with generation only and a 60-second task expiry. Require no new worker or scheduler.
- [X] T021 [US1] Implement request and complete routes in `apps/identity/api/serializers.py`, `apps/identity/api/recovery_views.py`, `apps/identity/api/session_transport.py` and `apps/identity/api/urls.py`.
  - **After** T009, T011 and T020.
  - **Check** Match the browser contract and OpenAPI, enforce exact fields and the common browser guard, preserve password whitespace, map application errors without echoes, and apply the monotonic 150 ms floor to admitted 202 responses outside transactions. T011 and T012 pass.
- [X] T022 [P] [US1] Add localized request, reset and success copy in `frontend/src/i18n/messages.ts`.
  - **After** T013.
  - **Check** Both locales have the sign-in link, generic request message, password-policy and confirmation guidance, temporary failure, and sign-in action. English and Arabic keys match at typecheck.
- [X] T023 [P] [US1] Add typed CSRF-backed recovery request and completion calls in `frontend/src/recovery/api.ts`.
  - **After** T013.
  - **Check** Calls use the documented paths, exact JSON fields and locale, parse only the expected success or problem shape, and return codes and retry seconds to the UI without logging payloads.
- [X] T024 [US1] Build the email, reset and confirmation steps in `frontend/src/recovery/RecoveryPage.tsx`.
  - **After** T021, T022 and T023.
  - **Check** Keep inputs in memory, prevent duplicate submissions, support focus/status announcements, name the password fields and allow paste/password managers. Preserve step and email on language switch, and clear secrets on success. No submit automatically signs in.
- [X] T025 [US1] Add the recovery page and **Forgot password?** link in `frontend/src/App.tsx` and `frontend/src/session/SignInPage.tsx`.
  - **After** T024.
  - **Check** `/recover-account` works when opened directly and from sign-in in both directions, and success links back to normal sign-in. T013 passes.
- [X] T026 [US1] Run the backend and browser checks in `specs/007-account-recovery/quickstart.md` for the first increment.
  - **After** T025.
  - **Check** Run `bash scripts/verify-backend.sh` and `(cd frontend && npm run typecheck && npm run test:e2e -- account-recovery.spec.ts)`. Verify T011–T013 all pass and an accepted reset requires an ordinary new sign-in. This checkpoint blocks US2.

## Phase 4 — User Story 2, Recover From a Missing or Unusable Code (P1)

**Independent test** Expire a code, correct a mistyped address or request a replacement, and complete with the current code. Simulate delivery interruption and verify old deadlines and currentness rules. Covers FR-001, FR-003, FR-004, FR-007, FR-009 and SC-002.

- [X] T027 [P] [US2] Add resend, corrected-address and failure-contract cases in `apps/identity/tests/test_account_recovery_contract.py`.
  - **After** T026.
  - **Check** Cover identical request/resend acknowledgement, shared cooldown with safe retry, old code before and after accepted replacement, exact expiry, and preservation of the prior challenge on a failed replacement transaction.
- [X] T028 [P] [US2] Add mail fault and cleanup tests in `apps/identity/tests/test_account_recovery_delivery.py`.
  - **After** T026.
  - **Check** Cover lost publication, expired leases, rollback, transient SMTP failure, terminal deadline and 100-row limits. Verify a stale worker cannot finish a replacement or overwrite notice state, a late code cannot restore authority, and a delayed notice cannot undo a reset.
- [X] T029 [P] [US2] Add recovery retry and edit fixtures in `frontend/tests/account-recovery.spec.ts`.
  - **After** T026.
  - **Check** Cover resend at cooldown expiry, server `Retry-After`, failed responses that preserve the step, editing the email and clearing secrets, and stale completion results after editing or navigation.
- [X] T030 [US2] Expose the resend operation through the existing issue use case in `apps/identity/api/recovery_views.py` and `apps/identity/api/urls.py`.
  - **After** T027.
  - **Check** Use the same admitted response timing, rate budget, guard and status as request. A throttled or failed replacement leaves the old code valid to its original deadline. T027 passes.
- [X] T031 [US2] Add resend, edit-address, cooldown and retry controls in `frontend/src/recovery/api.ts`, `frontend/src/recovery/RecoveryPage.tsx` and `frontend/src/i18n/messages.ts`.
  - **After** T029 and T030.
  - **Check** Keep a 60-second client countdown after acceptance and prefer the server retry interval after 429. Maintain the step on retryable failures, clear credentials and cancel or ignore stale responses when editing, and allow correction and eligible resend in both locales. T029 passes.
- [X] T032 [US2] Execute the replacement and interruption checks in `specs/007-account-recovery/quickstart.md`.
  - **After** T028 and T031.
  - **Check** Run `bash scripts/verify-backend.sh` and `(cd frontend && npm run test:e2e -- account-recovery.spec.ts)`. T027–T029 pass, including delivery retention and an expired code followed by a usable replacement. This checkpoint blocks US3.

## Phase 5 — User Story 3, Protect Accounts During and After Recovery (P1)

**Independent test** Use two signed-in browsers for A, one for B and a signed-out reset browser. Verify a request revokes nothing. After reset, both A sessions fail, B works, and A's verified inbox receives the notice. Covers FR-002, FR-006 through FR-011 and SC-003 through SC-005.

- [X] T033 [P] [US3] Add deterministic PostgreSQL races and rollback tests in `apps/identity/tests/test_account_recovery_concurrency.py`.
  - **After** T032.
  - **Check** Use `TransactionTestCase`, separate connections and barriers for duplicate reset, replacement-first, stale issuance that resumes after reset, and both reset/sign-in orderings. Inject a notice-state write failure and verify the credential, code and sessions roll back together. Exercise unrelated-account session preservation.
- [X] T034 [P] [US3] Add shared admission tests in `apps/identity/tests/test_account_recovery_limits.py`.
  - **After** T032.
  - **Check** Use two Redis clients and ephemeral key namespaces. Check source, canonical address, cooldown and global ceilings, independent complete limits, outage behavior and isolation from registration/sign-in counters. Confirm a limited recovery leaves normal sign-in available.
- [X] T035 [P] [US3] Add four-state privacy and redaction tests in `apps/identity/tests/test_account_recovery_privacy.py`.
  - **After** T032.
  - **Check** Compare accepted and retry responses in both languages. Use an injectable/mock monotonic clock and sleeper to compare normal admitted timings, and fail the fixture if browser work invokes broker or SMTP. Confirm no code, password or private address is echoed or logged, direct workspace credentials fail, and only active verified addresses get delivery work.
- [X] T036 [P] [US3] Add the live three-session recovery check in `frontend/scripts/recovery-live.mjs`.
  - **After** T032.
  - **Check** With reused synthetic accounts, verify both A sessions remain active until reset, then fail at their next authority check. B stays live, the reset browser has no new authority, and the notice matches the reset locale. Sign out all remaining sessions. Print only summary outcomes.
- [X] T037 [US3] Run the account protection suites via `scripts/verify-backend.sh`.
  - **After** T033, T034 and T035.
  - **Check** `bash scripts/verify-backend.sh` passes with no skipped PostgreSQL or Redis recovery cases. The suite verifies one durable notice per commit, independent account/registration records and zero old-credential sessions after reset. This checkpoint blocks final acceptance.

## Phase 6 — Cross-Cutting Verification and Delivery Evidence

- [X] T038 Extend `frontend/scripts/recovery-live.mjs`, `frontend/scripts/registration-live.mjs` and `scripts/verify-registration-local.py` with the full `--recovery` walkthrough.
  - **After** T036 and T037.
  - **Check** Reuse the registration locale/viewport accounts, classify Mailpit messages by recipient and type, verify four language/viewport flows and one replacement, then execute the cross-account test. Use the planned timeouts and preserve existing registration and `--sessions` runs, disposal ownership and six-account/zero-session assertions.
- [X] T039 [P] Extend the owned staging probe in `scripts/verify-staging-local.py`.
  - **After** T037.
  - **Check** An anonymous reviewer is challenged for the page and API. A locally authorized reviewer can access the recovery page and existing CSRF bootstrap, and a recovery POST without CSRF returns 403. The staging proxy publishes no backend listener and retains its existing probe checks.
- [X] T040 Document recovery limits, Beat cadence, configuration and verification in `docs/development.md`.
  - **After** T038 and T039.
  - **Check** Document `PLATFORM_RECOVERY_REPORT_TO`, `--recovery`, `--sessions` and the staging diagnostic. Match the quickstart and distinguish the synthetic reply inbox from the support mailbox required for hosted delivery.
- [X] T041 Run full acceptance and record evidence in `docs/project-status.md`.
  - **After** T040.
  - **Check** Run the backend gate, all frontend gates, both live harness commands, `python3 scripts/verify-staging-local.py` and `pre-commit run --all-files` as listed in the quickstart. Record commands, environment, date, revision and results for SC-001–SC-005. Keep hosted P0.04 and the authorized rehearsal recorded as open until verified.

## Dependencies and Parallel Work

| Phase | Blocking task | Independent work examples |
| --- | --- | --- |
| Foundation | T001 | T002, T003, T004, T005, T008 and T009 use different files. T006 waits for T005 and T007 waits for T002. |
| US1 | T010 | T011–T013 can be written concurrently. T017 can run alongside the reset use case after T012. T022 and T023 can be drafted concurrently after T013. |
| US2 | T026 | T027–T029 use different test files. T031 waits for the resend endpoint and its browser cases. |
| US3 | T032 | T033–T036 use independent files and can be prepared concurrently. T037 gates final acceptance. |
| Final | T037 | T038 and T039 can run concurrently once T036 is complete. T040 and T041 follow both. |

## Implementation Strategy

1. Deliver T001–T026 for the initial request-to-reset flow. Shared admission, account revocation and durable notification are part of this increment.
2. Deliver T027–T037 to finish resend, failure handling and the account protection checks.
3. Finish T038–T041 for the complete local acceptance record. Hosted acceptance and staging are separate delivery gates.
