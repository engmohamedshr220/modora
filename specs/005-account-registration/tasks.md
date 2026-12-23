# Tasks — P1.01 Register and Verify an Account

**Input** [Specification](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [registration contract](contracts/registration.md), and [acceptance quickstart](quickstart.md).

**Format** `[P]` marks tasks that can run concurrently with disjoint file ownership once their dependencies are complete. `[US1]`, `[US2]` and `[US3]` link tasks to story acceptance. Paths are relative to the repository root.

**Architecture** Apply [the repository's mandatory layer boundaries](../../AGENTS.md#mandatory-backend-layer-boundaries) and the [identity layout](plan.md#identity-layer-boundaries). API and Celery entry points call application use cases. The domain contains pure rules, infrastructure contains concrete adapters, and module wiring binds the adapters.

## Phase 1 — Setup

- [X] T001 Review the current implementation and acceptance record in `docs/project-status.md` and `specs/004-ci-isolated-staging/tasks.md`. Carry the P0 exit check forward to the P1 delivery checkpoint.
- [X] T002 Create the app and its layer packages under `apps/identity/`, including `apps/identity/apps.py`. Define credential, admission, mail and publishing interfaces in `apps/identity/application/ports.py`. Add the locked encryption dependency in `pyproject.toml` and `uv.lock`.
- [X] T003 [P] Define the disposable loopback SMTP capture override in `compose.registration.yaml` and document its ports and generated secret names in `.env.example`. Enable one embedded Beat scheduler in this single-worker override, retain normal defaults elsewhere, and pin the Mailpit image. Keep SMTP internal and the capture UI bound to loopback.
- [X] T004 Copy domain packages into the backend image in `Dockerfile` and include them in disposable source snapshots in `scripts/exercise-backend.py`.

## Phase 2 — Foundational

- [X] T005 [P] Add a PostgreSQL upgrade regression in `tests/test_migration_upgrade.py` that migrates from the P0 graph, preserves a synthetic auth credential and session, and confirms a second migration has no work.
- [X] T006 [P] Implement `PlatformAccount`, `EmailVerificationChallenge`, constraints and due-work indexes in `apps/identity/models.py` and the additive schema in `apps/identity/migrations/0001_initial.py`.
- [X] T007 [P] Implement pure canonical email, password normalization and verification eligibility rules in `apps/identity/domain/policies.py`. Implement Django email and password validation and hashing, code generation and ciphertext handling in `apps/identity/infrastructure/credentials.py`. Cover policy and credential boundaries in `apps/identity/tests/test_registration.py`.
- [X] T008 [P] Implement namespaced atomic Redis admission and TTL handling in `apps/identity/infrastructure/rate_limits.py`. Apply the configured operation, source, address and global budgets and combined cooldown. Return neutral admission results, including dependency failure, for the application to handle.
- [X] T009 Register the identity and DRF apps, task imports, password validator configuration, key and mail settings, request diagnostics rules and periodic tick in `modora/settings.py`. Supply the configuration for wiring to disable issuance when the sender or code protection is unavailable. Keep the existing baseline health and verification paths available.
- [X] T010 Set up the identity URL include, request IDs, no-store responses, strict JSON/origin/authority guards and problem details in `modora/urls.py` and `apps/identity/api/urls.py`, `apps/identity/api/views.py` and `apps/identity/api/serializers.py`. Enforce the body limit before parsing. Configure sensitive inputs to be excluded from operational diagnostics, including default development request logging.

## Phase 3 — US1 Create a Verified Account (P1)

**Independent test** Request an email code, submit it with a valid password and check that the flow creates one verified platform account and no session. Repeat across English and Arabic at 320 and 1280 CSS pixels.

- [X] T011 [P] [US1] Add contract cases for neutral issuance, successful completion, nonconforming password and redacted action receipts in `apps/identity/tests/test_contract.py`. Verify there are no session or tenant effects.
- [X] T012 [P] [US1] Add initial Playwright route-fixture cases for all four language and viewport combinations, keyboard submission and preserving the current form during locale changes in `frontend/tests/registration.spec.ts`.
- [X] T013 [US1] Implement shared issuance and atomic verified account creation in `apps/identity/application/services.py`. Enforce admission through the interface in `apps/identity/application/ports.py`, prepare the hash outside the lock and recheck eligibility under lock immediately before writing.
- [X] T014 [US1] Implement generation claims, fencing and existing-account suppression in `apps/identity/application/delivery.py`. Implement localized Django SMTP in `apps/identity/infrastructure/mail.py` and generation-only Celery publishing in `apps/identity/infrastructure/queue.py`. Wire the adapters in `apps/identity/bootstrap.py` and delegate from `apps/identity/tasks.py`. Send outside the transaction.
- [X] T015 [US1] Connect request and completion serializers and views to identity services in `apps/identity/api/serializers.py`, `apps/identity/api/views.py` and `apps/identity/api/urls.py`, using the outcomes defined in the contract.
- [X] T016 [P] [US1] Add the typed relative API client in `frontend/src/registration/api.ts` and the loopback identity route proxy in `frontend/vite.config.ts`. Map problem codes without echoing field values or retrying mutations automatically.
- [X] T017 [US1] Add the direct registration page, home link, localized page title, form, password guidance and confirmation in `frontend/src/registration/RegistrationPage.tsx`, `frontend/src/App.tsx`, `frontend/src/i18n/document.ts`, `frontend/src/i18n/messages.ts` and `frontend/src/styles.css`. Preserve the shell locale behavior and support keyboard and RTL navigation.

## Phase 4 — US2 Recover From a Missing or Expired Code (P1)

**Independent test** Use an expired code, resend, fail an inbox delivery, then complete with an eligible current code. Exercise email correction, cooldown and rollback without touching any existing account.

- [X] T018 [P] [US2] Cover current, expired, replaced and consumed generations, wrong addresses, and failed replacement writes in `apps/identity/tests/test_registration.py`. Add resend status and Retry-After cases in `apps/identity/tests/test_contract.py`.
- [X] T019 [P] [US2] Cover stale leases, overlapping deliveries, lost wake-up recovery, transient SMTP retry, expiry and bounded cleanup in `apps/identity/tests/test_delivery.py`.
- [X] T020 [US2] Add explicit resend to `apps/identity/api/urls.py`, `apps/identity/api/views.py` and `apps/identity/api/serializers.py`, delegating to `apps/identity/application/services.py`. Preserve the prior valid generation on failed acceptance. Return the neutral acknowledgement after a successful commit even if the worker wake-up fails.
- [X] T021 [US2] Complete periodic leased retry and cleanup in `apps/identity/application/delivery.py` with delegation from `apps/identity/tasks.py`. Apply expiry, bounded backoff and stale generation fencing to every delivery outcome.
- [X] T022 [US2] Implement localized resend, cooldown, error recovery and email correction in `frontend/src/registration/RegistrationPage.tsx`, `frontend/src/registration/api.ts` and `frontend/src/i18n/messages.ts`. Exercise those states and secret clearing on correction in `frontend/tests/registration.spec.ts`.

## Phase 5 — US3 Protect Accounts and Mailboxes From Abuse (P1)

**Independent test** Compare acknowledgements for new, pending and already registered addresses, race commit and resend through independent PostgreSQL connections, and verify strict quotas and failure across two independent Redis clients in separate application processes.

- [X] T023 [P] [US3] Add real PostgreSQL transaction tests in `apps/identity/tests/test_concurrency.py`. Race first issue, two casing-variant completions and completion against resend in both orders. Verify rollback of credential, platform account and code consumption.
- [X] T024 [P] [US3] Prove atomic and shared limiter behavior across processes, per-operation and combined budgets, cooldown, retry guidance, expiry and unavailable Redis in `apps/identity/tests/test_rate_limits.py`. Use isolated test keys.
- [X] T025 [P] [US3] Compare public envelopes for new, pending and existing accounts in `apps/identity/tests/test_contract.py`. Verify duplicate registration never changes auth credentials or verification state, issues no email to existing accounts and grants no workspace access. Exercise origin rejection, input bounds, disabled mail and redaction.
- [X] T026 [US3] Proxy the platform registration prefix through the authenticated staging location in `deploy/staging/nginx.conf`. Preserve host/origin, strip reviewer authorization, drop untrusted forwarding headers and limit identity log fields. Extend `scripts/staging.py`, `scripts/verify-staging-local.py` and `tests/test_staging_contract.py` to verify anonymous 401, authenticated Django response and unchanged network isolation.
- [X] T027 [US3] Add identity contract, delivery, contention and rate tests to the existing owned PostgreSQL/Redis runner in `scripts/verify-backend.sh` and configure test-only mail and registration settings in `tests/integration_settings.py`. Confirm the existing independent frontend workflow picks up `frontend/tests/registration.spec.ts`.

## Phase 6 — Verification and Evidence

- [X] T028 Document the local registration and capture workflow, provisional limits, disabled staging sender, retry/cleanup/key handling and safe rollback in `docs/development.md`. Update the operator commands in `specs/005-account-registration/quickstart.md` if path details changed during implementation.
- [X] T029 Review imports and adapter wiring under `apps/identity/` against the layer rules in `docs/architecture.md`. Run the migration, backend, frontend and isolated staging checks in `specs/005-account-registration/quickstart.md`, followed by applicable Ruff, ShellCheck, Hadolint, pre-commit, Gitleaks and locked dependency audit checks. Record exact commands and results in `docs/project-status.md`.
- [X] T030 Complete the real worker, Mailpit and browser walkthrough in `specs/005-account-registration/quickstart.md` for all four locale and viewport combinations. Record counts and timing for SC-001–SC-004 in `docs/project-status.md`. Keep fixture-backed and live evidence distinct.
- [X] T031 Review the P0 exit check in `specs/004-ci-isolated-staging/tasks.md` before P1 delivery. Record any hosted CI or authorized staging acceptance still open in `docs/project-status.md`.

## Dependencies and Execution Order

- Setup precedes foundational work. T003 can run beside T002 and T004. Foundation can start once the relevant setup paths exist. T005, T006, T007 and T008 use disjoint files. T009 wires T003 and T006–T008. T010 requires T009.
- US1 starts after foundation. T011 and T012 may run together. T013 builds on the interfaces from T002. T014 wires the application use cases and adapters. T015 connects the API to the configured application services after T014. T016 can run alongside backend work after agreeing the contract. T017 integrates T016 and exercises the US1 flow.
- US2 extends the US1 state machine. T018 and T019 can run concurrently. T020 and T021 build on T013–T015. T022 needs the agreed resend behavior and runs against deterministic frontend fixtures before live integration.
- US3 verifies US1 and US2 together. T023, T024 and T025 can run concurrently with separate test files and isolated databases or keys. T026 can begin once the base API response exists and should be complete before T029. T027 integrates the finished identity test set.
- T028 can begin as soon as the interfaces stabilize. T029 and T030 need implementation and their setup documentation. T031 records the external P0 prerequisite at the delivery decision.

## Implementation Strategy

Build the verified signup path as the first runnable local increment. Shared limits, origin guards and duplicate protection apply as soon as that path exists. Add the recovery UX and run the protected account and mailbox scenarios before accepting P1.01. The P1.01 delivery checkpoint requires all three stories and their applicable evidence.
