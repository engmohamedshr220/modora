# Implementation Plan — Scoped Audit History

**Feature** P1.08 · **Branch** `012-scoped-audit-history` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Record private, workspace-scoped audit entries for the two existing workspace mutations. Append one entry in each successful creation or settings transaction, using its verified owner membership, persisted timestamp and request correlation ID. Store changed field names for settings and keep the existing integration event as a separate record. Start with an empty table and capture new changes to both existing and newly created workspaces.

## Technical Context

- **Runtime** — Python 3.12, Django, PostgreSQL, and the repository's existing test harness. The feature adds no dependency.
- **Write budget** — One additional indexed insert inside each successful mutation, with zero additional read queries for audit. Reuse provisioning and settings locks and keep external I/O outside the transaction.
- **Scope** — Workspace-wide creation and settings actions only. Workspace audit recording uses the verified membership supplied by the mutation and needs no optional entitlement.
- **Interfaces** — Workspaces application writers only. Existing HTTP endpoints and events retain their contracts. P1.08 has no audit HTTP endpoint, browser surface, webhook or delivery task.
- **Verification** — Pure field policy tests, PostgreSQL schema and upgrade checks, application and browser API regression tests, and independent PostgreSQL connections in the existing race tests.

## Constitution Check

The Spec Kit constitution is a template. The active gates come from [AGENTS.md](../../AGENTS.md), the [coding restrictions](../../MODORA_CODING_RESTRICTIONS.md), the [layer responsibilities](../../docs/architecture.md#layer-responsibilities), and [contract conventions](../../docs/contract-conventions.md).

| Gate | Design review |
| --- | --- |
| Module and layer boundaries | Workspaces owns its audit relation and caller-side transactions. A pure domain policy fixes the allowed audit field names. The application validates the supplied scope and inserts the audit row. HTTP continues to delegate to the existing application use cases. |
| Tenant scope and authority | Creation uses the new workspace and its new owner membership. An update uses its authorized workspace and locked owner membership. Enforce matching workspace IDs before the insert. |
| Transaction and retry safety | Workspace mutation, Integrations event, audit and any provisioning receipt commit together. Existing provisioning and settings concurrency rules prevent replay and stale-write duplication. |
| Privacy and resources | An entry contains a closed metadata set, at most three field names, and no values or request content. The indexed workspace reference supports future scoped access. |
| Compatibility | One additive migration creates an empty table. The feature preserves old records, responses, entitlement behavior and integration events. PostgreSQL tests cover migration, rollback, isolation and races. |

## Project Structure

| Path | Planned responsibility |
| --- | --- |
| `apps/workspaces/domain/audit.py` | Define action codes and a pure `normalize_changed_fields(changed_fields)` policy returning sorted unique allowed names as a list or raising `ValueError`. |
| `apps/workspaces/models.py`, `apps/workspaces/migrations/0003_workspaceauditentry.py` | Define and migrate the [audit entry](data-model.md#workspaceauditentry). |
| `apps/workspaces/application/database.py` | House the existing database failure mapper so the writer and current callers can use it directly. |
| `apps/workspaces/application/audit.py` | Provide the two fixed-shape [writers](contracts/application.md#audit-writers). |
| `apps/workspaces/application/provisioning.py`, `apps/workspaces/application/settings.py` | Append in the committed-action branches of existing transactions. |
| `apps/workspaces/application/entitlements.py` | Import the existing failure mapper from its new location. |
| `apps/workspaces/tests/test_audit_policy.py`, `apps/workspaces/tests/test_audit.py` | Cover audit field policy, persistence, call guards, attribution and tenant isolation. |
| `apps/workspaces/tests/test_provisioning_concurrency.py`, `apps/workspaces/tests/test_settings_concurrency.py` | Verify the audit outcome of existing races and add rollback and retry coverage. |
| `apps/workspaces/tests/test_provisioning_contract.py`, `apps/workspaces/tests/test_settings_contract.py` | Verify sanitized browser API failures on audit storage failure. |
| `tests/test_migration_upgrade.py`, `docs/project-status.md` | Verify additive upgrade from P1.07 and record evidence. |

## Execution Order

1. Add the audit field policy, model, migration and shared database failure mapping. Verify constraints and writer preconditions before wiring either workflow.
2. Wire provisioning and verify creation, exact replay, concurrent setup and all-or-nothing retry.
3. Wire settings and verify changed-field attribution, no-ops, stale submissions and rollback.
4. Verify unauthorized and cross-workspace requests, payload limits and upgrade compatibility. Run the existing backend and quality gates and record each acceptance outcome.

## Planning Artifacts

[Research](research.md) · [Data model](data-model.md) · [Application contract](contracts/application.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)
