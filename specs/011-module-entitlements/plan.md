# Implementation Plan — Workspace Module Entitlements and Limits

**Feature** P1.07 · **Branch** `011-module-entitlements` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Add an explicit workspace entitlement record and two Workspaces application checks. A module access check requires the current workspace's valid enabled grant. A capacity check serializes additions through the same grant row and evaluates a usage count supplied by the consuming use case. Use Professional Profile and Service Catalog as the representative module codes. Apply no plan defaults or commercial limits. The existing core workspace flows remain available without optional grants.

## Technical Context

- **Runtime** — Python 3.12, Django and PostgreSQL. Use existing dependencies.
- **Storage** — One additive Workspaces migration. One row per workspace and supported module. The consuming domain owns its resource rows. No backfill, derived counter or cache.
- **Performance** — One scoped indexed grant query for module access, and one locked grant query plus one scoped aggregate for a limited addition. Release the lock with the short consuming transaction.
- **Dependencies** — P1.06 actor authorization for existing workspace flows. Future module use cases compose their own action authority with these checks. Check deployment gates through the existing local backend harness.
- **Acceptance** — Pure policy tests, PostgreSQL constraints and migration upgrade, two-connection capacity tests, and P1.04 through P1.06 regressions. No new browser surface.

## Constitution Check

Use the [repository instructions](../../AGENTS.md), [engineering restrictions](../../MODORA_CODING_RESTRICTIONS.md), [layer responsibilities](../../docs/architecture.md#layer-responsibilities), and [contract conventions](../../docs/contract-conventions.md). The Spec Kit constitution remains a template.

| Gate | Design check |
| --- | --- |
| Layer boundaries | The domain owns limit and grant rules. The Workspaces application owns entitlement queries. Callers use the application interface and own actor authorization, usage reads, transactions and business mutations. |
| Tenant isolation | Lookups and usage aggregation use the same previously authorized workspace ID. An unauthorized caller cannot observe module state. |
| Concurrency | A capacity check locks one grant per workspace and module until the consuming resource write commits or rolls back. Competing updates to enablement or limit use that row. |
| Compatibility | The migration creates an empty table. Core provisioning, settings and event behavior use their existing authority checks and data. |
| Verification | Use PostgreSQL for database constraints and race tests. Verify that concurrent attempts cannot exceed a synthetic limit or block a different workspace on their grant lock. |

## Project Structure

| Path | Responsibility |
| --- | --- |
| `apps/workspaces/domain/entitlements.py` | Define the two module constants, valid limit shapes, valid quantities and the pure capacity comparison. |
| `apps/workspaces/models.py`, `apps/workspaces/migrations/0002_workspaceentitlement.py` | Add the Workspaces grant model, scope uniqueness and supported module and limit constraints. |
| `apps/workspaces/application/ports.py` | Declare `EntitlementRequired` and `PlanLimitReached` as transport-neutral exceptions. Reuse `Unavailable` for dependency failure. |
| `apps/workspaces/application/entitlements.py` | Implement the unlocked module gate and the transaction-bound capacity gate. Keep database failures sanitized using the existing Workspaces database failure mapping. |
| `apps/workspaces/tests/test_entitlement_policy.py`, `apps/workspaces/tests/test_entitlements.py` | Verify policy, schema constraints, tenant isolation, caller ordering, and module and limit outcomes. |
| `apps/workspaces/tests/test_entitlement_concurrency.py` | Verify PostgreSQL concurrency, rollback and grant disablement using a test-only scoped usage model. |
| `tests/test_migration_upgrade.py`, `apps/workspaces/tests/test_entitlement_compatibility.py` | Verify additive migration, no default grants, and preserved workspace setup and settings contracts. |

## Domain Policy

Define `PROFESSIONAL_PROFILE = "professional_profile"` and `SERVICE_CATALOG = "service_catalog"`. Provide `is_known_module(module_code)`, `has_valid_unit_limit(module_code, unit_limit)`, `validate_requested_units(requested_units)` and `exceeds_unit_limit(current_usage, requested_units, unit_limit)`. The last function validates nonnegative integer usage and applies the sum comparison for an already validated finite limit. Treat booleans as invalid quantities. Use the domain's `SERVICE_CATALOG` constant to identify the sole metered module at the application boundary.

## Execution Order

1. Add the pure module policy, persistence constraints and application outcomes against the [data model](data-model.md).
2. Implement the module gate and test the access matrix and failure ordering before adding limits.
3. Implement the capacity gate. Use the existing Workspaces database failure mapping for operational or interface failures in both grant and usage reads. Keep the transaction, usage mutation and any durable replay or event in the consuming use case. Follow the [lock and usage rules](contracts/application.md#limited-additions).
4. Prove capacity, rollback, grant disablement and workspace isolation on real PostgreSQL. Verify the previously implemented core workspace operations against both existing and newly provisioned records.
5. Run the local acceptance commands and record each success criterion. Future plan management and optional module workflows adopt this contract when their specs define their actors, records, and commercial eligibility.

## Planning Artifacts

[Research](research.md) · [Data model](data-model.md) · [Application contract](contracts/application.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)
