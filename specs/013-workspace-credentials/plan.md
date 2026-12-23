# Implementation Plan — Workspace API Credentials

**Feature** P2.01 · **Branch** `013-workspace-credentials` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Integrations owns opaque workspace credentials, one-time secret delivery, and a private lifecycle journal. An active owner can issue, list, rotate and revoke credentials from the workspace dashboard. External clients can inspect their own credential. Existing workspace settings stay on their browser session path until P2.08 adds external access.

## Technical Context

- Use the existing Python 3.12, Django 5.2, PostgreSQL, Redis, React, TypeScript and Vite stack. No new dependencies.
- Use one additive Integrations migration. Auth resolves a unique verifier against the primary database. The list uses workspace-bound keyset pagination. Local writes serialize through the existing Workspaces authority lock order.
- Reuse the standard-library token and verifier pattern, Django 5.2 signing for list cursors, and the existing atomic Redis script. Sign cursor data with `Signer(salt="modora.api_credentials.cursor.v1")` using JSON, with no compression. Include only scope, direction and boundary fields.
- The initial product choices are owner-only management, two independent settings scopes, a 90-day lifetime and immediate rotation. Dedicated rate limits are local configurable defaults for this feature. Keep the P1 release gate in the roadmap even though planning and the additive schema do not require P1.08 code.
- Verify through existing browser and external HTTP entry points with synthetic credentials in local PostgreSQL and Redis. Exercise the bilingual dashboard in Chromium and preserve the private reviewer proxy.

## Constitution Check

Apply [AGENTS.md](../../AGENTS.md), the [coding restrictions](../../MODORA_CODING_RESTRICTIONS.md), the [layer responsibilities](../../docs/architecture.md#layer-responsibilities), and the [contract conventions](../../docs/contract-conventions.md). The Spec Kit constitution is a template.

| Gate | Design |
| --- | --- |
| Ownership and layers | Integrations owns policy, use cases and persistence. Identity confirms the session and Workspaces confirms owner authority through application interfaces. HTTP uses application results. |
| Tenant scope | Management reads and writes use the verified workspace. Bearer derives workspace from the authenticated row. The known-target and unknown-target failure shape is the same outside scope. |
| Secret handling | The verifier is the only persisted credential secret representation. Dashboard one-time display avoids caches and persistent storage. Private journal and operational logs carry no secret, verifier or original request body. |
| Concurrency and idempotency | Same-workspace writes serialize through existing authority locks. Issue and rotation use an atomic, tenant/account/action-scoped durable retry record. Exact replay returns safe current metadata as the P2.01 exception to same-body replay. |
| Resource limits | Bound JSON, header validation, list work and Redis admission before writes. Fail closed on Redis outage. No external I/O during a mutation transaction. |
| Compatibility | Keep browser settings and Integrations events compatible. Private lifecycle transitions have no outbound event. Add no credentials on migration. Retain the staging reviewer boundary. |

## Project Structure

| Path | Planned responsibility |
| --- | --- |
| `apps/integrations/domain/credentials.py` | Label and exact scope policy, mask conversion, expiry/status and transition rules. |
| `apps/integrations/models.py`, `apps/integrations/migrations/0002_workspace_credentials.py` | Add both models, checks, uniqueness and indexes. |
| `apps/workspaces/domain/permissions.py`, `apps/workspaces/application/permissions.py` | Add owner-only permission and return verified membership identity, with optional transaction-bound locks in current order. |
| `apps/integrations/application/credential_types.py` | Explicit principal, metadata, one-time result and typed failures. Exclude plaintext from automatic result representations. |
| `apps/integrations/application/credentials.py`, `apps/integrations/application/credential_auth.py` | Scoped list, management mutations and read-only self-authentication. |
| `apps/integrations/infrastructure/credentials.py`, `apps/integrations/infrastructure/credential_admission.py`, `apps/integrations/bootstrap.py`, `modora/settings.py` | Token verifier, cursor signer, Redis admission and application wiring. |
| `apps/integrations/api/credentials.py`, `apps/integrations/api/transport.py`, `apps/integrations/api/urls.py`, `modora/urls.py` | Bind concrete operations and apply credential HTTP and Problem Details contracts. |
| `apps/identity/api/session_transport.py` | Extend existing origin/CSRF and response handling for management paths without changing other browser routes. |
| `frontend/src/workspaces/credentialApi.ts`, `frontend/src/workspaces/WorkspaceCredentials.tsx`, `frontend/src/workspaces/WorkspacePage.tsx`, `frontend/src/i18n/messages.ts` | Dashboard entry point, bilingual list and lifecycle actions, transient secret display. |
| `frontend/vite.config.ts`, `deploy/staging/nginx.conf`, `tests/test_staging_contract.py`, `scripts/verify-staging-local.py` | Route normal development and reviewer entry points while preserving private staging authentication. |
| `apps/integrations/tests/`, `scripts/verify-backend.sh`, `tests/test_migration_upgrade.py`, `frontend/tests/workspace-credentials.spec.ts` | Add the acceptance coverage named in the handoff tasks. |

## Execution Order

1. Establish the baseline. Add domain rules, persistence, owner authority, infrastructure adapters and types.
2. Deliver owner issuance and list with bounded pagination and metadata-only replay.
3. Deliver bearer self-inspection, exact scope checks and shared rate limits.
4. Deliver rotation and revocation, verify concurrency and rollback, and connect all management actions to the bilingual dashboard.
5. Verify privacy, two-workspace isolation, migration, local routing and existing compatibility. Record evidence for all success criteria.

## Planning Artifacts

[Research](research.md) · [Data model](data-model.md) · [Application contract](contracts/application.md) · [HTTP contract](contracts/http.md) · [Browser contract](contracts/browser-ui.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)
