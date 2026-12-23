# Feature Specification — P0.02 Local Backend Runtime

**Feature ID** P0.02\
**Created** 2026-12-22\
**Status** Verified
**Scope** A developer workstation running Django, PostgreSQL, Redis, and a Celery worker. [Feature roadmap](../../docs/roadmap.md)

## User Scenarios & Testing

### User Story 1 — Start a clean backend (Priority P1)

As a Modora developer, I can start the backend from a clean checkout and confirm that the web process is ready and the database schema is current.

**Independent test**\
Start the web slice under a new local project name with an empty database volume. Confirm the migration step succeeds, the local health URL returns HTTP 200, and the migration check finds zero unapplied migrations.

1. **Given** a clean checkout and configured local prerequisites, **when** I follow the startup procedure, **then** the runtime initializes the PostgreSQL schema and the local web process reports ready.
2. **Given** PostgreSQL or Redis is unavailable, or a migration fails during startup, **when** I start the web slice, **then** startup fails within the documented wait limit and I can identify the failed service or migration from local diagnostics.
3. **Given** a healthy running web process, **when** its database or cache becomes unreachable, **then** the health URL returns HTTP 503 with a generic response and returns to HTTP 200 after the dependency recovers.

### User Story 2 — Verify background execution (Priority P1)

As a Modora developer, I can verify that the application dispatches work through the local queue and that a separate worker executes it using the same shared cache.

**Independent test**\
Run the smoke command with a healthy worker and again with the worker stopped. Restore the worker and rerun the command.

1. **Given** a running backend and worker, **when** I run the smoke command, **then** the worker returns the unique value written by the calling process to the shared cache and the command exits successfully.
2. **Given** the worker is stopped, **when** I run the smoke command, **then** it exits nonzero within 30 seconds and reports that worker completion could not be verified.
3. **Given** a previous run succeeded or timed out, **when** I run the command again, **then** the check verifies a fresh value and leaves only short-lived probe data if cleanup is interrupted.

### User Story 3 — Restart and diagnose the local stack (Priority P2)

As a Modora developer, I can stop and restart the stack without losing database data and resolve common configuration failures from the development guide.

**Independent test**\
In a disposable local project, insert a synthetic database marker, tear down the stack with the ordinary stop command, bring it back up, and read and remove that marker. Separately, attempt startup with a missing required setting and with an occupied web port.

1. **Given** a running stack with a small synthetic record, **when** I use the documented stop and startup commands, **then** the same record is available and migrations are still current.
2. **Given** a required local setting is missing, **when** I start the stack, **then** startup rejects the configuration and identifies the setting without displaying secret values.
3. **Given** the selected web port is occupied, **when** I start the stack, **then** I can diagnose the bind error and restart using an alternate local port without resetting the database.

### Edge Cases

- Repeating startup against an already migrated database leaves its data intact.
- The database, cache, and broker stay inside the local runtime network. The web port binds to loopback.
- A successful web health response indicates web, database, and cache readiness. Worker execution is checked by the smoke command.
- Runtime checks use synthetic values and need no customer data or third-party service credentials.

## Requirements

### Functional Requirements

- **FR-001** The repository MUST provide a documented clean-checkout procedure using reproducibly resolved dependencies and local service images. It MUST start the backend without requiring host installations of the application language or backing services.
- **FR-002** Startup MUST apply Django migrations against local PostgreSQL before starting the web process or worker. The migration step MUST be repeatable on the same persisted database. Failure MUST block both processes and be visible to the developer.
- **FR-003** The local web health URL MUST report HTTP 200 when the web process can reach PostgreSQL and the shared cache, and HTTP 503 with a generic response when either check fails. Dependency probes and startup waits MUST be bounded.
- **FR-004** The runtime MUST use Redis for the shared application cache and to broker work to a separate Celery worker. The smoke check MUST use a newly generated synthetic value, require execution by that worker, and clean up or expire its temporary data.
- **FR-005** The worker smoke command MUST provide a clear success or failure result. With the worker stopped, it MUST exit nonzero within 30 seconds. After the worker is restored, a fresh run MUST succeed.
- **FR-006** Ordinary stop and restart MUST retain PostgreSQL data. The development guide MUST cover startup, smoke checks, logs, stop and restart, and recovery from missing configuration, unavailable dependencies or port conflicts.
- **FR-007** The repository MUST provide a safe local configuration template. Required secrets MUST come from ignored local configuration and stay out of tracked files, image layers, health responses and troubleshooting output. By default only the loopback web port is published.
- **FR-008** Acceptance MUST exercise the real local services from a clean project and record the environment, commands and outcomes, including successful startup, dependency failure, worker failure and restart persistence.

## Success Criteria

### Measurable Outcomes

- **SC-001** One clean-checkout run using the development guide starts the web slice within a five-minute readiness window after images are built or pulled, returns HTTP 200 on the local health URL, and reports zero unapplied migrations. [FR-001–FR-003]
- **SC-002** A smoke request returns its unique probe value from a separate worker within 30 seconds under healthy conditions. The same check exits nonzero within 30 seconds with the worker stopped, then passes after the worker is restored. [FR-004–FR-005]
- **SC-003** One synthetic database record survives one ordinary teardown and startup in the same local project. [FR-002, FR-006]
- **SC-004** A failed migration blocks startup. Loss of either backing service changes a running web health check from HTTP 200 to 503, and restoration returns it to 200. Missing settings and port collisions each produce actionable diagnostics without exposing secrets. The default project publishes only its loopback web port. [FR-002–FR-003, FR-006–FR-008]

## Assumptions and Scope

- The initial acceptance environment is macOS arm64 with Docker Compose. Initial dependency downloads require network access.
- P0.01 supplies the domain and public identifier conventions. P0.02 establishes the default internal key type without introducing product models or data migrations. [Domain model](../../docs/domain-model.md)
- PostgreSQL is the durable local store. Cache data and smoke results are disposable. Scheduled work and its Celery Beat process belong to the first feature that needs scheduling.
- This item covers backend runtime only. React is P0.03. CI, the dedicated integration database and staging are P0.04. Product identity, authorization, tenant data, public business APIs and webhooks belong to their feature specs. [Feature roadmap](../../docs/roadmap.md)
