# Acceptance Quickstart — P1.07 Module Entitlements and Limits

Run from the repository root after implementation. Use only synthetic workspaces and grants in the repository's disposable local environment.

```sh
python3 -m unittest apps.workspaces.tests.test_entitlement_policy
bash scripts/verify-backend.sh
pre-commit run --all-files
```

| Criterion | Required evidence |
| --- | --- |
| SC-001 | Verify explicit enabled access, disabled and absent grants, an unknown key, and grants belonging to another workspace. Exercise an authorization failure through a test-only caller and assert it performs no entitlement lookup or usage read. Verify exact typed denials and known dependency failure. |
| SC-002 | Verify zero allowance, an exact-boundary addition, a multi-unit addition beyond the limit, and a limit lowered below retained usage. Include an enabled unmetered module and wrong-method cases. Confirm the callback receives the same workspace ID, runs once only after a valid grant, and counts only its records. Check database uniqueness and invalid module or limit shapes. |
| SC-003 | On real PostgreSQL, run two additions against the final unit with separate connections and bounded coordination. Pause the first after writing one synthetic usage row while holding the entitlement lock. Confirm the second contender hits that row lock before it can count, then observes the committed usage and fails with `PlanLimitReached`. Verify a forced rollback releases the unit, a committed grant disablement prevents a later addition, and a held grant for workspace A does not block workspace B. |
| SC-004 | Migrate a test database seeded at `workspaces.0001_initial` with workspace, owner membership, provisioning receipt and events. Verify equality of preserved records, no entitlement rows and no migration drift. Exercise creation, discovery, GET and PATCH settings, event attribution, exact create replay, and a workspace that still has zero grants. Run existing P1.04–P1.06 regressions through the backend harness. |

Place the synthetic usage model in `apps/workspaces/tests/test_entitlement_concurrency.py`. Define it in an isolated test app registry in `TransactionTestCase`, with an indexed UUID workspace field. Create and drop its table with `connection.schema_editor()` in the owned test database. Scope all fixture counts by workspace. Use worker-local database connections and close them after joining workers. Prefer barriers and explicit lock checks over timed guesses. Keep the usage table outside normal models and migrations.

For the final slot test, have the first worker hold after the synthetic insert and start a second worker running the actual capacity check. Capture both backend PIDs, then poll `pg_blocking_pids(second_pid)` from the test connection with a bounded deadline. Require the first worker's PID in the result before releasing it. The contender's usage callback must not have run by then. Release the first worker in a `finally` block and verify the contender reads the winning commit and fails at the new usage count. Cover rollback and disablement with synthetic mutations to the same entitlement row and usage table.

Record the revision, local environment, commands, and SC-001–SC-004 outcomes in the [project status ledger](../../docs/project-status.md#p1--identity-and-tenancy). This is an application contract acceptance run. Browser and Developer API acceptance for optional modules belongs to the specs that expose their actions.
