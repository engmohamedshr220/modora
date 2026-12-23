# Implementation Tasks — Workspace Module Entitlements and Limits

**Feature** P1.07 · **Branch** `011-module-entitlements`

[Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [Application contract](contracts/application.md) · [Quickstart](quickstart.md)

Follow the phases in order. A `[P]` task can run alongside another marked task in the same phase once both prerequisites are complete.

## Phase 1 — Setup

- [X] T001 Confirm P1.06, the Workspaces migration baseline, and the disposable test gate in `apps/workspaces/application/permissions.py`, `apps/workspaces/migrations/0001_initial.py` and `scripts/verify-backend.sh`. **Prerequisites:** none. **Done when** the P1.06 application and tests are present and `bash scripts/verify-backend.sh` records the baseline. Record any pre-existing failures separately.

## Phase 2 — Shared foundation

- [X] T002 Add framework-free tests in `apps/workspaces/tests/test_entitlement_policy.py` for [Domain Policy](plan.md#domain-policy). **Prerequisite:** T001. **Done when** cases cover both supported codes, an unknown and case-altered code, null and invalid limits, zero and upper bound limits, booleans, invalid quantities, exact cap and cap exceeded. The tests pass after T003 with `python3 -m unittest apps.workspaces.tests.test_entitlement_policy`.
- [X] T003 Implement the constants and pure policy in `apps/workspaces/domain/entitlements.py` per [Domain Policy](plan.md#domain-policy). **Prerequisite:** T002. **Done when** `python3 -m unittest apps.workspaces.tests.test_entitlement_policy` passes using no Django setup or database.
- [X] T004 Add `WorkspaceEntitlement` in `apps/workspaces/models.py` using the fields and exact constraint names from the [data model](data-model.md#workspaceentitlement). **Prerequisite:** T003. **Done when** the model allows one grant per workspace and module, defaults to disabled, and requires a valid module-specific limit even when disabled.
- [X] T005 Add `apps/workspaces/migrations/0002_workspaceentitlement.py` for the model. **Prerequisite:** T004. **Done when** the migration depends on `0001_initial`, consists of table and constraint creation, and the backend gate reports no migration drift or data backfill.
- [X] T006 [P] Add database constraint tests in `apps/workspaces/tests/test_entitlements.py`. **Prerequisite:** T005. **Done when** PostgreSQL rejects a duplicate workspace/module pair, an unknown module, null or negative Service Catalog limits, and non-null Professional Profile limits. It accepts zero and the largest permitted limit, distinct modules in one workspace and the same module in different workspaces.
- [X] T007 [P] Add `EntitlementRequired` and `PlanLimitReached` in `apps/workspaces/application/ports.py` as plain transport-neutral exceptions with no workspace or allowance data. **Prerequisite:** T005. **Done when** both can be imported by the Workspaces application and instantiated without data. Reuse the existing `Unavailable` outcome.

**Blocking checkpoint.** Complete T002–T007. Run `python3 -m unittest apps.workspaces.tests.test_entitlement_policy` and `bash scripts/verify-backend.sh`. Require the policy tests, PostgreSQL constraints and migration drift check to pass.

## Phase 3 — User Story 1 · Use an enabled module

**Independent test.** An authorized owner passes for an enabled module grant in their workspace. The same request with an absent, disabled, unknown or wrong-workspace grant fails consistently. Covers FR-001, FR-002, FR-005 and SC-001.

- [X] T008 Implement `require_module_access` in `apps/workspaces/application/entitlements.py` using the [module-access contract](contracts/application.md#module-access). **Prerequisites:** T003, T005 and T007. **Done when** unknown codes fail without querying, known codes use a single scoped lookup, enabled grants must have valid limit shape, and access failures raise `EntitlementRequired`. Map operational and interface errors through the existing Workspaces database failure handler.
- [X] T009 Extend `apps/workspaces/tests/test_entitlements.py` with the access matrix, query count and guard ordering. **Prerequisites:** T006 and T008. **Done when** tests cover enabled grants in both supported modules, disabled or missing and cross-workspace grants, unknown codes, and a grant disabled after a successful check. Use a test-only caller that checks the current Identity session and existing P1.06 owner permission first. Verify failed authority performs no entitlement lookup. Inject a dependency failure to verify `Unavailable`.

**Blocking checkpoint.** Complete T008–T009 and run `bash scripts/verify-backend.sh` for SC-001.

## Phase 4 — User Story 2 · Stay within the service limit

**Independent test.** The scoped check permits an addition at the exact cap. In PostgreSQL, two authorized additions competing for the final unit commit exactly one row. Covers FR-003, FR-004, FR-005 and SC-002–SC-003.

- [X] T010 Implement `require_module_capacity` in `apps/workspaces/application/entitlements.py` per [Limited additions](contracts/application.md#limited-additions). **Prerequisite:** T008. **Done when** it rejects calls outside a transaction, validates the trusted inputs, locks the current scoped grant before evaluating its state and limit, and invokes the same-workspace usage callback once only for a valid enabled grant. At the boundary it returns `None`, above it raises `PlanLimitReached`, and an operational or interface failure maps to `Unavailable`. Leave persistence and the transaction boundary with the consumer.
- [X] T011 Extend `apps/workspaces/tests/test_entitlements.py` for capacity outcomes. **Prerequisites:** T009 and T010. **Done when** tests cover an exact-boundary addition, insufficient capacity for a multi-unit addition, zero and lowered caps, wrong-workspace grants, disabled grants, missing transaction, an unmetered module passed to the capacity check, invalid requested units, an invalid usage result and a usage dependency failure. Assert callback count, exact workspace argument and no callback on invalid grant. Use a `TransactionTestCase` where needed to test calling outside a transaction.
- [X] T012 Add the test-only usage model and final-slot race in `apps/workspaces/tests/test_entitlement_concurrency.py` following [Quickstart](quickstart.md). **Prerequisite:** T011. **Done when** real PostgreSQL shows the second worker blocked on the first worker's entitlement lock before any usage read. The first writer then commits and the second receives `PlanLimitReached`. The final scoped count is one and worker connections and the synthetic table are cleaned up.
- [X] T013 Add rollback coverage in `apps/workspaces/tests/test_entitlement_concurrency.py`. **Prerequisite:** T012. **Done when** a synthetic addition rolled back after a successful capacity check and usage insert leaves no record. The next transaction can add that same unit successfully.
- [X] T014 Add grant change and tenant isolation tests in `apps/workspaces/tests/test_entitlement_concurrency.py`. **Prerequisite:** T013. **Done when** the consumer waiting on a grant disabled by a competing transaction fails with `EntitlementRequired` before reading usage, and an addition for workspace B completes while workspace A's grant row remains locked. Verify each resulting count is scoped to its workspace and every thread releases its connection.

**Blocking checkpoint.** Complete T010–T014 and run `bash scripts/verify-backend.sh` against real PostgreSQL for SC-002 and SC-003.

## Phase 5 — User Story 3 · Keep core workspace access available

**Independent test.** Existing and new workspaces use setup, discovery and settings with zero optional grants. An exact replay still returns its original receipt after a settings edit. Covers FR-006 and SC-004.

- [X] T015 [P] Add an upgrade test to `tests/test_migration_upgrade.py` that starts at `workspaces.0001_initial`, creates a synthetic workspace with its owner membership and receipt, and records normal create and settings events before upgrading. **Prerequisite:** T014. **Done when** upgrade preserves the seeded records and stored response, creates zero entitlement rows, reports no pending migrations, and restores the latest schema via the existing cleanup helper.
- [X] T016 [P] Add `apps/workspaces/tests/test_entitlement_compatibility.py` for empty-grant core compatibility. **Prerequisite:** T014. **Done when** a signed-in account provisions a workspace, discovers it, reads and edits settings, and retries the creation request with the same key and inputs. Verify latest settings, original receipt body, actor attribution, one update event and zero granted modules. Keep P1.06 hidden workspace behavior covered by the existing regression suite.

**Blocking checkpoint.** Complete T015–T016 and run `bash scripts/verify-backend.sh` for SC-004 and the P1.04–P1.06 regressions.

## Phase 6 — Verification and evidence

- [X] T017 Run the full [quickstart](quickstart.md), including `pre-commit run --all-files`, and update the P1.07 ledger in `docs/project-status.md`. **Prerequisites:** T015, T016 and the Phase 5 checkpoint. **Done when** the working revision, local environment, exact commands and results for SC-001 through SC-004 are recorded. Record any hosted or staging evidence separately if available.

## Dependencies and implementation strategy

- Start with module access. T006 and T007 can run after T005 in parallel. T008 and T009 deliver the access decision and prove it with actor and workspace scope.
- Execute T010 through T014 in order. The shared locked grant and synthetic test fixture provide the basis for the limit and rollback cases.
- T015 and T016 can run in parallel after the capacity checkpoint. T017 follows both. Local acceptance requires all three stories, including compatibility for baseline workspaces with no optional grants.
