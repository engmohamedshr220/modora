# Application Contract — Workspace Audit Capture

## Audit writers

Define these private-to-Workspaces functions in `apps/workspaces/application/audit.py`. Both return `None`.

- `record_workspace_creation(workspace, member, *, request_id)` writes `workspace.created` with `workspace.created_at` and `[]`.
- `record_workspace_settings_change(workspace, member, *, changed_fields, request_id)` writes `workspace.settings_updated` with `workspace.updated_at` and the sorted unique field names from the actual change. Accept a nonempty iterable of the three allowlisted names. Define the closed audit allowlist in `apps/workspaces/domain/audit.py` so a future settings addition requires an explicit audit decision.

The caller supplies saved model instances that its use case has created or resolved and locked. It owns authentication, authorization and the mutation transaction. Require an active transaction on the default database connection before any insert. Require saved instances and `member.workspace_id == workspace.pk`. A call outside a transaction raises `RuntimeError`. Unsaved instances, a scope mismatch or invalid changed fields raise `ValueError` before writing. No re-query is needed. Derive the scope and actor fields from the instances. The correlation ID may be a UUID, its canonical string representation from request handling, or `None`.

Use one ORM insert per call. Map database or driver interface failures from the insert with the existing Workspaces database failure mapping and propagate `Unavailable` out of the mutation transaction. The existing API mapping returns its usual `503 service_unavailable` response. Keep the underlying error out of the response. Move `database_failure` from provisioning to `apps/workspaces/application/database.py` and use it from audit, provisioning, settings and entitlements. Preserve provisioning's current named-owner-constraint retry and backend lock timeout response.

## Placement and outcome

| Caller | Audit call | Conditions |
| --- | --- | --- |
| `ProvisioningService.create` | After creating the workspace and its active owner membership and inserting `workspace.created`, before writing the receipt. | Use the same request ID and timestamp as the integration event. The exact receipt replay returns before the audit call. |
| `SettingsService.update_workspace_settings` | In the existing `if changes` block, after saving the workspace and inserting `workspace.updated`. | Pass `changes.keys()`. The update's locked owner membership and saved update timestamp are the sources of attribution. |

A failure before, during or after the audit insert rolls back the mutation and both persisted records. A failed audit insert must not be caught and ignored by the caller or retried separately. Scope append to the caller's transaction and keep existing lock order. Audit rows have no delivery, independent event response or public read contract. Keep the current [creation](../../008-workspace-provisioning/contracts/workspace-created-event.md) and [settings](../../009-workspace-settings/contracts/workspace-updated-event.md) event schemas compatible.
