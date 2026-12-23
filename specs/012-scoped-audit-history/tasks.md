# Implementation Tasks — Scoped Audit History

**Feature** P1.08 · **Branch** `012-scoped-audit-history`

[Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [Application contract](contracts/application.md) · [Quickstart](quickstart.md)

Run phases in order. Tasks marked `[P]` can run alongside other marked tasks in the same phase after their listed prerequisites and the preceding phase checkpoint.

## Phase 1 — Setup

- [X] T001 Establish the local baseline with `scripts/verify-backend.sh`. **Prerequisite** none. **Done when** `bash scripts/verify-backend.sh` passes the current P1.04–P1.07 suite and reports zero migration drift. Record preexisting failures independently.

**Blocking checkpoint.** Complete T001 before changing the application.

## Phase 2 — Shared foundation

- [X] T002 [P] Add the action codes and pure `normalize_changed_fields` policy to `apps/workspaces/domain/audit.py`. Follow the [writer contract](contracts/application.md#audit-writers). **Prerequisite** T001. **Done when** the function accepts an iterable of allowed names, returns a sorted unique list, and raises `ValueError` on an empty list, unknown or case-altered names, or malformed elements.
- [X] T003 [P] Move `database_failure` to `apps/workspaces/application/database.py`. Update imports in `apps/workspaces/application/provisioning.py`, `apps/workspaces/application/settings.py` and `apps/workspaces/application/entitlements.py`. **Prerequisite** T001. **Done when** existing callers retain `Unavailable` and the PostgreSQL lock-timeout retry hint. Keep the named owner-constraint retry in provisioning.
- [X] T004 Add `WorkspaceAuditEntry` to `apps/workspaces/models.py` and create `apps/workspaces/migrations/0003_workspaceauditentry.py` using the exact fields, constraints and index in the [data model](data-model.md). **Prerequisite** T002. **Done when** the migration only creates the audit table, constraints and index, depends on `0002_workspaceentitlement`, and passes the backend drift check.
- [X] T005 Implement the two transaction-bound audit writers in `apps/workspaces/application/audit.py` per the [writer contract](contracts/application.md#audit-writers). **Prerequisites** T002–T004. **Done when** each call writes exactly one row with the supplied workspace and membership, matching timestamp and optional request ID. Reject missing transaction, unsaved objects, mismatched membership scope and invalid changed fields before inserting. Map insert failures through `database_failure`.
- [X] T006 [P] Add framework-free policy coverage in `apps/workspaces/tests/test_audit_policy.py`. **Prerequisite** T005. **Done when** `python3 -m unittest apps.workspaces.tests.test_audit_policy` passes for a singleton, duplicates, sorted multi-field input, and rejected empty, unknown, case-altered and non-string names.
- [X] T007 [P] Add writer and schema coverage to `apps/workspaces/tests/test_audit.py`. **Prerequisite** T005. **Done when** real PostgreSQL rejects unknown action codes and a second creation entry for one workspace, permits different workspaces and shared request IDs, and stores each action's exact shape. Assert zero insert on invalid scope, invalid fields, unsaved instances or missing transaction, and one insert with zero reads for a valid call. Use `TransactionTestCase` for the missing transaction case.

**Blocking checkpoint.** Complete T002–T007. Run `python3 -m unittest apps.workspaces.tests.test_audit_policy` and `bash scripts/verify-backend.sh`. Require a clean schema and passing writer tests.

## Phase 3 — User Story 1 · Attribute workspace creation

**Independent test.** The first successful setup appends one correctly attributed entry. Exact replay and losing requests append zero. Covers FR-001, FR-002, FR-003, FR-004, FR-005 and FR-006. Verify SC-001 and the creation portion of SC-003.

- [X] T008 [US1] Call `record_workspace_creation` from `apps/workspaces/application/provisioning.py` after the creation event and before the receipt. **Prerequisites** T005 and the Phase 2 checkpoint. **Done when** the audit call is inside the durable transaction only on the creation path and receives the new owner membership and original request ID. The receipt replay returns before the append.
- [X] T009 [P] [US1] Extend `apps/workspaces/tests/test_provisioning_contract.py` with creation and replay assertions and a forced audit insert failure. **Prerequisite** T008. **Done when** the accepted creation and exact replay keep the original receipt and one audit entry with the original request ID. An audit insert error produces a sanitized `503 service_unavailable`, no workspace, membership, receipt, event or audit, and an exact retry succeeds once.
- [X] T010 [P] [US1] Extend `apps/workspaces/tests/test_provisioning_concurrency.py` with audit counts in the same-key and competing-key races and rollback after a real audit insert. **Prerequisite** T008. **Done when** the existing race outcomes yield one creation audit entry in the winner's workspace. A forced receipt write failure after the audit insert rolls back all five records, and retrying the key commits them once.

**Blocking checkpoint.** Complete T008–T010 and run `bash scripts/verify-backend.sh` for SC-001 and the creation portion of SC-003.

## Phase 4 — User Story 2 · Attribute settings changes

**Independent test.** One committed settings update records exactly the changed names, including when same-version requests compete. Covers FR-001, FR-002, FR-003, FR-004, FR-005 and FR-006. Verify SC-002 and the settings portion of SC-003.

- [X] T011 [US2] Call `record_workspace_settings_change` inside the existing changed-settings block in `apps/workspaces/application/settings.py`, after the settings event. **Prerequisites** T005 and the Phase 3 checkpoint. **Done when** it uses the locked member, persisted workspace version, request ID and `changes.keys()`. Reads, validation failures, throttling, access denial, stale submissions and no-ops bypass the writer.
- [X] T012 [P] [US2] Extend `apps/workspaces/tests/test_settings.py` with changed-field attribution and zero-entry checks. **Prerequisite** T011. **Done when** a request with two changes and one unchanged value stores only the two sorted names, uses the saved timestamp and matching event request and member IDs, and a later reversal records a new change. Assert reads, no-op, stale, invalid and rate-limited requests append zero.
- [X] T013 [P] [US2] Extend `apps/workspaces/tests/test_settings_contract.py` with a forced audit insert failure. **Prerequisite** T011. **Done when** the existing browser contract returns a sanitized `503 service_unavailable`, settings and version are unchanged, no update event or audit entry survives, and a retry with the original version commits one of each.
- [X] T014 [P] [US2] Extend `apps/workspaces/tests/test_settings_concurrency.py` with audit assertions for same-version requests and rollback after a real append. **Prerequisite** T011. **Done when** independent PostgreSQL connections yield one entry with the winning write's fields. A fault after the real audit insert leaves previous settings and timestamps intact and no new audit or event. Retry with the same version commits once.

**Blocking checkpoint.** Complete T011–T014 and run `bash scripts/verify-backend.sh` for SC-002 and the settings portion of SC-003.

## Phase 5 — User Story 3 · Keep history private and scoped

**Independent test.** Two workspaces retain their own audit entries, and an upgrade preserves old data without fabricating historical entries. Covers FR-002, FR-003, FR-005, FR-006 and FR-007. Verify SC-004 and SC-005.

- [ ] T015 [P] [US3] Add isolation and payload assertions to `apps/workspaces/tests/test_audit.py`. **Prerequisites** T007 and the Phase 4 checkpoint. **Done when** two workspace histories contain only their own membership IDs and the exact approved metadata and field lists. A cross-workspace request shares the existing unknown-workspace response shape, and a revoked session or lost membership authority appends nothing. Verify changing membership status preserves attribution on earlier entries.
- [ ] T016 [P] [US3] Add the audit migration scenario in `tests/test_migration_upgrade.py`. **Prerequisites** T004 and the Phase 4 checkpoint. **Done when** upgrading from `workspaces.0002_workspaceentitlement` alongside `integrations.0001_initial` preserves historical workspace, membership, entitlement, receipt and event values and starts with zero audit rows. Verify a normal settings edit records one entry for a preexisting workspace without a creation entry. Restore the latest schema in the existing cleanup helper.

**Blocking checkpoint.** Complete T015–T016 and run `bash scripts/verify-backend.sh` for SC-004, SC-005 and P1.04–P1.07 regression coverage.

## Phase 6 — Acceptance and evidence

- [ ] T017 Run the full [quickstart](quickstart.md) and update the P1.08 row and evidence in `docs/project-status.md`. **Prerequisite** Phase 5 checkpoint. **Done when** the ledger records the working revision, exact local commands and SC-001–SC-005 results, including PostgreSQL and pre-commit checks.

## Dependencies and implementation strategy

- T002 and T003 can run in parallel after T001. T004 follows T002. T005 requires both the schema and the shared failure mapper. T006 and T007 can then run in parallel.
- The first increment is creation audit and replay through T010. T009 and T010 can run in parallel. Continue with settings through T014, where T012–T014 can run in parallel after T011.
- T015 and T016 can run in parallel after the settings checkpoint. The complete feature includes both mutations, tenant isolation and migration compatibility. T017 follows all three story checkpoints.
