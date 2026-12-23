# Data Model — Workspace Audit Entry

## WorkspaceAuditEntry

Add the Workspaces-owned model at the app root. All rows represent committed workspace-root actions.

| Field | Storage | Rule |
| --- | --- | --- |
| `id` | UUID primary key | Default `uuid.uuid4`, non-editable. |
| `workspace` | Non-null FK to `workspaces.Workspace` | `on_delete=PROTECT`, `related_name="+"`. The workspace is also the affected resource. |
| `action` | `CharField(max_length=32)` | Exactly `workspace.created` or `workspace.settings_updated`. |
| `actor_membership_id` | Non-null UUID | Snapshot of the membership used by the caller. Application checks that the membership belongs to the workspace before writing. |
| `occurred_at` | Non-null date-time | Use the saved `Workspace.created_at` or `Workspace.updated_at` for the action. |
| `request_id` | Nullable UUID | Existing server-resolved correlation ID. May be reused across operations. |
| `changed_fields` | Non-null JSON list | Creation uses `[]`. Settings entries contain a sorted, unique, nonempty subset of `currency`, `default_locale`, and `time_zone`. The application enforces the list contract. |

- `workspace_audit_valid_action` is a check constraint on the two action codes.
- `workspace_audit_one_creation` is a partial unique constraint on `workspace` where `action="workspace.created"`.
- `ws_audit_scope_time_idx` is an index on `(workspace, -occurred_at, -id)` for bounded chronological lookup by a future authorized reader. Omit the redundant standalone FK index using `db_index=False`. Add no default model ordering.
- Entries have an append-only application lifecycle. The member UUID is stored without a foreign key to the membership so attribution remains a historical snapshot. No editable admin registration, arbitrary JSON details, application update or delete path, or background purge is introduced.

## Migration and compatibility

`apps/workspaces/migrations/0003_workspaceauditentry.py` depends on `workspaces.0002_workspaceentitlement`. Create the table, constraints and index. Start empty. Historic membership, workspace, entitlement, receipt and Integrations event records stay as they are. Expect a settings entry without a corresponding audit creation entry on preexisting workspaces.
