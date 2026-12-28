# Implementation Plan: Capture Sales Leads

**Feature**: 057-lead-capture (P9.01) | **Date**: 2026-12-27 | **Spec**: [Capture Sales Leads](spec.md)

## Summary

Add the CRM app as a layered part of the modular monolith. Deliver a dashboard section and shared session/Bearer API for creating, reading, editing, and assigning leads. Publish scoped audit records and transactional events. Treat subsequent deal and follow-up features as separate milestones.

## Technical Context

- Python 3.12, Django 5.2, DRF, PostgreSQL, Redis. React, TypeScript, Vite and React Query.
- Tests use Django integration and transaction tests on PostgreSQL, OpenAPI and staging policy tests, and Playwright with synthetic staging data.
- Use the existing same-origin workspace shell and transport helpers. Use Stitch for the new CRM area and check its patterns against the existing dashboard.
- Paginate with a maximum of 100 rows per request. Each collection has a constant number of queries per page. Keep the search filters in the contract narrow and indexed.
- CRM has one independently granted entitlement with no unit limit. Grant operations just enable the module. The feature adds no automatic grants or external network integration.

## Constitution Check

The repository constitution is still a template. Apply AGENTS.md and the architecture layer responsibilities as the operative project requirements. The design passes the following gates before implementation.

| Gate | Design |
| --- | --- |
| Layer boundaries | API imports application and wiring. CRM application owns DB work, uses public Workspaces, Identity and Integrations application interfaces. CRM domain is framework independent. |
| Data ownership | CRM owns prospects. Customer identity, workspace memberships, organizations, entitlements, credentials, audit entries and outbox stay in their existing apps. |
| Tenant authority | Authenticate the channel, enforce permissions and module access, then filter by workspace and organizational scope. Resolve active eligible assignees through Workspaces. |
| Writes | Rate limit before entering the transaction. Writes serialize with workspace authority changes and lock the specific lead for edits. Create replay and event/audit commit are atomic. |
| Browser and API | Both channels call the same service. Publish OpenAPI and cover English and Arabic with browser checks. |
| Acceptance | Run the gates in [quickstart.md](quickstart.md) before updating completion records. |

## Project Structure

- `apps/crm/apps.py`, `models.py`, `migrations/0001_lead.py` register and persist the Lead.
- `apps/crm/domain/leads.py` owns field normalization, validation, strong revision tag rules and contact invariants for create and merged change.
- `apps/crm/application/leads.py` owns scoped lead use cases, including admit/check authority, transactional idempotency, ETag comparisons, event and audit. `apps/crm/application/ports.py` defines channel DTOs, outcome and exception types, and admission interface. `apps/crm/infrastructure/rate_limits.py` adapts the shared Redis admission service. `apps/crm/bootstrap.py` binds the adapters.
- `apps/crm/api/lead_views.py` and `urls.py` own transport validation, channel preparation, and response mapping. Register the app, URLs, limits, OpenAPI, and staging route in `modora/settings.py`, `modora/urls.py`, `modora/api/openapi.py`, and `deploy/staging/nginx.conf`.
- `apps/workspaces/application/crm_assignees.py` exposes query and validation interfaces with scoped DTOs. Workspaces owns RBAC, plan access, and the corresponding audit action additions. Integrations owns the credential scope bits and webhook event allowlist.
- `frontend/src/workspaces/WorkspaceLeads.tsx` and `leadApi.ts` deliver the view and client. Mount in `WorkspacePage.tsx` for owners and active staff. Extend the Credential and Plan Access controls and localized strings. Keep shared dashboard layout and components.
- `apps/crm/tests/`, `tests/test_openapi_contract.py`, `tests/test_staging_contract.py`, and `frontend/tests/workspace-leads*.spec.ts` provide the gates. Include `apps.crm.tests` in `scripts/verify-backend.sh`.

## Authority and concurrency

1. Authenticate using Identity session transport or Integrations credential transport, requiring CSRF and allowed Origin for session writes. Bearer workspace scope comes exclusively from the credential. Reject ambiguous authentication using existing rules. Resolve an active readable membership and its current organization scope for session calls. Invalid actor organization scope fails closed.
2. Reject missing role/scope permissions and absent CRM entitlement. Apply shared Redis admission for both channels before the write transaction. Use a CRM namespace with per workspace, per workspace/caller, and per trusted source budgets. Dependency failures return the existing service-unavailable contract. For edit, keep hidden target lookup indistinguishable from missing, including with a read-only session.
3. Use the same lock order as existing operational writes. For session, revalidate the lock-protected session/account, then lock Workspace and actor Membership. For Bearer, lock Workspace and revalidate the active credential with the correct scope under lock. Recheck CRM entitlement and organization authority while holding the Workspace lock. Entitlement changes, membership scope updates and revocation follow the Workspace lock. For edit, select the visible Lead under row lock, compare `If-Match`, then validate the merged changes. If changing assignee, validate under the same workspace lock. Never perform Redis admission, broker calls or external I/O under these locks.
4. Create uses `IdempotencyService.run_atomic` after current authorization, inside the same transaction. Scope is workspace/caller/operation. Persist the reference receipt only. Compare canonical JSON fingerprints. Replays still check the target's current readable scope before returning the receipt. Keep create scope immutable so replay can recheck without ambiguity. No-op edits return the existing snapshot. For a material change, increment the revision once and write the lead, event and audit under the same transaction.
5. On create or edit assignment, resolve the assignee through Workspaces. Its effective scope must include the lead's organization scope. The picker must also restrict returned memberships to the caller's scope. A scoped writer sees members in the writer's branch and, where set, department, plus workspace-wide staff who can see the target. A department writer can also see branch-wide members of their own branch. A previously assigned membership remains listed by ID on the lead after revocation, and ordinary contact edits need not revalidate an unchanged assignment. Clearing or replacing it is allowed subject to current authority.

## Design and phase gates

- Decisions are in [research.md](research.md), persistence in [data-model.md](data-model.md), and channel, validation, pagination, events, and UI behavior in [contracts/leads.md](contracts/leads.md).
- Execute the ordered tasks with the story checkpoints. Complete the final acceptance gate, independent review and project documentation only after the implementation passes.
- Post-design check: the Lead schema, authority order, idempotent receipt, actor scope predicates, and verification plan meet the architecture gates. No stack changes or agent context additions are needed.
