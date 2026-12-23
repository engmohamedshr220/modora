# Feature Specification — P0.04 CI, Migrations, and Isolated Staging

**Feature branch** `004-ci-isolated-staging`\
**Created** 2026-12-22\
**Status** Ready for planning\
**Roadmap** [P0.04 Engineering baseline](../../docs/roadmap.md#p0--engineering-baseline)

## User Scenarios & Testing

### User Story 1 — Verify changes from a clean checkout (P1)

As a contributor, I want automated results for each proposed change so I can fix build and test failures before it reaches the default branch.

**Independent test** Run the required checks on a clean source revision without local files, caches, or development services. Repeat with an intentional check failure and inspect the result.

1. **Given** a revision of the baseline, **when** continuous integration (CI) runs from a clean checkout, **then** it installs the locked dependencies, validates and builds the backend and bilingual shell, and reports both smoke and test results against that revision.
2. **Given** a required check fails or cannot complete, **when** a maintainer reviews the run, **then** it is ineligible to merge, and the report identifies the failing check and provides diagnostics with credentials withheld.

### User Story 2 — Verify migrations on the application database engine (P1)

As a backend contributor, I want to check that a fresh database can migrate and that an existing schema can upgrade while preserving data, so later domain changes have a reliable integration test baseline.

**Independent test** Migrate an empty integration database, then separately exercise an upgrade from a prior schema state containing a synthetic record. Run a database transaction test and repeat the verification with a migration that fails.

1. **Given** an empty database allocated to the run, **when** migration checks complete, **then** all checked-in migrations are applied, no model changes lack migrations, and an integration test verifies committed data using the application's database engine.
2. **Given** an older schema with synthetic data, **when** the migration path is exercised, **then** the target schema is reached, the expected record remains readable, and reapplying the same migration set completes with zero additional migrations.
3. **Given** a migration fails or the expected database is unavailable, **when** verification runs, **then** it identifies the failure, refuses to pass the database gate, and leaves other runs and environments untouched.
4. **Given** two overlapping runs, **when** each writes its own synthetic record and one run ends, **then** neither can read the other's record and the remaining run keeps its database.

### User Story 3 — Verify a candidate in private staging (P2)

As a maintainer, I want to rehearse startup and check a specific candidate in staging so I can verify the baseline without affecting local development, CI, or production.

**Independent test** With maintainer authorization, select a candidate that passed CI, start it in staging, and record the resulting revision, migration and smoke outcomes. Repeat with invalid staging configuration and a failed smoke check.

1. **Given** a successful CI result and authorized staging access, **when** a maintainer runs the rehearsal, **then** staging identifies the same source revision, applies migrations, and demonstrates backend health, a completed background worker probe, and a built shell that can switch from English to Arabic and back.
2. **Given** access has not been granted, **when** someone tries to initiate the rehearsal or open the staging application, **then** access is denied.
3. **Given** that staging configuration is missing or a migration fails, **when** a rehearsal is attempted, **then** the failure is visible, the candidate is withheld from staging readiness, and the run uses no other environment's configuration.
4. **Given** that startup and migration succeed but a smoke check fails, **when** the rehearsal is recorded, **then** the failed check and candidate revision are visible and the candidate is withheld from staging readiness until a rerun passes.

### Edge Cases

- A cancelled or incomplete required check supplies no passing result. Evidence for an earlier revision cannot satisfy checks for the current candidate.
- A schema change with no matching migration and a migration that fails during execution each produce a distinct, actionable failure.
- A cancelled or failed integration run relinquishes its test resources without removing or reusing another run's data.
- A CI run without staging credentials can complete its checks. Missing staging credentials prevent a staging rehearsal.

## Requirements

### Functional Requirements

- **FR-001** CI MUST validate the current revision of a proposed change from a clean checkout using locked dependencies. Required checks MUST cover backend build, linting and formatting, frontend formatting, linting, type checking and build, the automated bilingual browser suite, database integration tests, and backend health and worker smoke checks.
- **FR-002** Required checks MUST report outcomes for the exact revision checked. A failure, cancellation, or missing required result MUST withhold merge eligibility. Diagnostics MUST identify the failed check and withhold secrets.
- **FR-003** Database verification MUST reject model changes without a corresponding migration, apply committed migrations to an empty database, and exercise an upgrade from a prior schema state with synthetic data. The upgrade MUST preserve expected data, and a second application of the same migration set MUST perform zero additional migrations.
- **FR-004** Integration tests MUST run against the application's database engine and demonstrate transaction behavior with a committed write visible from an independent connection and a rolled-back write absent. Each run MUST have a dedicated disposable database and credentials confined to its test environment. Success, failure and cancellation MUST lead to cleanup of that run's test resources. A database connection or migration failure MUST fail the database gate.
- **FR-005** Staging MUST use its own configuration, credentials, database, cache, background job queue, and storage wherever the candidate needs those resources. It MUST use synthetic data only. Only authorized maintainers MAY initiate a staging rehearsal, and only authorized reviewers MAY open the staging application. The rehearsal MUST reject configuration that points to resources outside the designated staging environment before attempting to use them.
- **FR-006** A staging rehearsal MUST identify the same source revision as a passing CI run and apply migrations before the candidate can start serving. It MUST record backend health, successful completion of a background worker probe, and the English and Arabic shell smoke check. Missing configuration, migration failure, or a failed smoke check MUST withhold staging readiness and identify the failed step.
- **FR-007** The development guide MUST explain how to reproduce the required checks, identify the test and staging targets, run a staging rehearsal with authorization, inspect failures, and record the revision and outcomes as project evidence.

### Key Entities

- **Candidate revision** — The exact source revision associated with a set of required check results and any staging rehearsal.
- **Integration test database** — A disposable database scoped to one verification run, with its own schema state, synthetic data, and access credentials.
- **Staging rehearsal** — An authorized attempt to start a candidate in private staging and record migration, startup, and smoke outcomes.

## Success Criteria

### Measurable Outcomes

- **SC-001** One clean-checkout run completes every required check for its revision. A run with one intentionally failed check and another with one required result cancelled or missing both withhold merge eligibility and identify the check at issue. (FR-001–FR-002)
- **SC-002** Verification demonstrates one empty-database initialization, one prior-schema upgrade preserving a synthetic record, zero pending migrations on rerun, one visible committed write, and one absent rolled-back write. A missing migration and a failing migration each fail the gate. (FR-003–FR-004)
- **SC-003** Two overlapping integration runs observe zero records written by each other. After a successful run, a failed run, and a cancelled run, each test database is removed and zero other environments are changed. (FR-004)
- **SC-004** One authorized staging rehearsal records the CI-verified revision, successful migrations, and all three smoke outcomes. Attempts to start the rehearsal and open the staging application without access are both denied. Missing or wrong-environment configuration, a failed migration, and a failed smoke check each withhold readiness. A reviewer can find the candidate and check outcomes using the development guide. (FR-005–FR-007)

## Assumptions

- The verified P0.02 runtime and P0.03 bilingual shell supply the baseline. The project requires PostgreSQL for database integration tests. A synthetic schema fixture can exercise upgrade behavior until product migrations exist.
- The initial staging target is private and repeatable. The hosting arrangement and access mechanism are planning decisions. Production deployment, production data, and production credentials are outside this feature.
- This feature verifies engineering infrastructure. Product UI, Developer API operations, outbound webhooks, and business entitlements belong to later specs. The existing shell and runtime health check act as smoke targets.
