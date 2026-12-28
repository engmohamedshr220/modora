# Implementation Plan: Move Deals Through a Pipeline

**Feature**: 058-deal-pipeline (P9.02) | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Extend the existing `apps/crm` module with a versioned, workspace-specific pipeline, one-to-one lead conversion, scoped deal reads and movements, and private deal activity. Use the established Workspaces authority/audit and Integrations idempotency/outbox interfaces. Deliver the matching bilingual dashboard and dual session/Bearer APIs.

## Technical Context

- **Language / runtime**: Python 3.12, Django 5.2, DRF; TypeScript, React, Vite, React Query.
- **Persistence**: PostgreSQL owns schema and durable idempotency. Redis supports the existing shared admission service. Existing Integrations delivers webhooks after commit.
- **Verification**: Django tests on PostgreSQL, transaction/concurrency tests, OpenAPI and staging contract tests, frontend lint/typecheck/build and Playwright.
- **Page bound**: Default 25, maximum 100. Signed cursors bind workspace, caller scope, filters, and endpoint. Collection and history selectors issue a constant number of queries per page.
- **API compatibility**: Existing `/v1` session and Bearer transports and request/response conventions. New API credential scope bits are additive and keep all existing values stable.
- **UI**: Existing WorkspacePage shell and design system. A significant CRM pipeline view is new; use Stitch MCP for layout/design exploration before implementing it, then reuse established workspace controls and bilingual patterns.
- **Deployment**: Private local staging shell and existing runtime only. No production access or deploy.

## Constitution and Architecture Check

The Spec Kit constitution is an uncustomized template. The repository's [AGENTS.md](../../AGENTS.md) and [architecture layer responsibilities](../../docs/architecture.md#layer-responsibilities) are authoritative.

| Gate | Design decision |
| --- | --- |
| DDD boundaries | `apps/crm/domain/deals.py` owns pure stage, deal, revision, and input rules. `apps/crm/application/deals.py` and `pipeline.py` own authorization, scoped selectors, transactions, concurrency, idempotency, audit, and event coordination. CRM API translates transport only. |
| Ownership | CRM owns Pipeline, PipelineStage, Deal, and DealActivity. Lead remains CRM-owned. Workspaces owns Workspace, Membership, organization scope, role permissions, entitlement and audit persistence. Integrations owns credentials, idempotency persistence, events, and webhook delivery. |
| Tenant security | Reuse and extend public Workspaces authority interfaces. Scope each query by workspace and `ActorScope`; lock and recheck current authority. Bearer workspace comes from the credential. Conceal invisible UUIDs with the established 404 behavior. |
| Atomicity | Apply shared Redis admission before transactions. Lock caller authority in the existing order, then CRM rows as specified below. Commit entity changes, activity, audit, outbox event, and idempotency receipt together. External broker delivery remains `on_commit` through Integrations. |
| Concurrency | Database unique constraint on `Deal.lead_id`; row locking serializes conversion and deal stage moves; pipeline row lock and `If-Match` serialize configuration. Check active-stage occupancy under the same pipeline/workspace lock as archive. |
| Simplicity | One CRM pipeline per workspace and a full-replacement configuration command. A missing pipeline reads as the virtual version-zero default. Successful conversion or a material configuration change initializes persistence. |
| Verification | Unit rules, PostgreSQL transaction races, permission/tenant isolation, rollback injection, API contracts, bilingual UI, private same-origin staging and full relevant quality gates precede completion claims. |

All architecture gates pass. No constitution exception or stack change is required.

## Phase 0 — Research decisions

See [research.md](research.md) for transactional default seeding, stable stage codes, optimistic revisions, and caller-scoped durable idempotency with technical-only receipts for all writes.

## Phase 1 — Data model and contracts

See [data-model.md](data-model.md), [contracts/deals.md](contracts/deals.md), and the [Stitch design notes](design.md).

- `Pipeline`: workspace-owned primary key, revision, timestamps. The virtual default and the persisted default initialized by conversion share version zero. The first material configuration update advances to one.
- `PipelineStage`: workspace, immutable unique code, bilingual labels, kind (`open`, `won`, `lost`), open-stage position, state (`active`, `archived`). Won/Lost are reserved fixed system stages. Protect stage references and preserve archived rows.
- `Deal`: unique protected lead reference, workspace, copied branch/department and assignee references, title, current protected stage reference, revision and timestamps. Workspace and scope are immutable.
- `DealActivity`: workspace and deal references, event kind, from/to stage codes, actor type/ID, request ID, and timestamp. No title/contact/label values.
- Add explicit session role permissions and credential scopes for deal read/write and pipeline write. CRM entitlement remains the module gate.

## Phase 1 — Module boundaries and file layout

- CRM persistence belongs to `apps/crm/models.py` and `apps/crm/migrations/0002_deals_and_pipeline.py`. Pure title, stage, label and revision rules belong to `apps/crm/domain/deals.py` and `apps/crm/domain/pipeline.py`.
- CRM commands, scoped selectors and authorization belong to `apps/crm/application/deals.py`, `apps/crm/application/pipeline.py`, `apps/crm/application/authority.py`, `apps/crm/application/leads.py` and `apps/crm/application/ports.py`. `apps/crm/bootstrap.py` configures use cases with existing admission and idempotency adapters.
- CRM HTTP code translates existing channel authentication, request shapes and errors in `apps/crm/api/deal_views.py`, `apps/crm/api/pipeline_views.py`, `apps/crm/api/lead_views.py`, `apps/crm/api/serializers.py`, `apps/crm/api/transport.py` and `apps/crm/api/urls.py`. Views and serializers never import models, domain policies, or infrastructure.
- Workspaces owns permissions and audit in `apps/workspaces/domain/permissions.py`, `apps/workspaces/application/permissions.py`, `apps/workspaces/domain/audit.py`, `apps/workspaces/application/audit.py`, `apps/workspaces/models.py` and `apps/workspaces/migrations/0014_deal_pipeline_audit.py`.
- Integrations owns additional scopes and webhook event registrations in `apps/integrations/domain/credentials.py`, `apps/integrations/domain/webhooks.py`, `apps/integrations/models.py` and `apps/integrations/migrations/0017_deal_credential_scopes.py`. Use its existing public idempotency and event application interfaces.
- See [tasks.md](tasks.md) for exact dashboard and verification paths, migration prerequisites and commands.

## Lock order and transaction rules

1. Authenticate transport, derive workspace only from session workspace context or credential, resolve role/scope, entitlement and explicit permissions. Apply shared admission outside the transaction.
2. Start a short transaction. For sessions lock and revalidate the Identity session/account, then Workspace and Membership. For Bearer lock Workspace then revalidate the active credential under lock. Recheck entitlement, permissions and actor scope through public owner-module interfaces.
3. All writes hold the Workspace row lock before touching CRM. Read or lock Pipeline first if present, then the visible Lead for conversion, then the visible Deal where applicable. Stage rows are owned by Pipeline and written only under the same Workspace lock. Never lock a Deal or Lead before Workspace. Lead edits, organization archives and authority changes keep their existing order and synchronize through Workspace. An occupied-stage check uses a workspace-scoped existence query under this lock.
4. Check target visibility before reserving or replaying the durable key. In conversion, once a deal already exists, replay or conflict handling takes precedence over active target-organization validation. A same-key replay returns its earlier technical receipt with original response metadata. Evaluate revision against current data inside the new-attempt callback, so a completed replay survives a subsequent version advance. Fingerprint the expected revision as part of the request.
5. Only a successful new conversion or a material configuration change may materialize defaults. Validate the complete configuration and occupied-stage conditions before changing it. Conversion, movement and replacement write applicable state, activity, audit, outbox and receipt together. A no-op can store its technical receipt while producing no new version or side effects. Preserve the unique Lead relation as the final duplicate-conversion guard.
6. Never call Redis, a broker, or external I/O while holding DB locks. The Integrations event recorder schedules delivery after commit. Database/dependency exceptions are translated by the application boundary into existing unavailable outcomes.

## Frontend and API integration

- Reuse `leadApi`, `WorkspaceLeads`, workspace transport, permission bootstrap and plan access. Lead detail provides an additive related Link header to callers with both lead-read and deal-read access, preserving the existing Lead response body and ETag. The dashboard resolves the linked deal and exposes conversion only to deal writers.
- Add a pipeline board/list with stage filter and keyboard-operated move controls; no drag requirement. Deal detail includes original lead link and newest-first activity paging. Owners receive an explicit bilingual pipeline editor with validation, occupied-stage and stale-revision recovery.
- Keep separate query keys and clear deal/lead/staff-sensitive cache on denied authority or entitlement responses. Tag in-flight requests with the workspace/entitlement epoch and ignore stale completions.
- Update OpenAPI, credential scope UI, webhook subscription choices, staging Nginx policy, and the private local live fixture. Reuse CRM plan access and cover it in tests.

## Acceptance gates

Run story checks in [tasks.md](tasks.md), then the full applicable commands in [quickstart.md](quickstart.md). P9.02 remains incomplete until the DB migration, 488+ suite baseline plus new CRM cases, contract/staging checks, frontend gates and live bilingual flows pass; update verification and project status only with observed results.
