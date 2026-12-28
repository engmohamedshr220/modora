# P9.02 Deal, Pipeline, and Activity Contract

## Authority and transport

These private `/v1` routes follow the existing Origin, CSRF, request ID, Vary, no-store, localized Problem Details, and credential conventions. The session channel selects the workspace with the existing workspace header. The Bearer channel derives it from the active credential. Body or query data cannot select a tenant.

| Route | Method | Session permission | Bearer scope | Purpose |
| --- | --- | --- | --- | --- |
| `/v1/pipeline` | GET | `deals:read` | `deals:read` | Read the default or saved workspace pipeline. |
| `/v1/pipeline` | PUT | Owner with `pipeline:write` | `pipeline:write` | Replace the complete open-stage configuration. |
| `/v1/leads/{lead_id}/deal` | POST | `deals:write` | `deals:write` | Convert a visible lead once. |
| `/v1/deals` | GET | `deals:read` | `deals:read` | Browse deals and filter by stage. |
| `/v1/deals/{id}` | GET | `deals:read` | `deals:read` | Read deal detail. |
| `/v1/deals/{id}/stage` | PATCH | `deals:write` | `deals:write` | Move a deal to an eligible stage. |
| `/v1/deals/{id}/activity` | GET | `deals:read` | `deals:read` | Read bounded scoped activity. |

All operations require the CRM entitlement. Owners, receptionists, and providers can read. Owners and receptionists can create and move visible deals. Pipeline administration is owner-only in the dashboard and can be delegated to an active owner-managed workspace credential with `pipeline:write`. A Bearer credential's organizational scope remains workspace-wide. Its scopes are independent, and P9.01's `crm:read` and `crm:write` continue to grant lead access only. Lead conversion requires deal-write authority and applies the existing Lead visibility rule.

An absent or invisible target returns generic `404 not_found`. An active caller without the operation permission gets `403 permission_denied`, with target visibility checked first for a scoped session caller and credential scope checked before target lookup for Bearer. Disabled CRM returns `403 entitlement_required` to a workspace-authorized caller. Missing and invalid authentication use the existing channel responses. Recheck authentication, scope, role or credential permission, entitlement, and target visibility inside the transaction before any write or replay. Existing CRM admission budgets apply to each attempt before taking database locks. Limits are workspace 240 reads or 120 writes per 60 seconds, caller 120 or 30, and trusted source 300 or 120. Return `429 rate_limited` with `Retry-After` on throttling and `503 service_unavailable` with the existing retry guidance on a dependency outage.

Use existing strict JSON parsing, with a maximum UTF-8 request body of 8 KiB for conversion and movement and 128 KiB for full pipeline replacement. Reject unknown fields, duplicate fields, malformed JSON and unsupported content types through the shared problem format. Cursor strings are bounded to 1024 characters.

## Write preconditions and retries

All three writes require an `Idempotency-Key` under the existing Integrations format and retention rules. For pipeline replacement and movement require one strong `If-Match: "vN"` header. Missing If-Match returns `428 precondition_required`; malformed, weak, wildcard, or multiple tags return `400 validation_error`. Pipeline accepts version zero; Deal revisions start at one.

Use workspace, actor channel and caller ID, operation, and key to identify the stored idempotency result. Include the method, canonical concrete resource route, normalized payload and applicable expected version in the fingerprint. Reusing an attempt key with different resource, intent or revision returns `409 idempotency_key_reused`. An in-progress duplicate returns `409 idempotency_in_progress` with retry guidance. Return the original status, technical receipt, and original ETag and Location where applicable after rechecking current access. Mark such responses with `Idempotent-Replayed: true`. For a valid replay compare against the original request fingerprint before checking whether that request's version is now stale. For a new attempt a stale revision returns `412 precondition_failed`.

A current-revision no-op may complete its idempotency receipt and produces no new version, state, activity, audit entry, or event. All write receipts contain technical values only. Use GET to refresh the current representation after applying or replaying a write. Rejected writes leave no completed receipt.

## Pipeline representation and update

`GET /v1/pipeline` returns `{version, stages}` and an ETag. An uninitialized workspace returns the virtual default at version zero. A read never persists configuration. A deal conversion can initialize the same default at version zero. The first material configuration update advances to version one whether or not conversion initialized it.

| Code | English | Arabic | Kind |
| --- | --- | --- | --- |
| `qualified` | Qualified | مؤهلة | open |
| `proposal` | Proposal | عرض | open |
| `negotiation` | Negotiation | تفاوض | open |
| `won` | Won | رابحة | won |
| `lost` | Lost | خاسرة | lost |

The default open positions are 0, 1, and 2. Pipeline DTO fields are `code`, `label_en`, `label_ar`, `kind`, `state`, and `position`. Return active open stages by position, then Won and Lost, then archived stages in ascending code order. The position is null for terminal and archived stages.

`PUT /v1/pipeline` uses operation `crm.pipeline.update` and accepts `{stages: [...]}` with every existing open stage and any new open stages. Each item has exactly `{code, label_en, label_ar, state, position}`. Codes use 1–48 lowercase ASCII characters matching `[a-z0-9]+(?:-[a-z0-9]+)*`. Codes are immutable and never reused. New stages start active. Both labels are NFC-normalized, trimmed, 1–80 characters, and exclude control, format and surrogate characters and strings matching the workspace credential token format. Both labels remain unchanged for any stage submitted as archived. A restored stage can be renamed in the same request.

Reject duplicate or omitted codes, unknown states, changes to fixed outcomes, a total exceeding 50 open stages including archived stages, and invalid labels or order with `400 validation_error`. Active positions must be unique and equal `0..n-1`; archived positions must be null. The configuration must retain at least one active open stage. The independent Won and Lost outcomes never appear in the request. Archive checks consider all workspace deals, including deals assigned to archived organizational scopes. If one or more requested archival transitions are occupied, return `409 stage_occupied` with only the lexically first occupied stage code in the problem extension `stage_code`. An unchanged configuration produces no new version. Respond `200` with `{version}` and its ETag; fetch the current full configuration with GET.

## Deal conversion

`POST /v1/leads/{lead_id}/deal` uses operation `crm.deals.convert` and accepts exactly `{title}`. Title is NFC-normalized, trimmed, single-line, and 1–160 characters. Reject control characters, unpaired surrogates and Unicode line or paragraph separators. Return `201` with `Location: /v1/deals/{id}`, ETag `"v1"`, and receipt `{id, workspace_id, lead_id, version, created_at, updated_at}`. Create the Deal in the first active open stage. It inherits the lead's workspace, branch, department, and assignee references as they exist under lock. Conversion leaves the Lead unchanged.

Current lead and deal visibility is required for an existing conversion, including replays. With an existing visible Deal a distinct key returns `409 deal_already_exists` and only its ID in the problem extension `deal_id`. A hidden lead or deal is indistinguishable from a missing target. For a new conversion, the lead's branch and department references must be valid and active. For an otherwise visible lead whose organizational references fail that check return `409 lead_scope_inactive`. Subsequent organization archival leaves the stored Deal scope intact. An actor with current scope covering that Deal may still view and move it.

## Deal DTO and reads

Deal list and detail items contain `id`, `workspace_id`, `lead_id`, `branch_id`, `department_id`, `assignee_membership_id`, `title`, `stage_code`, `version`, `created_at`, and `updated_at`. Resolve localized stage labels against the pipeline response. Deal detail supplies the Deal ETag for the movement precondition.

Existing lead detail GET keeps its established body and ETag, and adds the relative `Link: </v1/deals/{id}>; rel="related"` header when the caller simultaneously has lead access, deal-read access, and visibility of the linked deal. Omit the header if any condition fails. Extra deal access or its absence does not change the Lead write precondition. Existing lead operation scopes continue to govern access to Lead detail. The Deal links back to its source lead subject to lead-read access.

`GET /v1/deals` accepts optional `stage`, `limit`, and signed `cursor`. Unknown stages and unknown or duplicate query parameters return `400 validation_error`. Known archived stages can be filtered and return an empty page. Sort by `(created_at DESC, id DESC)`; the cursor binds the endpoint, workspace, caller identity and ActorScope, and normalized stage filter. Return `{next, previous: null, results}` with default limit 25 and maximum 100. Read at most limit + 1 result rows. The activity collection accepts only `limit` and `cursor`. It uses the same shape and bound, ordered by `(occurred_at DESC, id DESC)`, with the cursor also bound to the deal. Scope and pagination use a constant number of queries per page. Pagination is a live view of the authorized dataset. Verify traversal over an unchanged dataset has no duplicate or missing rows.

Activity DTO fields are `id`, `kind` (`created` or `stage_changed`), `from_stage_code`, `to_stage_code`, `actor_type`, `actor_id`, `request_id`, and `occurred_at`. `from_stage_code` is null for creation. History contains technical stage codes and remains valid after label changes and archival.

## Stage movement

`PATCH /v1/deals/{id}/stage` uses operation `crm.deals.move_stage` and accepts exactly `{stage_code}`. The code must exist; invalid or unknown codes return `400 validation_error`. A current revision may target any active open stage or `won` or `lost`. Targeting an archived stage or moving from a terminal stage to another known stage returns `409 invalid_state_transition`. A current-stage request at the current revision is a no-op. A material movement advances the Deal version once. Respond `200` with receipt `{id, version, stage_code, updated_at}` and its ETag.

## Event and audit contract

Register version-one event types `deal.created`, `deal.stage_changed`, and `pipeline.updated` in Integrations. Use the standard envelope for workspace, actor channel and ID, request ID, occurrence time, signatures, delivery retry and outbox.

- `deal.created` uses `{object: "deal", id, lead_id, version, stage_code}`.
- `deal.stage_changed` uses `{object: "deal", id, version, from_stage_code, to_stage_code}`.
- `pipeline.updated` uses `{object: "pipeline", version, changed_fields}`. Use the sorted subset of `stages` when codes are added, `labels` when existing labels change, `order` when the ordered active code list changes, and `state` when existing stage states change.

Workspaces audit uses the same action names and technical metadata keys as event data except `object`, plus `actor_type` to identify the technical actor stored by the existing audit interface. Validate the per-action shapes and values before persistence. Audit and events exclude title, contact data, assignee data, user email, notes, and stage labels. Persist exactly one private DealActivity for creation and for each material movement. Commit state, applicable activity, audit, outbox and receipt together. Failure in any write rolls back the operation.

## Dashboard behavior

Use the existing workspace shell and transport. Link visible deals from `WorkspaceLeads` and expose conversion to deal writers. The deals screen provides stage filtering, bounded next page, deal detail, native-button stage selection and activity paging. Owners have an editor for bilingual stage labels, addition, keyboard reorder, archive and restore. Save using the current pipeline ETag, retain the attempt key on a recoverable transport failure, and show an occupied or stale response with a reload path. Keep separate query keys by authority context. Clear deal, lead and staff data on an authority or entitlement denial and ignore responses from requests started under an earlier workspace, entitlement or scope epoch. Apply local English and Arabic messages and CSS logical properties for RTL/LTR.
