# Tasks — P0.02 Local Backend Runtime

**Inputs** [Feature specification](spec.md) and [implementation plan](plan.md).\
**Format** An unchecked task has an ID, an optional `[P]` if it can run in parallel with independent work, and a story label for story tasks. Paths are relative to the repo root.

## Phase 1 — Setup

- [X] T001 [P] Add the local configuration template in `.env.example` with required names for the Django secret and database password, non-secret database identifiers, and the optional web port. Verify the example is trackable and its populated copy is ignored under `.gitignore`. (FR-007)
- [X] T002 [P] Define the Python 3.12 backend dependencies in `pyproject.toml`, retaining Ruff and pytest configuration, and generate `uv.lock`. (FR-001)
- [X] T003 Build the shared, non-root application image from the lock in `Dockerfile`. Exclude local credentials, Git metadata and host environments in `.dockerignore`. Use a pinned Python base and uv version. (FR-001, FR-007)

## Phase 2 — Foundation

- [X] T004 [P] Add the Django entry points in `manage.py`, `modora/__init__.py`, `modora/settings.py` and `modora/wsgi.py`. Use explicit required local settings, PostgreSQL only, bounded connection timeouts, Django's Redis cache, and the bigint default primary key policy. (FR-001–FR-004, FR-007)
- [X] T005 [P] Define the pinned `postgres` and `redis` services and bounded healthchecks in `compose.yaml`. Use a named PostgreSQL volume scoped to the Compose project and leave both services unpublished. (FR-001–FR-003, FR-006–FR-007)

## Phase 3 — US1 Start a clean backend (P1)

**Independent test** Start only `web` and its dependencies in a fresh project. Wait for the migration process to exit successfully, verify the local health URL returns 200, and run `manage.py migrate --check`.

- [X] T006 [US1] Implement `GET /healthz` in `modora/health.py` and `modora/urls.py`. Query PostgreSQL and probe the configured Redis cache with bounded I/O. Return generic HTTP 200 or 503 responses and keep diagnostics free of secrets. (FR-003)
- [X] T007 [US1] Add the shared app image, one-shot `migrate` service and `web` service in `compose.yaml`. Gate startup on healthy dependencies and successful migration. Give the web service an HTTP healthcheck and publish it on loopback at the configured port. (FR-001–FR-003, FR-007)
- [X] T008 [US1] Run the clean web startup and schema checks using `compose.yaml`, `manage.py` and `modora/health.py`. In a separate disposable Compose project, cause the migration to fail while PostgreSQL remains healthy and confirm web startup is blocked. In a running stack, stop and restore each backing service in turn and verify HTTP 200 → 503 → 200. Save sanitized results for T016. (SC-001, SC-004)

## Phase 4 — US2 Verify background execution (P1)

**Independent test** Run the smoke command in the healthy web container. Stop only the worker and repeat, then bring the worker back and repeat once more. Verify separate worker execution, exit statuses and the 30-second limit.

- [X] T009 [US2] Configure the Celery app in `modora/celery.py` and local settings in `modora/settings.py`. Register the smoke task in `modora/tasks.py` so it reads a unique key from Django's shared cache. Configure JSON serialization, disable eager execution and expire results. (FR-004–FR-005)
- [X] T010 [P] [US2] Add the smoke command in `modora/runtime_smoke.py`. Write a fresh expiring cache value, submit only its key, verify the worker's result, and handle cleanup and failure within the documented budget. (FR-004–FR-005)
- [X] T011 [P] [US2] Add the non-root worker in `compose.yaml` using the same app image and a small concurrency. Require PostgreSQL and Redis health and successful migration, and add a bounded worker readiness check. (FR-002, FR-004)
- [X] T012 [US2] Use `compose.yaml` and `modora/runtime_smoke.py` to measure healthy, worker-stopped and worker-restored runs. Verify the failed migration scenario also blocks the worker. Save sanitized results for T016. (SC-002, SC-004)

## Phase 5 — US3 Restart and diagnose the local stack (P2)

**Independent test** Insert a uniquely identifiable synthetic PostgreSQL record in a disposable project. Run ordinary teardown and recreate the stack with the same project name. Verify the record remains, then remove it. Reproduce a missing setting and an occupied web port.

- [X] T013 [US3] Document local secret setup, project and port selection, image builds and rebuilds, bounded startup, health and smoke checks, log commands, ordinary teardown and troubleshooting in `docs/development.md`. Explain that the normal stop path preserves the PostgreSQL volume, and document how to verify persistence using a disposable project. (FR-001, FR-006–FR-007)
- [X] T014 [US3] Follow `docs/development.md` from a clean checkout or fresh equivalent workspace. Verify PostgreSQL marker persistence, a clean configuration error with a missing variable, and successful recovery with an alternate port after a collision. Inspect `compose.yaml` and the running stack to confirm loopback-only host publication. Save sanitized results for T016. (SC-001, SC-003–SC-004)

## Phase 6 — Verification and handoff

- [X] T015 Check `compose.yaml` with `docker compose config --quiet`, `Dockerfile` with Hadolint, and any shell scripts introduced by implementation with ShellCheck. Verify `uv.lock` is current, audit its Python dependencies, and run the relevant pre-commit, Ruff and secret-scan checks for the implementation files. Record the commands and any limitations. (FR-001, FR-007–FR-008)
- [X] T016 Record the spec link, revision or working-tree state, environment, commands and evidence for SC-001 through SC-004 in `docs/project-status.md`. Update the applicable ledger cells after verification. Use `docs/domain-model.md` to link the resolved P0.02 key decision without altering the public UUID convention. (FR-008)

## Dependencies & Execution Order

- T001 and T002 can run in parallel. T003 follows T002. Finish setup before T004 and T005, which can run in parallel.
- US1 follows the foundation. T006 defines web health before T007 wires the check into Compose. T008 exercises the web slice independently of worker startup.
- US2 extends the tested web slice. After T009, T010 and T011 can run in parallel because the CLI and worker configuration use separate files and the task interface is defined. T012 requires both.
- US3 follows the runtime slices. T013 describes the finished commands and T014 validates them from a clean environment.
- T015 checks the integrated files. T016 uses the results from T008, T012, T014 and T015.

## Implementation Strategy

Validate the web and schema slice first. Add the worker and round-trip smoke check next. Finish with restart recovery and a clean-checkout walkthrough. P0.02 is complete when all four success criteria pass against the same local runtime.
