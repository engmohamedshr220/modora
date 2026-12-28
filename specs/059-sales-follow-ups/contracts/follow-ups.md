# P9.03 Follow-up API Contract

All routes are under `/v1`. Session callers use the current workspace context; Bearer callers use only the workspace attached to the credential. Every read and replay resolves current CRM entitlement and scope. An inaccessible resource returns the same `404 not_found` as an absent resource.

## Create

`POST /v1/deals/{deal_id}/follow_ups`

Required headers: `Idempotency-Key`. Optional `X-Request-ID` follows existing transport rules.

```json
{
  "title": "Call about the proposal",
  "assignee_membership_id": "<uuid>",
  "due_local": "2027-01-11T09:30",
  "time_zone": "Africa/Cairo",
  "utc_offset_minutes": 120
}
```

`utc_offset_minutes` is required only when the wall time has two valid instants and must match exactly one. A normal wall time resolves automatically. A nonexistent wall time returns `422 nonexistent_local_time`; an unresolved overlap returns `422 ambiguous_local_time` and its two allowed offsets. If `time_zone` no longer equals the workspace's current zone, return `409 workspace_time_zone_changed`. Success is `201`, the same safe representation below, and `ETag: "v1"`. A same-key/same-fingerprint retry returns the original receipt with `Idempotent-Replayed: true`; key reuse with a different fingerprint is `409 idempotency_key_reused`.

## Queue and Deal history

`GET /v1/follow_ups?status=open&assigned_to=me&assignee_membership_id=<uuid>&deal_id=<uuid>&limit=25&cursor=<opaque>`

`status` defaults to `open`. `assigned_to=me` is session-only; a Bearer credential can instead provide an explicit `assignee_membership_id`, which is checked against its current workspace/scope before filtering. `deal_id` is optional. Invalid status/filter combinations return a typed validation error. Results use stable ascending `(due_at, id)` order for open work, and `(updated_at, id)` descending for resolved history. The queue's open result has a derived overdue flag. Every signed cursor is bound to workspace, actor type/id, current branch/department scope, status, assignee and Deal filters; an authority or filter change makes an old cursor invalid. Response envelope is the established `{results,next,previous}` shape with same-origin links.

`GET /v1/deals/{deal_id}/follow_ups?status=open&limit=25&cursor=<opaque>` returns the same scoped envelope for that Deal. It validates Deal visibility before querying Follow-ups.

## Deal-specific assignees

`GET /v1/deals/{deal_id}/follow_up_assignees?limit=25&cursor=<opaque>` requires follow-up write permission. Return active owner/receptionist/provider Membership IDs and the existing private CRM assignee email label only when they cover the visible Deal's organization scope and the current actor can see them. Use a bounded signed page. Never include cross-workspace members, revoked memberships or out-of-scope members. This private UI label must never be copied into activity, audit or event data.

## Detail and mutation

`GET /v1/follow_ups/{follow_up_id}` returns:

```json
{
  "id": "<uuid>",
  "workspace_id": "<uuid>",
  "deal_id": "<uuid>",
  "title": "Call about the proposal",
  "assignee_membership_id": "<uuid>",
  "assignee_label": "Sales team member",
  "assignee_available": true,
  "due_at": "2027-01-11T07:30:00Z",
  "workspace_time_zone": "Africa/Cairo",
  "status": "open",
  "is_overdue": false,
  "version": 1,
  "created_at": "2026-12-27T12:00:00Z",
  "updated_at": "2026-12-27T12:00:00Z",
  "resolved_at": null
}
```

`ETag` is a strong `"vN"` revision tag. A currently eligible assignee uses the private CRM email label; an unavailable assignee uses a generic translated label, retains its UUID for history, and returns `assignee_available: false`.

`PATCH /v1/follow_ups/{follow_up_id}` requires `If-Match: "vN"` and `Idempotency-Key`. One of the following bodies is valid:

```json
{"title":"Send the revised offer"}
{"assignee_membership_id":"<uuid>"}
{"due_local":"2027-01-12T09:30","time_zone":"Africa/Cairo","utc_offset_minutes":120}
{"status":"completed"}
{"status":"cancelled"}
```

An update can combine title, assignee and due fields; it advances the version once and records one `follow_up.updated`. Complete/cancel are terminal transitions. Provider callers can complete only an open item assigned to their own active in-scope Membership. Owners/receptionists may manage visible open items. A stale revision is `412 precondition_failed`; replay is resolved against current authority before returning the original receipt. Unchanged material fields are a no-op.

## Error outcomes

Use existing CRM problem envelope and status mappings. In addition to existing authentication, permission, entitlement, rate-limit, unavailable, idempotency and precondition errors, define `assignee_unavailable`/`assignee_out_of_scope`, `ambiguous_local_time`, `nonexistent_local_time`, `workspace_time_zone_changed`, `follow_up_terminal`, and `follow_up_not_assigned`. Do not disclose candidate membership details in errors.

## Transactional event contract

`follow_up.created`, `follow_up.updated`, `follow_up.completed`, and `follow_up.cancelled` are recorded in the same transaction as the Follow-up, DealActivity and Workspaces audit entry, then delivered after commit by existing Integrations adapters. Event/audit data contains only technical IDs, action/revision, timestamps allowed by the existing envelope, and technical actor type/ID. It excludes title, assignee label, due/local time and customer information.
