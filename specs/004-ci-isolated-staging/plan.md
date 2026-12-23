# Implementation Plan — P0.04 CI, Migrations, and Isolated Staging

**Branch** `004-ci-isolated-staging`\
**Date** 2026-12-22\
**Spec** [P0.04 specification](spec.md)\
**Status** Design complete. Implementation and acceptance evidence pending.

## Summary

Add a GitHub Actions merge gate for the P0.02 backend and P0.03 bilingual shell. Run backend checks against disposable PostgreSQL and Redis, include migration and transaction coverage, and retain the current frontend acceptance suite. Rehearse a successful canonical `main` commit on an authorized Docker workstation with an authenticated loopback shell. Record the exact tested source revision and outcomes at both boundaries.

## Technical Context

**Language/Version**: Python 3.12.12, uv 0.10.0, Node.js 24.24.0 from `frontend/.nvmrc`, bundled npm, Bash for operator entry points.\
**Primary Dependencies**: Django 5.2, DRF, Celery, Docker Compose, GitHub Actions, Nginx for private staging, GitHub CLI for read-only CI evidence.\
**Storage**: PostgreSQL 17.7 with one private service and volume per backend check or rehearsal. Redis 7.4.7 owns cache, broker and results within the same project.\
**Testing**: Ruff, Django management checks, Django `TransactionTestCase`, psycopg, the current Playwright tests, and infrastructure gate and rehearsal checks.\
**Target Platform**: GitHub-hosted Linux for CI. An authorized workstation with local Docker Engine 28+ for staging. Linux or Docker Desktop can reproduce backend CI. Use Compose 2.24.4 or newer for the overlays.\
**Project Type**: Build and verification infrastructure for the existing modular monolith and bilingual shell.\
**Constraints**: Use finite job, service-readiness, probe and browser timeouts. Logs contain step and revision identifiers. Staging has one loopback listener with an authorized operator and authenticated reviewers.

## Constitution Check

The Spec Kit constitution file contains only template placeholders. The checks use the active [Modora engineering rules](../../AGENTS.md) and [coding restrictions](../../MODORA_CODING_RESTRICTIONS.md).

| Gate | Before research | After design |
| --- | --- | --- |
| Modular monolith and service boundaries | Pass. P0.04 concerns engineering infrastructure. | Pass. Backend, worker and shell entry points stay in place. The fixture app is enabled exclusively in test settings. |
| Small, testable changes | Pass. P0.02 and P0.03 provide verified baseline entry points. | Pass. Compose overlays share the existing stack. GitHub hosts ephemeral runners. A maintainer rehearses staging without a deployment service. |
| Data and environment isolation | Pass. Verification can use synthetic data. | Pass. Test and staging projects own their resources. Local engine selection, project ownership, configuration guards and access checks are explicit. |
| Real database and failure evidence | Pass. PostgreSQL is a baseline dependency. | Pass. Independent connections, schema upgrade, missing and failing migration, and cleanup after interruption have tasks and evidence requirements. |
| Secrets and release authorization | Pass. Planning uses the repository and public documentation. | Pass. PR CI runs with read-only permissions and generated test credentials. Hosted configuration and a staging rehearsal require authorized access. |
| Product contract conventions | N/A. This phase is infrastructure. | N/A. The existing runtime probes and shell are verification targets. |

## Project Structure

```text
specs/004-ci-isolated-staging/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/verification.md
├── quickstart.md
└── tasks.md
```

```text
.github/workflows/ci.yml                  # backend, frontend and required result
compose.yaml                             # existing base stack
compose.ci.yaml                          # private test project, verification service
compose.staging.yaml                     # private staging overlay and shell service
Dockerfile                               # development dependency target plus existing runtime
scripts/verify-backend.sh                # disposable backend checks and cleanup
scripts/staging.sh                       # verify candidate, rehearse, stop owned target
tests/integration_settings.py            # private database test settings and guard
tests/migration_fixture/                 # test-only models and migration history
tests/test_database_baseline.py          # independent connection checks
tests/test_migration_upgrade.py          # historical schema and data preservation
deploy/staging/Dockerfile                # locked frontend build, static Nginx runtime
deploy/staging/nginx.conf                 # reviewer authentication and static files
frontend/playwright.config.ts            # opt-in staging origin, current preview defaults
docs/development.md                      # contributor and operator guide
docs/project-status.md                   # acceptance evidence
```

## Phase 0 — Research decisions

The design uses a required aggregate GitHub check, a run-owned Compose project for database work, and manual staging from the successful canonical `main` revision. The [research record](research.md) covers alternatives, source references, and the remaining execution prerequisites.

## Phase 1 — Design

### CI and merge eligibility

- Use `pull_request` targeting `main` and `push` to `main`. Checkout and confirm the event SHA in each build and test job. Record the PR test-merge SHA for a proposal and the actual commit SHA for a main push. Run required jobs without path filters or dependency caches.
- Use fresh GitHub-hosted Linux runners, full-SHA pins for actions, read-only repository permissions, and checkout credentials that are never persisted. GitHub runs the backend and frontend jobs independently. Apply the repo's lint and audit gates where relevant, including read-only linting, Gitleaks, Hadolint, ShellCheck and pip-audit. Keep credentials out of diagnostics, render Compose configuration quietly and pass generated secrets only to the steps that need them.
- Run the `P0.04 required` job even when an upstream job fails and require both job results to equal `success`. Report the exact check name and failed dependency. Configure strict required checks on `main` against that job from GitHub Actions after the authorized repository registers it. Require PRs and review changes to the workflow so the gate itself is protected.
- Configure no deployment workflow. A missing check, a non-success dependency or a cancelled run must fail the hosted merge exercise. [Required check behavior](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks)

### Backend and database verification

- Use the same backend verification command locally and in CI. Generate a unique project name, owner state and a private env file with a DB name, DB role, DB password and Django secret. Use the base Compose stack with an explicit CI overlay to remove the web host binding and add a verification image target with locked dev dependencies. Bake the tests into the verification image and retain the lightweight default runtime target.
- Start PostgreSQL and Redis, confirm the configured application identity can connect, then run `makemigrations --check --dry-run`, `migrate --noinput`, and `migrate --check` on the fresh application DB. Use the existing health endpoint from within web and complete a fresh Celery probe. Preserve distinct failures for connectivity, model drift, migration and smoke.
- Run `TransactionTestCase` with Django allocating a fresh database inside the same run-owned PostgreSQL instance. Use a second psycopg session connected to the actual test database. Assert separate PostgreSQL session IDs, visibility of a committed synthetic write and absence of a rolled-back write. Enable the fixture app only in test settings. In the upgrade test, move only the fixture app to `0001` in the disposable database, seed a row through the historical model, advance to `0002`, verify the row, and confirm an empty migration plan on rerun. Restore the fixture to its latest schema before test teardown.
- Register cleanup before allocating resources. On success, error or a handled interrupt, remove only the network, containers and volumes proven to belong to that invocation. A hosted CI cleanup step can retry cleanup based on that invocation's owner state. A forced runner stop is covered by the hosted VM lifecycle. Document recovery for a hard-killed local run using its own project label and owner state.

### Private staging rehearsal

- Initial target is an authorized maintainer's Docker workstation. The operator policy is host access plus Docker permissions. Only the authenticated Nginx shell binds `127.0.0.1`. Use a read-only reviewer password file outside the checkout and short-lived reviewer credentials available only to the staging browser check. Django, PostgreSQL, Redis and the worker stay private to the project. Use a local engine with loopback isolation and no public ingress.
- An operator supplies a full SHA and a numeric CI run ID. The trusted local launcher queries the configured canonical GitHub repository and verifies the workflow identity, completed successful `push` on `main`, current run attempt, and exact SHA. Fetch the canonical ref and require the SHA to be reachable from it. Build from tracked source exported from that commit. Prepare paths and inputs before entering the candidate's checkout. Repository identity and Docker target come from trusted operator configuration.
- Generate per-rehearsal app credentials and use explicit Compose files, project name, private inputs, and fixed service DNS. Clear inherited app and Compose overrides. Validate effective references, mounts, volumes, networks and listener before startup without printing secrets. Reject nonlocal Docker targets, forbidden config fields and any effective target outside the owned project before attaching to it. A port collision fails setup.
- Build the backend and locked frontend, then complete migrations before web, worker and shell can serve. Reuse `/healthz` and the worker probe, and run the existing English–Arabic–English scenario against the authenticated Nginx shell with an explicit staging origin. Confirm unauthorized shell requests get 401. Report a stage ready only after all checks pass. Stop serving failed rehearsals and remove only the failed project's resources. A successful rehearsal stays available until its owning operator stops it.

See the [operational contract](contracts/verification.md), [verification records](data-model.md), and [acceptance walkthrough](quickstart.md).

## Phase 2 — Implementation order and evidence

1. Establish the locked verification environment and CI job structure. Demonstrate the clean checkout and aggregate check for both a pass and a non-success result.
2. Complete migration, transaction and cleanup acceptance. The database path can run locally before the GitHub repository is configured.
3. Implement and test the private staging controls. Run the end-to-end rehearsal with genuine canonical CI evidence and authorized access.
4. Record dated evidence for SC-001 through SC-004 in the progress ledger. A CI candidate must include the P0.02 and P0.03 files, which are currently working-tree changes. Hosted merge enforcement and genuine staging admission also require an authorized canonical repository and staging workstation. Local implementation can proceed.
