# Workspace Settings Authorization Contract

## Shared Workspaces application rules

Use `apps/workspaces/domain/permissions.py` for the `READ_SETTINGS` and `WRITE_SETTINGS` constants and `roles_granting(permission: str) -> frozenset[str]`. Return only `owner` for either declared permission and an empty set for other strings.

Use `apps/workspaces/application/permissions.py` for `memberships_granting(account_id, workspace_id, permission)`, a module-internal, lazy Membership queryset that also accepts `OuterRef("pk")` for the discovery correlation. Require the exact account and workspace IDs, active status, a role in the pure policy result, and `workspace__owner_id=account_id`. Use the same function for plain, correlated and locked checks. The helper takes an account ID already verified by Identity and must be evaluated within the calling use case. Never derive the account or action from header or body input. Return empty matches for an undeclared action.

| Use case | Required action | Selection |
| --- | --- | --- |
| Discover owned workspace | `workspace_settings:read` | Find only a workspace with the verified owner ID and annotate its membership grant with `Exists` and `OuterRef`. Keep the distinction between absent owned workspace and an owned workspace with an empty grant. |
| Read settings | `workspace_settings:read` | Use the shared membership queryset with `select_related("workspace")`, then serialize its workspace through the existing snapshot helper. |
| Save settings | `workspace_settings:write` | Check `.exists()` before domain value validation and Redis admission. In the transaction, revalidate Identity and the account match, lock the workspace by requested ID and owner ID, then fetch the grant with `select_for_update(of=("self",))`. Use that membership as the event actor. |

The correlated lookup and settings read each use one Workspaces statement after session resolution. The write preflight uses one Workspaces statement. The write transaction keeps the existing PostgreSQL account/session, workspace, and membership lock order and timeout. Only the locked workspace and granting membership participate in the settings change. A changed or removed membership is evaluated at lock acquisition against the current row. If the settings transaction acquires the row lock first, a competing membership update or delete waits until that transaction ends.

## Browser behavior

Use the P1.04 and P1.05 request formats, transport validation, locale resolution, cache and request ID metadata, response bodies and precedence. Scope for settings comes from the existing `Modora-Workspace` header. Evaluate session and workspace outcomes on otherwise well-formed transport.

| Request and condition | Response |
| --- | --- |
| `GET /v1/workspaces/owned`, signed in and no owned workspace | `200` with `{"workspace":null}` |
| `GET /v1/workspaces/owned`, authorized owner | Existing `200` discovery representation |
| Discovery finds an owned workspace without a granting membership | Existing `404 not_found` |
| `GET /v1/workspaces/current` or `PATCH /v1/workspaces/current`, authorized owner | Existing `200` settings representation and `ETag` on success, or the relevant P1.05 error |
| Settings, valid session but unknown or hidden workspace or empty grant | `404 not_found` with the same problem code, localized text and shape for every hidden case. Request IDs may differ. No settings or ETag. |
| Discovery or settings, missing or ineligible session | `401 authentication_required` |
| Discovery or settings, known dependency failure | Existing `503 service_unavailable` mapping and retry hint when applicable |

P1.05 retains its existing `403 permission_denied` for transport failures such as invalid origin or CSRF. All active pilot grants for settings require owner authority and settings remain a hidden resource when that authority fails. The UI uses the existing P1.05 access-loss flow, including discarding drafts and ignoring stale responses from a prior authority generation.

See [P1.05 browser API](../../009-workspace-settings/contracts/browser-api.md), [P1.05 UI](../../009-workspace-settings/contracts/browser-ui.md), and [P1.05 settings event](../../009-workspace-settings/contracts/workspace-updated-event.md).
