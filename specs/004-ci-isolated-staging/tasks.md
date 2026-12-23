# Tasks — P0.04 CI, Migrations, and Isolated Staging

**Input** [Spec](spec.md) · [Plan](plan.md) · [Research](research.md) · [Verification records](data-model.md) · [Operational contract](contracts/verification.md) · [Quickstart](quickstart.md)

**Format** `[ID] [P?] [Story?]`. Tasks marked `[P]` can be implemented in parallel with the indicated independent tasks once prerequisites are complete. Paths are relative to repository root.

## Phase 1 — Setup

- [X] T001 Inventory the P0.02 and P0.03 inputs and record which working-tree files from `compose.yaml`, `Dockerfile`, `modora/`, `uv.lock` and `frontend/` must be present in a clean candidate, plus the remote and operator prerequisites in `docs/development.md`. Preserve the existing Git index.
- [X] T002 [P] Check local and hosted tool compatibility and record the pinned versions or revision selection for Docker, Compose, actions, GitHub CLI and lint and audit tools in `docs/development.md` before authoring the workflow.
- [X] T003 [P] Establish the test package at `tests/__init__.py` for Django integration settings and fixture discovery.

T002 updates the tooling subsection after T001 has recorded the baseline inventory. It can run alongside T003.

## Phase 2 — Foundational verification environment

- [X] T004 [P] Add a verification build target to `Dockerfile` with locked development dependencies and test sources. Keep the default non-root runtime image and existing service startup intact.
- [X] T005 [P] Add `compose.ci.yaml` with the verification target, private project networking and an explicit reset of the base web host port. Keep PostgreSQL and Redis ports private and volumes project-owned.
- [X] T006 Implement local-engine and project ownership checks, generated private config, bounded startup, signal handling and project-scoped teardown in `scripts/verify-backend.sh`. Confirm the merged config quietly and retain safe owner state for cleanup retry. T006 depends on T004 and T005.

**Checkpoint** A throwaway project can start and clean up without using developer configuration or touching another project.

## Phase 3 — US1 Verify changes from a clean checkout (P1)

**Independent test** Run the clean-checkout commands and exercise the hosted gate with a passing, failing and cancelled run for separate candidate revisions. See SC-001.

- [X] T007 [P] [US1] Prepare the CI test matrix in `specs/004-ci-isolated-staging/quickstart.md` with positive, failed dependency, cancelled or missing result, and outdated revision cases. Verify the current repository has no hosted result for these cases.
- [X] T008 [P] [US1] Extend `scripts/verify-backend.sh` to run Ruff, build the backend, apply the baseline migrations for startup, and run the existing web health and worker probes. Record safe step outcomes and propagate failures.
- [X] T009 [US1] Define `backend`, `frontend` and `P0.04 required` in `.github/workflows/ci.yml`. Pin actions, use read-only ephemeral checkout, assert the event SHA, capture run metadata, and run the required lint, scan, audit, build and browser checks without conditional skipping. Require explicit success from both dependencies. Connect T008 and add best-effort cleanup on the same runner using T006's owner state.
- [X] T010 [US1] Exercise the commands from `.github/workflows/ci.yml` in a disposable clean checkout of the complete baseline and record SC-001 progress in `docs/project-status.md`. This source-level check can run before hosted branch protection is configured.
- [ ] T011 [US1] On an authorized compatible GitHub repository after the workflow is registered, configure strict protection for `main` with PR review and the named GitHub Actions check from `.github/workflows/ci.yml`. Verify the required result blocks failing, cancelled or missing checks, and record the hosted outcomes in `docs/project-status.md`.

**Checkpoint** The CI acceptance path can be demonstrated with the existing frontend and backend smoke. US2 completes the migration and transaction behavior of the backend job.

## Phase 4 — US2 Verify migrations on PostgreSQL (P1)

**Independent test** Reproduce database checks locally, verify a historical fixture upgrade and cross-connection visibility, then run isolated projects concurrently and interrupt one. See SC-002 and SC-003.

- [X] T012 [P] [US2] Write the PostgreSQL `TransactionTestCase` in `tests/test_database_baseline.py` using the actual test database and two distinct PostgreSQL sessions. Assert one committed synthetic marker is visible and one rolled-back marker remains absent.
- [X] T013 [P] [US2] Write the upgrade case in `tests/test_migration_upgrade.py`. Migrate just the fixture app to its older state, insert through the historical model, advance, verify data and an empty rerun plan, and restore the latest fixture schema before teardown.
- [X] T014 [US2] Define the two reversible fixture versions and synthetic record shape in `tests/migration_fixture/models.py`, `tests/migration_fixture/migrations/0001_initial.py` and `tests/migration_fixture/migrations/0002_marker_label.py`.
- [X] T015 [US2] Enable the fixture app in `tests/integration_settings.py`. Assert required invocation-specific settings describe the private PostgreSQL service, and keep test database creation and migration enabled. Confirm the fixture stays outside runtime settings.
- [X] T016 [US2] Add authenticated DB readiness, model drift detection, fresh migration and pending migration checks, and the two specified Django tests to `scripts/verify-backend.sh`. Keep separate failure identifiers and make CI backend success depend on all checks.
- [X] T017 [US2] Exercise the missing migration, failing fixture migration and unavailable database paths using disposable inputs to `scripts/verify-backend.sh`. Record the failure step and nonzero result for each in `docs/project-status.md`.
- [X] T018 [US2] Exercise success, failure and cancellation with overlapping `scripts/verify-backend.sh` runs and distinct test markers. Verify cleanup of each owned project and preservation of the surviving peer in `docs/project-status.md`.

## Phase 5 — US3 Rehearse a candidate in private staging (P2)

**Independent test** Admit a successful canonical `main` run, rehearse the exact SHA, verify reviewer controls and all smoke outcomes, and repeat with adverse inputs. See SC-004.

- [X] T019 [P] [US3] Prepare the staging acceptance cases in `specs/004-ci-isolated-staging/quickstart.md` for wrong CI metadata, unauthorized operator and reviewer, wrong target, missing configuration, failed migration and failed smoke. Define expected readiness and cleanup for each.
- [X] T020 [P] [US3] Build the staging shell from locked frontend dependencies and serve it as static files in `deploy/staging/Dockerfile`. Require reviewer authentication for the shell and its assets in `deploy/staging/nginx.conf`, with a read-only credential file supplied outside the image.
- [X] T021 [P] [US3] Add a staging mode to `frontend/playwright.config.ts` using the exact loopback origin and origin-scoped reviewer credentials from private input. Disable the preview launcher and sensitive artifact capture in staging mode. Retain current default acceptance behavior.
- [X] T022 [US3] Assemble `compose.staging.yaml` after T020. Clear the inherited web port, give only Nginx a loopback binding, and gate service startup on the one-shot migration and the applicable health checks. Keep PostgreSQL, Redis and Django private and use project-owned storage.
- [X] T023 [US3] Add candidate admission and preflight to `scripts/staging.sh`. Validate trusted repository, workflow, event, branch, run attempt and full SHA. Export tracked files from that SHA after checking canonical reachability. Validate authorized local engine, reviewer file, sanitized environment and effective Compose targets before allocating resources.
- [X] T024 [US3] Implement rehearsal and teardown in `scripts/staging.sh` after T021–T023. Wire Django health, the worker probe, the existing single Playwright localization round trip and the unauthenticated 401 check. Record readiness after all pass, clean the failed candidate and verify ownership before the operator's later `down`.
- [X] T025 [US3] Run the negative admission, operator access, target, migration and smoke checks against `scripts/staging.sh` on a disposable target. Record which failures were exercised locally and confirm failure evidence and project isolation in `docs/project-status.md`.
- [ ] T026 [US3] Rehearse a CI-passed canonical commit on an authorized workstation using `scripts/staging.sh` after T011 and T024. Verify authenticated review, denied unauthenticated access, migration and smoke outcomes, then stop the owned rehearsal and attach its redacted evidence in `docs/project-status.md`.

## Phase 6 — Documentation and acceptance

- [X] T027 Complete the contributor and staging operator runbook in `docs/development.md`. Cover local checks, branch rules, owned resource recovery, rehearsal access, evidence and how to rerun with a previously passing revision using a fresh staging project.
- [X] T028 Run the repo's relevant quality gates on `Dockerfile`, `deploy/staging/Dockerfile`, `scripts/verify-backend.sh`, `scripts/staging.sh`, both Compose overlays, the locked backend dependencies and the working tree. Recheck the existing local runtime and bilingual browser suite.
- [ ] T029 Walk through `specs/004-ci-isolated-staging/quickstart.md` from a clean candidate, covering SC-001 through SC-004. Record revision, environment, commands, run links and results in `docs/project-status.md`. Mark P0.04 verified only when all required acceptance evidence exists.

## Dependencies and parallel examples

```text
Setup → Foundation → US1 CI source → US2 database wiring → complete backend gate
                  ↘ US2 database and migration tests ↗
                  ↘ US3 staging design and source → rehearsal implementation
Complete backend gate + hosted US1 enforcement + authorized workstation
                  → US3 canonical rehearsal → final acceptance
```

- **US1** T007 can prepare the check matrix while T008 edits the backend command. T009 connects the results. T011 needs an authorized remote and a registered check. Use the final backend job when collecting complete hosted gate evidence.
- **US2** T012 and T013 write separate test files once the fixture contract is understood. T014 and T015 implement the fixture and settings required to run them. T016 wires the checks after T008 or another owner has finished the same script file.
- **US3** T019 follows T007 because both update the walkthrough. T019, T020 and T021 can then run in parallel on separate files. T022 follows the image work. T023 and T024 share a script and run sequentially. The final rehearsal depends on genuine CI evidence.
- **MVP** Deliver US1 and validate the baseline gate. Add US2 to complete the required P0.04 backend gate, then add US3 and verify the whole feature. Source implementation and local tests can proceed while hosted acceptance prerequisites are being arranged.

## Implementation evidence

Local checks on 2026-12-22 passed the disposable backend gate, 13 staging contract tests, 2 PostgreSQL integration tests, and 14 Chromium tests. Fault exercises rejected model drift, a failing fixture migration and an unavailable database. Overlapping projects retained distinct markers and the surviving peer remained intact after interruption. The disposable staging diagnostic passed authentication and smoke checks and withheld startup after a failed migration. See the [project ledger](../../docs/project-status.md) for scope and limitations.

T011 and T026 require an authorized canonical GitHub repository and a genuine passing main run. This checkout has no remote. T029 remains open until hosted enforcement and the authorized rehearsal are recorded.
