# P9.02 Data Model

## Pipeline

One row per workspace, unique by `workspace_id`.

| Field | Rule |
| --- | --- |
| `workspace_id` | Shared primary key and protected one-to-one owner workspace reference. |
| `version` | Nonnegative integer; a default initialized by conversion remains at 0 and each material configuration update advances once. |
| `created_at`, `updated_at` | UTC timestamps; update is monotonic on a material configuration update. |

Created lazily under workspace lock on successful conversion or the first material configuration update. A read or a no-op configuration save leaves a missing row virtual. The configuration and its stage set are versioned as one aggregate. Its strong ETag is `"vN"`.

## PipelineStage

| Field | Rule |
| --- | --- |
| `id` | UUID primary key. |
| `pipeline_id` | Required protected Pipeline FK. It equals the owning workspace ID and must match any referencing Deal's `workspace_id`. |
| `code` | Lowercase ASCII slug, 1–48 characters, unique within workspace, immutable, never reused. Reserve `qualified`, `proposal`, `negotiation`, `won`, `lost` for system defaults. |
| `label_en`, `label_ar` | NFC, trimmed, 1–80 characters, no control, format or surrogate characters and no credential-like tokens. Both labels are required for every open stage. See the contract for fixed defaults and terminal labels. |
| `kind` | `open`, `won`, or `lost`; immutable. Exactly one Won and one Lost stage per initialized pipeline. |
| `position` | Nonnegative integer for active open stages and null for archived or terminal stages. Active open positions are unique and dense from zero. |
| `state` | `active` or `archived`; only open stages can be archived. |

The database protects `(pipeline_id, code)` uniqueness, legal kind/code/state/position combinations, and stage ownership through the parent FK. Pipeline services enforce terminal cardinality, the 50-open-stage limit, and dense unique active positions across rows. An occupied stage cannot be archived under the pipeline/workspace lock. Archived rows retain stable codes for history and restoration.

## Deal

| Field | Rule |
| --- | --- |
| `id` | UUID primary key. |
| `workspace_id` | Required protected workspace reference. |
| `lead_id` | Required protected CRM Lead reference; unique. The application verifies same workspace and copies immutable branch, department, and assignee references from the lead. |
| `branch_id`, `department_id`, `assignee_membership_id` | Nullable protected references inherited from the lead; never independently reassigned by P9.02. Existing deal visibility uses its stored scope and current caller ActorScope. |
| `title` | Trimmed NFC single-line string, 1–160 characters; private and never included in audit, event, or activity data. |
| `stage_id` | Required protected PipelineStage reference from the same workspace. |
| `version` | Positive integer; starts at 1; advances once per material movement. |
| `created_at`, `updated_at` | UTC timestamps; update is monotonic. |

Indexes support workspace/stage ordered deal pages, scope filtering, lead detail lookup, and stage occupancy. Database checks protect positive revision and valid timestamps. Cross-row workspace, lead, stage, and organization relationships are validated by the CRM application while authority is locked.

## DealActivity

Append-only, private CRM history.

| Field | Rule |
| --- | --- |
| `id` | UUID primary key. |
| `workspace_id`, `deal_id` | Required, same workspace. Deal deletion is not exposed; references are protected. |
| `kind` | `created` or `stage_changed`. |
| `from_stage_code`, `to_stage_code` | Nullable only as appropriate for the creation entry: creation has null from and initial to code; a movement has both codes and different values. Store codes, never editable labels. |
| `actor_type`, `actor_id` | `member` or `api_credential` plus the technical actor UUID. |
| `request_id`, `occurred_at` | Existing request correlation UUID and UTC timestamp. |

Indexes support `(workspace_id, deal_id, occurred_at DESC, id DESC)` paging. Activity has no copied title, lead email, phone, notes, or configurable stage label.

## Constraints and lifecycle

- A lead transitions from no linked deal to one Deal exactly once. Deal creation does not update the lead.
- A Deal in an active open stage can move to any other active open stage, Won, or Lost. Won and Lost are terminal. Current-stage request is a no-op; stale revision is rejected.
- No Deal can occupy an archived stage. Historical activity may reference an archived stage code and remains readable after archival, restoration, or rename.
- CRM application transaction writes Deal and DealActivity, Workspaces audit, Integrations event/outbox, and the durable idempotency receipt as applicable. Rollback leaves none of them committed.
