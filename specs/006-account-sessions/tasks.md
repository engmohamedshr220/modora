# Tasks — P1.02 Account Sessions

**Input** [Spec](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [browser/API contract](contracts/sessions.md) and [quickstart](quickstart.md).

Use the task IDs in order. A task's **After** line lists its immediate prerequisites. Phase checkpoints also apply. **Check** gives the result needed to close the task. For test-first tasks check that the new tests fail for the expected missing behavior, then rerun them after the paired implementation. A `[P]` task can share a phase with a sibling once their prerequisites are done and their files are distinct. The default is one implementing agent.

From the repository root, **backend gate** means `bash scripts/verify-backend.sh` with its invocation-owned PostgreSQL and Redis. From `frontend/`, **browser gate** means `npm run test:e2e -- tests/session.spec.ts` after the quickstart dependency setup. Both suites are discovered by existing CI.

## Phase 1 — Setup

- [X] T001 Confirm current branch and read the scope, acceptance matrix and local-only prerequisites in `specs/006-account-sessions/quickstart.md` and `docs/project-status.md`.
  - **Check** Run `bash .specify/scripts/bash/check-prerequisites.sh --json --require-tasks --include-tasks`. Confirm it resolves `006-account-sessions`, and distinguish local P1.01 acceptance from the still-open hosted P0 delivery gate.
- [X] T002 Establish the registration regression baseline with `scripts/verify-backend.sh` and `frontend/tests/registration.spec.ts`.
  - **After** T001.
  - **Check** The backend gate and `npm run test:e2e -- tests/registration.spec.ts` from `frontend/` pass, or record the exact pre-existing failure before changing the affected code.

## Phase 2 — Foundational

- [X] T003 [P] Write domain tests in `apps/identity/tests/test_session_policy.py` for immediately before and exactly at both deadlines, and an idle refresh capped at absolute expiry.
  - **After** T002.
  - **Check** Tests define the expected 15-minute and 8-hour behavior and fail for the missing session policy before T005.
- [X] T004 [P] Add a P1.01-to-P1.02 PostgreSQL migration test in `tests/test_migration_upgrade.py` with a verified account, pending challenge, operational credential and Django session. Adjust the older P0 upgrade test's teardown to restore the latest identity migration.
  - **After** T002.
  - **Check** The new test expects all existing fields and hashes to survive and a repeated migration to have an empty plan. Both test cleanup paths target `0002_platformsession` once T006 is complete.
- [X] T005 Implement pure durations, strict expiry and capped inactivity deadlines in `apps/identity/domain/session_policy.py`.
  - **After** T003.
  - **Check** T003 passes with no Django, ORM, Redis or HTTP imports in the policy.
- [X] T006 Add `PlatformSession` to `apps/identity/models.py` and generate `apps/identity/migrations/0002_platformsession.py` from the data model.
  - **After** T004, T005.
  - **Check** The backend gate passes model drift, fresh migration and both upgrade tests. Verify the unique digest, indexed account and idle deadline, and ordering constraint. Existing account, challenge, user and Django session tables have no schema or data rewrite.
- [X] T007 Extract `locale_for`, trusted `source_address` and duplicate-key parsing into `apps/identity/api/transport.py`. Update `apps/identity/api/views.py` to import those helpers.
  - **After** T006.
  - **Check** Registration contract tests keep the same locales, source trust, rejection codes and no-store receipts. Existing Vite and Nginx identity prefixes need no route change.
- [X] T008 Wire the identity origin and `PLATFORM_SESSION_ALLOW_LOOPBACK_HTTP` through `compose.yaml`, `compose.staging.yaml` and `.env.example`.
  - **After** T007.
  - **Check** Base Compose defaults the flag to off. The env example and the existing private loopback staging profile opt in. Validate both with scoped Compose config checks and retain the existing listener and Basic Auth boundaries.
- [X] T009 Extend registration tests in `apps/identity/tests/test_contract.py` to assert completion creates zero `PlatformSession` rows and sets neither framework nor platform session cookies.
  - **After** T006.
  - **Check** The backend gate preserves successful registration and passes the new assertions.

**Checkpoint** PostgreSQL migration, pure session rules, and registration regression coverage are ready before a session endpoint is exposed.

## Phase 3 — User Story 1, Sign In to a Verified Account (P1, MVP)

**Independent test** Sign in with a previously verified account in Arabic and English, load the caller's account and reload. Wrong, unknown, pending and inactive credentials receive one generic failure.

- [X] T010 [P] [US1] Write login and passive-current tests using `Client(enforce_csrf_checks=True)` in `apps/identity/tests/test_session_contract.py` and configure isolated test settings in `tests/integration_settings.py` where required.
  - **After** T008, T009.
  - **Check** Assert 201, credential handling matching P1.01, fresh token issuance, 409 for an active incoming session, exact receipt fields, HTTPS cookie flags and CSRF rotation, no-store and request IDs, 401 with framework-only auth, and 403 for cross-site or missing CSRF. Cover wrong, pending, unknown, inactive and unusable credentials, 400/405/413/415, 429 with retry, 503 without session writes, and explicit HTTP loopback rejection outside the profile.
- [X] T011 [P] [US1] Extend `apps/identity/tests/test_rate_limits.py` with a Redis multiprocessing sign-in case using a unique prefix, and tests for independent source, address and global windows.
  - **After** T008, T009.
  - **Check** Assert the limits and TTL from the model, no keys containing raw address/source, no interference with registration counters, and fail-closed behavior on Redis loss.
- [X] T012 [P] [US1] Write sign-in, private account gate and error fixture cases in `frontend/tests/session.spec.ts`.
  - **After** T008, T009.
  - **Check** Assert hidden account content before authority, fixed sign-in route on 401, recoverable 503, localized generic login failure, keyboard submission, 320/1280 English/Arabic layout, and no credentials in storage.
- [X] T013 [US1] Add the minimal application interfaces for sign-in credential verification and opaque session tokens, and the transport-neutral session errors, in `apps/identity/application/ports.py`.
  - **After** T010, T011, T012.
  - **Check** Application code can depend on small credential, token and existing admission interfaces without importing concrete infrastructure.
- [X] T014 [P] [US1] Add sign-in credential verification in `apps/identity/infrastructure/credentials.py`. Canonicalize the email using the existing Django-backed check, apply NFC without trimming the password, and use the password verifier without a setter.
  - **After** T013.
  - **Check** The dummy hash is initialized uniformly on the admitted path and used once for each absent or ineligible credential. An existing valid P1.01 password verifies without a hash rewrite.
- [X] T015 [P] [US1] Add the random token and digest adapter in `apps/identity/infrastructure/session_tokens.py`.
  - **After** T013.
  - **Check** A fresh login uses a new 43-character token, storage uses the 64-character digest, and missing or malformed incoming values fail closed instead of being interpreted as session identifiers.
- [X] T016 [P] [US1] Add sign-in admission to `apps/identity/infrastructure/rate_limits.py` and configure its namespace and budgets in `modora/settings.py`.
  - **After** T013.
  - **Check** Reuse the existing atomic check/increment/TTL operation and match the three budgets in the data model. T011 passes.
- [X] T017 [US1] Add `sign_in` in `apps/identity/application/sessions.py`. Admit before credential lookup or verification, perform hashing before acquiring the credential lock, and recheck the credential association, active state and hash under the lock before insertion.
  - **After** T014, T015, T016.
  - **Check** A valid sign-in commits one account-scoped row with a fresh digest and fixed deadlines. Rejection and dependency failure commit zero rows. No Django auth session is created.
- [X] T018 [US1] Implement the read-only `current` result in `apps/identity/application/sessions.py` and connect it to the signed-in conflict check in `sign_in`.
  - **After** T017.
  - **Check** A single indexed digest lookup joins account and credential and applies both deadlines. An unknown/old token confers no authority and a live token produces an already-active result without creating another row.
- [X] T019 [US1] Bind the session application service to its adapters and Django time in `apps/identity/bootstrap.py`.
  - **After** T018.
  - **Check** Registration and delivery factories retain their behavior. Session routes can import the service factory without depending on models or adapters.
- [X] T020 [US1] Implement the JSON login/action serializers, common session HTTP guards, proof bootstrap and localized CSRF failure in `apps/identity/api/serializers.py`, `apps/identity/api/session_views.py` and `modora/settings.py`.
  - **After** T019.
  - **Check** A masked token is returned by the bootstrap with no platform session. Host/scheme and origin checks, Django CSRF middleware, exact fields, accepted media type, bounded bodies and no-store errors follow the contract. Registration remains exempt and `/healthz` remains reachable.
- [X] T021 [US1] Map sign-in and current-session results to the first three operation routes in `apps/identity/api/session_views.py` and `apps/identity/api/urls.py`.
  - **After** T020.
  - **Check** Only successful committed login sets `modora_session` and rotates CSRF. Passive status lists only the caller's email and expected timestamps. T010 and the backend gate pass.
- [X] T022 [US1] Implement typed current, CSRF bootstrap and sign-in calls in `frontend/src/session/api.ts`.
  - **After** T021.
  - **Check** Requests use relative same-origin URLs, pass locale, use a fresh masked token before POST, parse safe problem codes, and never automatically retry a mutation.
- [X] T023 [US1] Add localized sign-in and account copy to `frontend/src/i18n/messages.ts` and route-aware titles to `frontend/src/i18n/document.ts` and `frontend/src/main.tsx`.
  - **After** T022.
  - **Check** Both new pages receive the correct document title, locale and reading direction before render. The existing home and registration titles stay correct.
- [X] T024 [P] [US1] Build the sign-in form and recovery states in `frontend/src/session/SignInPage.tsx`.
  - **After** T022, T023.
  - **Check** An already active browser can continue to `/account` after a passive current check. Labeled fields accept paste and password managers. A successful login clears transient credentials and navigates to `/account`. A 409 triggers a passive current recheck. Localized failure feedback keeps the submitted email and never exposes the password.
- [X] T025 [P] [US1] Build the private account page's passive authority gate in `frontend/src/session/AccountPage.tsx`.
  - **After** T022, T023.
  - **Check** From direct navigation or reload, render the caller email only on 200. A 401 clears private state and navigates to fixed `/sign-in`. On transport/503 failure hide private content and offer Retry.
- [X] T026 [US1] Add routes and home sign-in link in `frontend/src/App.tsx`, the registration-confirmation sign-in link in `frontend/src/registration/RegistrationPage.tsx`, and any needed logical rules in `frontend/src/styles.css`.
  - **After** T024, T025.
  - **Check** Both links reach fixed `/sign-in`, the language toggle preserves the route, and T012, existing registration tests and frontend type checks pass.

## Phase 4 — User Story 2, Continue and Expire Sessions (P2)

**Independent test** Use a controlled clock to verify both deadline boundaries, then compare the response deadlines after rehydration and after manual continuation.

- [X] T027 [P] [US2] Add controlled-clock PostgreSQL expiry and activity cases in `apps/identity/tests/test_session_lifecycle.py`.
  - **After** T026.
  - **Check** Ask for status just before and at each deadline. Assert passive reads never write, explicit activity refreshes idle and caps at absolute expiry, and expired rows cannot be continued.
- [X] T028 [P] [US2] Add browser fixture cases in `frontend/tests/session.spec.ts` for deliberate activity, restoration from a hidden tab and expiry revalidation.
  - **After** T026.
  - **Check** Assert exactly one activity POST after user activation, only GET for reload/visibility/deadline checks, and hidden private content after an expired response.
- [X] T029 [US2] Implement `record_activity` in `apps/identity/application/sessions.py`.
  - **After** T027, T028.
  - **Check** Lookup the candidate, take the credential lock, re-read the live session, sample the clock after locking, and write only last activity and idle expiry. T027 passes at both strict boundaries.
- [X] T030 [US2] Add the CSRF-protected activity action to `apps/identity/api/session_views.py` and `apps/identity/api/urls.py`, with activity method, payload and expired-token cases in `apps/identity/tests/test_session_contract.py`.
  - **After** T029.
  - **Check** Exact empty JSON yields the contract status shape for live sessions and 401 for expired sessions. No new platform cookie is set. The backend gate passes.
- [X] T031 [US2] Add `Stay signed in`, passive restore/focus checks, and one deadline check to `frontend/src/session/AccountPage.tsx` and the activity call to `frontend/src/session/api.ts`.
  - **After** T030.
  - **Check** Hide cached private content on page hide and revalidate on page restoration or visibility return. Use the earlier deadline relative to server time, clean up stale requests and timers, and verify scheduling, locale changes and passive reads leave deadlines unchanged. T028 and the browser gate pass.

## Phase 5 — User Story 3, Sign Out Here or Everywhere (P3)

**Independent test** Use two sessions on one account and one on a second account. Verify current-only sign-out and confirmed all-session revocation while the second account remains signed in.

- [X] T032 [P] [US3] Add current and all-session revocation contract cases in `apps/identity/tests/test_session_contract.py`.
  - **After** T031.
  - **Check** Tests cover 204 with cookie expiration, stale current retry, 401 for stale all-session authority, 403 without CSRF, and rejection of caller-supplied account IDs. Check old cookies fail after revocation and the unrelated account still has authority.
- [X] T033 [P] [US3] Write PostgreSQL concurrency cases in `apps/identity/tests/test_session_concurrency.py` using separate connections and deterministic synchronization.
  - **After** T031.
  - **Check** Test continuation vs. revocation in both orderings, account-wide revocation scope, and an in-flight old-password login while a credential change and revocation commit. Re-read after commit and assert no revoked access or old-password session persists.
- [X] T034 [P] [US3] Add browser fixture cases in `frontend/tests/session.spec.ts` for sign-out success, Cancel on the all-session confirmation, confirm, and recoverable failure.
  - **After** T031.
  - **Check** Cancel sends no mutation. Confirm sends one request. Failure keeps actionable feedback without claiming sign-out. Successful responses remove private content before navigation.
- [X] T035 [US3] Implement current-session revocation in `apps/identity/application/sessions.py`.
  - **After** T032, T033, T034.
  - **Check** Use the same credential lock as activity, delete only the resolved digest and treat a missing row as success.
- [X] T036 [US3] Implement all-session revocation and the internal account-scoped operation for future credential changes in `apps/identity/application/sessions.py`.
  - **After** T035.
  - **Check** Revalidate the caller under the credential lock, delete only its account's rows in one transaction, and reuse that operation inside the locked credential-change test. T033 passes.
- [X] T037 [US3] Wire both revocation routes and post-commit cookie expiration in `apps/identity/api/session_views.py` and `apps/identity/api/urls.py`.
  - **After** T036.
  - **Check** Both actions call the service with validated browser state only. CSRF and body controls still apply. Responses match T032 and the backend gate passes.
- [X] T038 [US3] Add separate current and all-device actions in `frontend/src/session/AccountPage.tsx` and `frontend/src/session/api.ts`.
  - **After** T037.
  - **Check** All-device action requires bilingual, keyboard-operable confirmation. Pending states prevent duplicate submissions and success clears private state. T034 and the browser gate pass.

## Phase 6 — Cross-Cutting Verification and Delivery Evidence

- [X] T039 [P] Write bounded cleanup and expiry-without-cleanup cases in `apps/identity/tests/test_session_lifecycle.py`.
  - **After** T038.
  - **Check** Seed more than 500 expired records and one live session. Expect at most 500 deletions per run, unchanged live authority and no dependence on cleanup to reject expired access.
- [X] T040 [P] Add the real-browser sign-in/session walkthrough in `frontend/scripts/session-live.mjs`. Run all four locale/viewport combinations, then test separate contexts for account A, account A again and account B.
  - **After** T038.
  - **Check** The walkthrough implements all three user story checks from the quickstart, verifies HttpOnly, host-only and SameSite attributes, checks passive vs. explicit deadlines, and emits counts/results only.
- [X] T041 [P] Extend the local private staging diagnostic in `scripts/verify-staging-local.py` to check unauthorized and authorized browser/session entry.
  - **After** T038.
  - **Check** Reviewer auth is required for the new page and API, authenticated CSRF bootstrap reaches Django, no backend port is published, and existing P0/P1.01 staging smoke still passes.
- [X] T042 Implement bounded expired-session cleanup in `apps/identity/application/sessions.py` and delegate from `apps/identity/tasks.py`. Register the hourly Beat job in `modora/settings.py`.
  - **After** T039.
  - **Check** The worker delegates to the application and reports a count. Selection is indexed and bounded, the delete rechecks expiry, T039 passes, and no Beat process or new deployment is introduced.
- [X] T043 Run the optional live session walkthrough from `frontend/scripts/registration-live.mjs` and expose `--sessions` on `scripts/verify-registration-local.py`.
  - **After** T040, T042.
  - **Check** Registration confirms both session stores and browser session cookies are empty before sign-in. With or without the flag, keep current ownership/cleanup checks and preserve P1.01 counts. The session walkthrough signs out the remaining live context at the end.
- [X] T044 Document the loopback flag, existing Beat requirement and real-browser commands in `docs/development.md`.
  - **After** T041, T042, T043.
  - **Check** The documented commands match the quickstart and preserve the local Docker and authorized staging boundaries.
- [X] T045 Run the commands in `specs/006-account-sessions/quickstart.md` and record revision, date, command, environment and results for SC-001 through SC-004 in `docs/project-status.md`.
  - **After** T044.
  - **Check** The backend and frontend gates, live session walkthrough, disposable staging diagnostic and pre-commit gates pass. Record any real failure or external blocker separately from local results, and leave hosted acceptance subject to the P0 gate.

## Dependencies and Execution Order

| Work | Prerequisite | Parallel examples |
| --- | --- | --- |
| Setup and foundation | Existing P1.01 workspace and local tools | T003 and T004 can be authored independently. T008 and T009 have different files and can be done in either order after their own prerequisites. |
| US1 | Foundation checkpoint | T010, T011 and T012 are independent test files. T014, T015 and T016 are independent adapters after T013. T024 and T025 are separate page files after T023. |
| US2 | US1 checkpoint T026 | T027 and T028 are independent backend and browser test files. |
| US3 | US2 checkpoint T031 | T032, T033 and T034 are separate contract, concurrency and browser test files. |
| Cross-cutting | US3 checkpoint T038 | T039, T040 and T041 can be authored independently. T043 integrates the live implementation once it exists. |

## Implementation Strategy

1. Complete T001–T026 for the MVP review. Sign-in already enforces both deadlines and verifies current account authority at this checkpoint.
2. Complete activity and revocation for the complete P1.02 feature. Treat their server-side tests as release criteria.
3. Finish the disposable local evidence and record any outstanding hosted gate before proposing a product commit.
