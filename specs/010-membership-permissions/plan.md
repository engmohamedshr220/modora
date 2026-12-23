# Implementation Plan — Workspace Membership and Role Permissions

**Feature** P1.06 · **Branch** `010-membership-permissions` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Centralize the workspace role policy and use it in the existing owned workspace discovery and settings operations. Preserve the owner-only behavior from P1.05. Recheck membership under the existing settings write transaction so concurrent access changes govern the decision at the point of mutation.

## Technical Context

- **Language and runtime** — Python 3.12 and existing Django services. The existing React screen supplies the browser flow.
- **Dependencies** — Existing PostgreSQL, Redis and Playwright. P1.02 session resolution, P1.04 provisioning, and P1.05 settings and events. Zero added dependencies or schema changes.
- **Scope** — The settings read and write permissions and their three existing browser entry points. One indexed membership lookup after identity resolution for a settings read, one correlated discovery statement, and one scoped membership lock after the existing Identity and workspace locks for a settings write.
- **Verification** — Domain tests, scoped backend and API tests, real PostgreSQL transaction tests, and the existing browser fixture and live gates.

## Constitution Check

Use the [repository instructions](../../AGENTS.md), [coding restrictions](../../MODORA_CODING_RESTRICTIONS.md), [layer responsibilities](../../docs/architecture.md#layer-responsibilities), and [contract conventions](../../docs/contract-conventions.md) as the engineering gates. The Spec Kit constitution is a template.

| Gate | Design check |
| --- | --- |
| Layer boundaries | A pure domain function supplies role grants. The Workspaces application owns role, scope and transaction checks. Identity and Integrations are called through their application interfaces. |
| Tenant isolation | Every match requires both workspace and account IDs from the current request and verified session. Settings outside the caller's authority use the same hidden outcome. |
| Consistency | The settings write checks authority after locking Identity and workspace, then takes a scoped membership lock before comparing the version or recording an event. Redis admission runs before the transaction. |
| Compatibility | Use the current workspace models, routes, session rules, browser responses, receipt semantics and event envelope. |
| Design review | Keep the access predicate in one module-internal query, use existing indexes and run the full PostgreSQL and browser regressions. |

## Project Structure

| Path | Responsibility |
| --- | --- |
| `apps/workspaces/domain/permissions.py` | Define the exact strings for settings read and write permission and the owner role lookup. |
| `apps/workspaces/application/permissions.py` | Define the common scoped Membership queryset used by discovery, reads, and write authorization. |
| `apps/workspaces/application/provisioning.py` | Apply the shared read permission to the existing owned discovery annotation. |
| `apps/workspaces/application/settings.py` | Use the scoped membership query for GET, preflight PATCH and locked PATCH. Retain session resolution, admission, versioning and atomic event recording. |
| `apps/workspaces/tests/test_permissions_policy.py`, `apps/workspaces/tests/test_membership_permissions.py` | Verify pure grants, scoped lookups, bounded query counts and discovery/GET/PATCH contracts. |
| `apps/workspaces/tests/test_membership_permissions_concurrency.py` | Verify deterministically ordered membership changes versus saves with separate PostgreSQL connections. |
| `frontend/tests/workspace-settings.spec.ts` | Exercise localized access loss and stale response behavior through the existing page. |

The implementation concentrates backend changes in Workspaces domain and application code. Browser contracts, proxy configuration and middleware continue to serve the existing routes. The only business change record involved is the existing `workspace.updated` on committed settings edits.

## Execution Order

1. Implement the role table and shared scoped queryset. The [authorization contract](contracts/authorization.md#shared-workspaces-application-rules) defines the lookup and its permitted inputs.
2. Adopt the lookup in owned discovery and the current settings GET. Preserve the discovery result for no owned workspace and the existing hidden result for missing owner authority.
3. Adopt the lookup in the settings PATCH preflight. Validate values and admit the attempt before starting the existing durable transaction. Inside it, re-resolve Identity and check the preflight account match, lock the owned workspace, and lock the current granting membership. Before comparing the ETag or changing settings, deny a missing grant. Continue to use the locked membership as event actor and preserve the session and dependency exception mapping.
4. Verify hidden responses, newly effective membership state, and both membership-change and save orders. Run P1.04 and P1.05 compatibility checks through the acceptance commands.

## Planning Artifacts

[Research](research.md) · [Data model](data-model.md) · [Authorization contract](contracts/authorization.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)
