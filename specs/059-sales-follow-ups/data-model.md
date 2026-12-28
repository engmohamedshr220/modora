# P9.03 Data Model

## FollowUp

CRM-owned child of one Deal. The deal and workspace association is immutable.

| Field                                     | Rule                                                                                                                                                |
| ----------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`                                      | UUID primary key.                                                                                                                                   |
| `workspace_id`                            | Required Workspace reference; must equal the Deal workspace.                                                                                        |
| `deal_id`                                 | Required protected CRM Deal reference; immutable. Its branch and department are the Follow-up visibility scope.                                     |
| `title`                                   | Trimmed NFC single-line text, 1–160 characters, no controls or credential-like token; private and never copied into side-effect payloads.           |
| `assignee_membership_id`                  | Required protected Membership reference; same workspace. Keep identity on inactive/revoked memberships; current eligibility is resolved separately. |
| `due_at`                                  | Required UTC instant, persisted as aware timestamp. Request wall-time/zone/offset are not stored.                                                   |
| `status`                                  | `open`, `completed`, or `cancelled`; only `open -> completed                                                                                        | cancelled`. |
| `version`                                 | Positive integer, starts at 1 and increments once for each material mutation.                                                                       |
| `created_by_type`, `created_by_id`        | Technical actor type/id, no user-entered details.                                                                                                   |
| `created_at`, `updated_at`, `resolved_at` | UTC instants; `resolved_at` is null while open, set once at completion/cancellation.                                                                |

Constraints: positive version; legal status/resolution timestamp combinations; `(workspace_id, deal_id, due_at, id)` queue index; `(workspace_id, assignee_membership_id, status, due_at, id)` assigned-work index; `(workspace_id, deal_id, status, due_at, id)` deal history index. ORM relations use explicit protected behavior. Cross-module membership state/scope and Deal/Workspace equality are verified in the CRM application under locks.

`is_overdue` is a read-time value: `status == open and due_at <= now`. It is never stored and is independent of Deal Won/Lost stage. A due instant remains fixed when workspace time zone settings change; its displayed local date/time changes with current settings.

## DealActivity extension

Add a nullable `follow_up_id` technical UUID and activity kinds `follow_up_created`, `follow_up_updated`, `follow_up_completed`, and `follow_up_cancelled`. A Follow-up history item holds workspace, Deal, actor type/id, request ID and occurred-at fields already used by DealActivity. `follow_up_created` has no source fields; a combined edit/reassign/reschedule creates one `follow_up_updated`. No activity stores title, local time, UTC due time, membership label or contact details. Preserve existing `created` and `stage_changed` constraints and indexes.

## Workspace permissions and credential scopes

| Name                  | Member roles                  | API credential scope  | Purpose                                                              |
| --------------------- | ----------------------------- | --------------------- | -------------------------------------------------------------------- |
| `follow_ups:read`     | owner, receptionist, provider | `follow_ups:read`     | Read visible queue, Deal history, detail and safe assignee state.    |
| `follow_ups:write`    | owner, receptionist           | `follow_ups:write`    | Create, edit, reassign, reschedule and cancel visible open work.     |
| `follow_ups:complete` | owner, receptionist, provider | `follow_ups:complete` | Complete visible open work; a provider must be its current assignee. |

All operations also require CRM module access. Current API credential scope bits are widened additively without changing existing bit values.

## State transitions

```text
open ── complete ──> completed
  └── cancel ──────> cancelled
```

- Edit/reassign/reschedule keeps `open` and advances revision once; a multi-field edit still emits one activity, audit, event and revision.
- A same-value update is a no-op and records only its retry receipt. Replays do not duplicate material history.
- Terminal states cannot be edited, reassigned, rescheduled or reopened. A competing stale transition returns `412` and has no side effects.
- Current assignee revocation does not change status or assignment identity. The queue presents an unavailable label without revealing the member's private details; an eligible manager may reassign an open item.
