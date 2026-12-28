# Data Model: Capture Sales Leads

## Lead

CRM owns the table. Every relationship is protected from deletion. Relationship coherence across tables is validated under the Workspace row lock via Workspaces application interfaces. The scoped selectors always start with workspace_id and restrict by branch/department for scoped actors.

| Field | Type and invariant |
| --- | --- |
| id | Random UUID primary key. |
| workspace_id | Required Workspaces Workspace relation. Immutable. |
| branch_id, department_id | Nullable organization relations. Immutable. A department requires its parent branch in the same workspace. Initial organization references must be active. |
| full_name | Required normalized text, 1–160 characters. |
| email, phone | Nullable text, max 254 and 32 characters respectively. At least one present, including after updates. |
| source | Required enum with `manual` as default. Choices in the contract. |
| notes | Nullable text, max 2,000 characters. |
| assignee_membership_id | Nullable Membership relation, validated inside the write transaction. May reference a revoked member historically. |
| version | Positive integer, initially 1. Increment only on material updates. |
| created_at, updated_at | UTC-aware timestamps. `updated_at >= created_at`. |

Declare DB checks for revision, timestamp order, source choices, presence of a contact method, and department requiring a branch. Protect all ForeignKey relations. Use the cursor order `(created_at DESC, id DESC)`. Add indexes with leading workspace, followed by that cursor order, and variants with source, nullable assignee, or organization scope before the cursor columns. Write selection is by workspace plus UUID, using the row PK index. There are no unique contact fields.

Lead creation and edit create event and audit entries with the same `occurred_at`, request ID, and actor identity. See [event and audit contract](contracts/leads.md#event-and-audit). This feature creates no Customer rows and reads no private Customer models.

## Integrations and Workspaces metadata

- The Create idempotency record stores a fingerprint and the reference receipt. A receipt contains only immutable creation data and the creation version.
- Existing Workspaces entitlement and audit tables support CRM through constraint updates. Keep current rows and choices valid during migration.
- Existing credential scope bitset gains `crm:read = 131072` and `crm:write = 262144`. Preserve existing bit assignments and update the database upper bound to match the new sum.
