# Implementation Plan: Assign Sales Follow-ups

**Feature**: `059-sales-follow-ups` (P9.03) | **Branch**: `057-lead-capture` (shared P9 implementation branch) | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Add a CRM-owned, deal-linked Follow-up aggregate and an assigned-work queue. Assignment and completion use current workspace role and branch/department authority; due instants use the workspace time zone; material mutations atomically write the follow-up, deal activity, workspace audit, integration event, and durable retry receipt. Deliver session and explicitly scoped credential APIs and a bilingual queue plus deal-detail entry.

## Technical Context

- **Runtime**: Python 3.12, Django 5.2, PostgreSQL; React, TypeScript and Vite.
- **Persistence**: CRM owns Follow-up and activity history. PostgreSQL constraints, row locks and durable caller-scoped idempotency protect writes. Existing Redis admission runs before transactions. No new service, cache, Celery task or external provider is needed.
- **API**: Existing `/v1` transport, errors, strong ETags, signed bounded cursors, session and Bearer auth. Add only the follow-up credential scopes and HTTP routes required by this spec.
- **Time**: API accepts workspace-local wall time, the caller's workspace-zone identifier and an optional UTC offset for repeated wall times. The application resolves it using `zoneinfo` against the current workspace zone. Nonexistent wall times fail validation; ambiguous times require one of the valid offsets. Persist only the resulting UTC instant. Reads expose the UTC instant and current workspace zone; the UI formats the same instant in that zone.
- **Pagination/performance**: Default page size 25, maximum 100. Queue cursors bind workspace, caller scope, status/assignee/deal filters and ordering. Use bounded `select_related` for deal, stage, and membership; never fetch the full queue or perform per-row membership queries.
- **Verification**: PostgreSQL `TransactionTestCase` for locks and concurrency, CRM/API/permission and tenant tests, OpenAPI/staging contracts, frontend gates, Playwright and disposable local staging.
- **External calls**: No synchronous provider delivery. Outbox insertion is transaction-bound and delivery is scheduled only after commit.

## Architecture and Constitution Check

The Spec Kit constitution remains an uncustomized template. Repository `AGENTS.md` and [architecture layer responsibilities](../../docs/architecture.md#layer-responsibilities) are authoritative.

| Gate                       | Design                                                                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| -------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| DDD ownership              | CRM owns `FollowUp`, its pure lifecycle and due-time rules, use cases, scoped selectors and API. Workspaces remains authoritative for memberships, permissions, organization scope, timezone and audit persistence. Integrations remains authoritative for credentials, idempotency, events and webhook delivery.                                                                                                                                                                                   |
| Layer boundaries           | `apps/crm/domain/follow_ups.py` contains pure validation/transitions and wall-time resolution. `apps/crm/application/follow_ups.py` coordinates authority, transactions, assignee eligibility, selectors, audit/events and retries. API views/serializers translate requests only. `apps/crm/bootstrap.py` wires existing application services. Models and migrations remain at app root.                                                                                                           |
| Authorization              | Reuse CRM entitlement and `resolve_crm_deal_scope`/`ActorScope`; add `follow_ups:read`, `follow_ups:write`, and `follow_ups:complete` to server-side session permission and credential-scope registries. Providers can complete only their own currently eligible visible assignments. Owner/receptionist writers can assign, edit, reassign, complete or cancel visible work. Every lookup/replay is re-authorized and hidden IDs return 404.                                                      |
| Cross-module ownership     | Call public Workspaces application interfaces to read current workspace time zone, list/validate CRM assignees against the Deal's workspace/branch/department, resolve permissions, and record audit. Call Integrations idempotency/event interfaces. Do not import Workspaces models into CRM or expose CRM state through Workspaces selectors.                                                                                                                                                    |
| Tenant and scope isolation | Scope every Follow-up query through its workspace and owning Deal, then apply the current actor scope to the Deal's immutable branch/department. Signed cursors bind that same authority and all filters. Keep the assignee membership FK as historical identity; resolve current eligibility separately and display only a safe unavailable label.                                                                                                                                                 |
| Transaction and retries    | Admit before opening a transaction. Lock in `Workspace/actor authority -> Deal -> FollowUp -> assignee Membership` order, rechecking current authority and target eligibility while locks are held. Require `Idempotency-Key` for create and material changes and `If-Match` for updates/resolution. Write state, activity, audit, outbox and completed retry receipt in the same transaction. No-op/replay adds no history or event. No Redis, broker or network call occurs while locks are held. |
| Privacy                    | Keep title and due details out of audit/event/activity metadata. Events contain only action, Follow-up UUID, Deal UUID, revision and technical actor identity. API error/cursor responses do not reveal inaccessible memberships or deals.                                                                                                                                                                                                                                                          |
| UI/accessibility           | Reuse workspace shell, bilingual message patterns, native controls, current `ActorScope`/entitlement bootstrap and existing design tokens. Stitch references are in [design.md](design.md). Include keyboard operation, RTL/LTR, responsive queue, denial, unavailable assignee, stale conflict, empty and loading states.                                                                                                                                                                          |
| Scope                      | No new module entitlement or staff role. No reminder delivery, recurrence, calendar sync, standalone task board, bulk operation, permanent deletion, or customer-facing API.                                                                                                                                                                                                                                                                                                                        |

No constitution deviation requires complexity tracking.

The UI gets the workspace zone from the existing authorized workspace-settings DTO; it never derives a deadline from the browser machine zone or lets an operator submit another workspace zone. If the setting changed while the form was open, `workspace_time_zone_changed` triggers a settings refresh. On `ambiguous_local_time`, show the two valid offset choices with localized UTC labels and resubmit the selected one. A gap returns an actionable field error.

## Project Structure

```text
apps/crm/
├── models.py                          # FollowUp and deal activity constraints
├── migrations/0003_follow_ups.py
├── domain/follow_ups.py               # states, validation, local-time resolution
├── application/follow_ups.py          # use cases, authority, transactions, selectors
├── api/follow_up_views.py             # HTTP adapter
├── api/serializers.py                 # request parsing additions
├── api/urls.py
├── bootstrap.py
└── tests/                             # domain, API, policy, paging and concurrency
apps/workspaces/
├── domain/permissions.py              # read/write/complete permissions
├── application/permissions.py         # permission resolution
├── application/settings.py            # current workspace time-zone selector
├── application/crm_assignees.py       # eligible Deal-scope staff
└── tests/                             # role and scoped permission coverage
apps/integrations/
├── domain/credentials.py              # follow-up scope bits
├── domain/webhooks.py                 # follow-up events
└── models.py, migrations/              # widened scope mask if required
frontend/src/workspaces/
├── followUpApi.ts
├── WorkspaceFollowUps.tsx
├── WorkspaceDeals.tsx                  # deal-linked follow-up summary and entry
├── WorkspacePage.tsx
└── WorkspaceCredentials.tsx
frontend/src/i18n/messages.ts
frontend/src/styles.css
frontend/tests/workspace-follow-ups.spec.ts
frontend/tests/workspace-follow-ups-live.spec.ts
tests/test_openapi_contract.py
tests/test_staging_contract.py
tests/crm_staging_fixture.py
scripts/verify-staging-local.py
deploy/staging/nginx.conf
```

## HTTP Contracts

- `GET /v1/follow_ups`: bounded earliest-due-first open list by default; filters `status=open|completed|cancelled`, session-only `assigned_to=me`, optional authorized `assignee_membership_id`, and optional `deal_id`; supports signed `limit`, `cursor`, `next`, `previous`.
- `POST /v1/deals/{deal_id}/follow_ups`: create from a visible deal. Body: `title`, `assignee_membership_id`, `due_local` (`YYYY-MM-DDTHH:mm`), `time_zone`, and optional `utc_offset_minutes`. Requires `Idempotency-Key`.
- `GET /v1/deals/{deal_id}/follow_ups`: bounded history/list for one visible deal with the same filters and ordering.
- Follow-up changes also use the existing `GET /v1/deals/{deal_id}/activity` history. Append one technical action entry per material action and preserve P9.02's newest-first `(occurred_at DESC, id DESC)` order and signed paging.
- `GET /v1/follow_ups/{id}`: private detail, current safe assignee availability and strong `ETag`.
- `PATCH /v1/follow_ups/{id}`: edit open title, assignee and/or due time, or transition `open -> completed|cancelled`. Requires `If-Match` and `Idempotency-Key`. Terminal states are immutable.
- Read body returns `id`, `deal_id`, `title`, `assignee_membership_id`, safe `assignee_label`, `assignee_available`, `due_at` (UTC), `workspace_time_zone`, `status`, derived `is_overdue`, `version`, and timestamps. It does not return contact data.
- The deal follow-up assignee selector is `GET /v1/deals/{deal_id}/follow_up_assignees`; it returns a bounded, paginated set of active same-workspace memberships who cover the Deal's organization scope and are visible to the current actor. It reuses the existing CRM assignee interface and its private membership email label for workspace operators, never for event/audit/activity payloads.
- Add OpenAPI operations, error codes, API credential scope choices and webhook subscription choices for `follow_up.created`, `follow_up.updated`, `follow_up.completed`, and `follow_up.cancelled`.

## Data and State Rules

- `FollowUp` stores UUID, workspace, deal, title, assignee membership, UTC due instant, status, positive version, created/updated timestamps, resolved timestamp and technical creator identity. Deal/workspace and assignee references are protected; the deal is immutable after creation.
- Status transitions are `open -> completed` and `open -> cancelled`. No transition leaves a terminal state. Overdue is derived as `status == open and due_at <= now`, never persisted.
- Create, material edit, reassign, reschedule, complete and cancel each append one `DealActivity` with a technical action, Deal/Follow-up IDs and correlation metadata only. A combined update of several fields is one activity/event/audit/revision.
- Assign/reassign validates an active owner/receptionist/provider membership in the same workspace, active organization membership, membership coverage of the Deal's immutable branch/department, and current caller visibility. Existing assignments remain historical when revoked or moved out of scope. Unavailable assignees are masked and marked unavailable; active authorized owner/receptionist can choose an eligible replacement.
- For a wall time, resolve candidates with `ZoneInfo`: zero valid instants => `nonexistent_local_time`; two => `ambiguous_local_time` with allowed offsets unless the request selects exactly one; one => resolve automatically. Request `time_zone` must equal the currently stored workspace zone or return `workspace_time_zone_changed`. Store UTC only.

## Story Phases and Verification Gates

1. **Foundations**: permissions/scopes, model/migration, domain lifecycle and due-time rules, public assignee validation, OpenAPI shapes. Run CRM domain, permission and migration drift checks.
2. **US1 assignment**: create + detail APIs, idempotency, atomic event/activity/audit, assignee selector, deal detail UI and tests. Run focused API and browser tests.
3. **US2 work queue**: bounded scoped selectors/cursors, status/assigned-to-me filters, due/overdue presentation, responsive bilingual queue and tests. Verify three pages, query bounds, hidden data and DST cases.
4. **US3 maintenance/resolution**: edit, reassign, reschedule, complete/cancel, ETags, role restrictions, concurrency/failure tests, denial/cache clearing. Run PostgreSQL `TransactionTestCase` contention tests and keyboard browser flows.
5. **Acceptance**: OpenAPI and Nginx contracts, disposable staging flow, full backend gate, frontend format/lint/typecheck/build, focused and full E2E, local staging, independent Sol review, and accurate docs/status.

## Known Risks

- Local times during timezone offset transitions require strict fold/gap handling in both API and accessible UI. Domain tests must use named zones with real historical transition dates.
- Provider completion must remain limited to their active, in-scope assignment even if a deal's stage or the workspace timezone changes.
- Cursors must bind the actor's current organization scope and filter set so a copied cursor cannot widen access.
- Activity, audit and event payloads must not copy action titles, assignee labels, due times or customer data.
