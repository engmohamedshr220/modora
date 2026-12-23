# Implementation Plan: Workspace Locale, Currency and Time Zone

**Feature** P1.05 · **Branch** `009-workspace-settings` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Add a bilingual settings editor to the existing private Workspace page. Resolve settings through the active owner membership and reuse the already-persisted defaults. Protect writes with the version the owner reviewed, then commit the change and `workspace.updated` in one transaction. Keep P1.04 creation and exact replay compatible.

## Technical Context

**Language/Version**: Python 3.12 and TypeScript in the existing React application.  
**Primary Dependencies**: Existing Django, PostgreSQL, Redis, React, Vite and Playwright. No new dependencies.  
**Storage**: Existing PostgreSQL workspace, membership and integration event records. Redis write admission. No new migration or backfill.  
**Project Type**: Modora modular monolith and private web dashboard.  
**Scope and performance**: Two methods on the existing planned current-workspace URL. One indexed, scoped workspace lookup after session resolution for a read. A write locks one workspace and one owner membership after the identity lock and inserts at most one event.  
**Verification**: Disposable PostgreSQL/Redis gate, browser fixtures, live Chromium, and the isolated reviewer proxy. Hosted P0.04 delivery acceptance remains separate.

## Constitution Check

The Spec Kit constitution is a template. Use the actual [repository instructions](../../AGENTS.md), [coding restrictions](../../MODORA_CODING_RESTRICTIONS.md), [layer responsibilities](../../docs/architecture.md#layer-responsibilities) and [contract conventions](../../docs/contract-conventions.md).

| Gate | Design check |
| --- | --- |
| Ownership and layers | Workspaces owns defaults and owner scoping, Identity resolves and locks platform sessions, Integrations owns event recording. HTTP entry points call workspace application use cases through wiring. |
| Isolation | Each access validates the live session, requested workspace, owning account and active owner membership. Browser state is private and in memory. |
| Consistency | A short PostgreSQL transaction rechecks authorization and compares the prior version under locks before saving. Event failure rolls back the edit. Redis admission precedes locking. |
| Compatibility | Existing provisioning defaults, receipts, events and owned lookup keep their P1.04 contract. |
| Verification | Real PostgreSQL concurrency and rollback tests, browser coverage in both directions and staged routing through an owned local stack. |

The gates also pass at design review. The feature adds no new service, general RBAC layer, payment logic, or delivery worker.

## Project Structure

### Planning artifacts

[Research](research.md) · [Data model](data-model.md) · [Browser API](contracts/browser-api.md) · [Browser UI](contracts/browser-ui.md) · [Event](contracts/workspace-updated-event.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)

### Implementation paths

| Layer | Planned paths and responsibilities |
| --- | --- |
| Workspace domain | `apps/workspaces/domain/settings.py` owns supported values and pure validation for supplied defaults. Keep `apps/workspaces/domain/provisioning.py` and `apps/workspaces/models.py` on their existing contracts. |
| Workspace application | `apps/workspaces/application/settings.py` owns scoped reads, the update transaction and workspace versions. `apps/workspaces/application/ports.py` adds the write admission interface and settings outcomes for authorization, stale state and multi-field validation. Reuse `workspace_body`, `timestamp` and the existing lock/identity interfaces. |
| Integrations | `apps/integrations/application/events.py` adds `record_workspace_updated` using the existing event schema and application transaction guard. Preserve `record_workspace_created`. |
| Workspace infrastructure and wiring | `apps/workspaces/infrastructure/rate_limits.py` uses `modora/redis_admission.py` for settings budgets. `modora/settings.py` holds settings-specific limits. `apps/workspaces/bootstrap.py` binds identity, admission, lock timeout and integrations to the use cases. |
| Browser API | `apps/workspaces/api/settings_views.py` translates GET/PATCH requests and maps application outcomes. Use `apps/workspaces/api/{urls,transport,serializers}.py` for route, checks, bounds and localized problems. `apps/identity/api/session_transport.py` opts only the exact settings path into scoped-header handling, response metadata and CSRF error delegation. |
| Dashboard | `frontend/src/workspaces/{api.ts,WorkspacePage.tsx,WorkspaceSettings.tsx}` handles scoped requests and settings display inside the existing authority generation lifecycle. `frontend/src/i18n/messages.ts` supplies bilingual labels and feedback. Use the existing Vite proxy prefix. |
| Private proxy and verification | `deploy/staging/nginx.conf` adds one exact proxy location. `tests/test_staging_contract.py` and `scripts/verify-staging-local.py` verify it. New settings tests live in `apps/workspaces/tests/test_settings*.py` and `frontend/tests/workspace-settings.spec.ts`. Extend `frontend/scripts/workspace-live.mjs` under the existing `--workspace` local harness. |

## Read and write ordering

1. The settings read resolves the live account with `current_account_id`. Select the workspace by requested UUID and owner account, with an active owner membership existence predicate scoped to the same pair. If no row matches, return the same not-found outcome for every hidden case. Return the shared workspace representation with its version. GET does not call Redis.
2. For PATCH, resolve the live account and validate authorized scope using the same selector. Validate the submitted choices. Admit the write via Redis before opening a transaction. Charge one attempt to the 30-per-60-second account/workspace budget and the 120-per-60-second trusted-source budget. Use `modora:workspaces:settings:v1` as the namespace and settings-specific digests for the composite scope and trusted source, following the existing adapter pattern. Return the largest remaining exhausted window, or fail closed on Redis unavailability. P1.04 keeps its keys and budgets.
3. Open an outermost atomic block. Set the existing two-second transaction-local lock timeout, resolve `locked_account_id` and require the same account as before admission. Lock the workspace row filtered by its ID and owner ID, then the owner membership filtered by workspace, account, role and active status. Missing locked scope returns not found. This lock order serializes authorized edits and orders writes with logout and password reset. No Redis, provider or browser calls occur in this block.
4. Compare the exact expected version with the locked workspace's version before diffing fields. On mismatch report a stale edit. If there is no change, return the existing representation and version. Otherwise update only changed fields and `updated_at` according to the data model, then record the update event in the same atomic block. Return the committed snapshot after the transaction exits. The version comparison supplies the no-duplicate guard for retries, including an edit that is later reverted.
5. A database lock timeout returns retryable 503 after rollback, with a one-second retry hint. Identity may wrap the underlying database exception, so inspect its chained cause when mapping the PostgreSQL lock-timeout status. Known dependency and connection failures return 503, and unexpected failures return sanitized 500. Both rollback and no-op preserve the stored version and generate no event.

## Browser and release boundaries

Use the existing account workspace route and creation flow. Discover the workspace via the owned endpoint, then request the scoped settings snapshot. Keep snapshot, draft, and in-flight request state tied to the page's current authority generation. A save interrupted by network loss or revalidation first reconciles via a fresh GET. [Browser UI contract](contracts/browser-ui.md)

The current workspace URL and event schema are ready for P2.08 integration. P1.05 exposes the session-only contract and records the event locally. General RBAC, entitlement resolution, audit history, Developer API authentication, published OpenAPI and signed delivery belong to their roadmap phases. [Feature roadmap](../../docs/roadmap.md)
