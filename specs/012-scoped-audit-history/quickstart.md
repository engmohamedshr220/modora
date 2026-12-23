# Acceptance Quickstart — P1.08

From the repository root, after implementation, run against the disposable PostgreSQL environment created by the backend harness.

```sh
python3 -m unittest apps.workspaces.tests.test_audit_policy
bash scripts/verify-backend.sh
pre-commit run --all-files
```

The backend harness includes `apps.workspaces.tests` and `tests.test_migration_upgrade`, checks migration drift, and exercises existing workspace and identity regressions. If new application files are still untracked, run `pre-commit run --files` with the changed Python paths explicitly so applicable hooks cover them. Use synthetic data in all tests.

| Criterion | Required evidence |
| --- | --- |
| SC-001 | Create a workspace through the usual use case. Check the creation entry against the workspace, membership, event timestamp and request ID. Replay with the same key and a different request ID. Extend the existing same-key and competing-key PostgreSQL races to assert exactly one committed audit row in the winning workspace. |
| SC-002 | Change two defaults alongside an unchanged third. Verify the sorted field names without their values. Cover a later reversal, settings reads, no-op, stale, validation and rate-limit failures. In the existing same-version race, assert one settings entry, with fields belonging to the winning write. |
| SC-003 | Patch the audit model's insert at its application call site to raise a Django database error in each mutation. Verify the caller gets `Unavailable` and the existing browser API returns a sanitized `503 service_unavailable`. For creation, compare workspace, membership, receipt, audit and event counts. For settings, check original values and revision plus zero additional event and audit rows. Inject a failure after the real audit insert in each workflow and assert the same rollback. Remove the fault and retry with the original key or settings version. |
| SC-004 | Create two workspaces with distinct memberships and update both. Assert exact scoped rows, metadata and field lists. Attempt a cross-workspace write, one with a revoked session, and one after membership authority is lost. Assert zero new rows. Call the internal writer with mismatched workspace and membership and prove zero inserts. |
| SC-005 | Seed historical records at `workspaces.0002_workspaceentitlement` with `integrations.0001_initial` in the migration test. Assert row values survive and the audit table starts empty. Save settings for a preexisting workspace and verify it gets a settings entry with no creation entry. Run existing browser API contract tests and P1.04–P1.07 regression suites in the backend harness. |

Use `TransactionTestCase` with independent connection handling and bounded coordination already provided by the provisioning and settings race tests. Reuse their fixtures for the first-writer/second-writer assertions and keep atomic rollback assertions outside the failed transaction. For the post-insert failure, inject it at receipt creation or before commit in the creation flow, and wrap the real settings audit writer then raise before its transaction exits.

Record the revision, local environment, commands and results for SC-001 through SC-005 in the [project status ledger](../../docs/project-status.md#p1--identity-and-tenancy).
