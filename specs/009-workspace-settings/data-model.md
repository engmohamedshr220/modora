# Data Model for Workspace Settings

## Workspace

Reuse the `Workspace` record in `apps/workspaces/models.py` and its existing migration. No migration or backfill is required for P1.05.

| Field | P1.05 rule |
| --- | --- |
| `id`, `owner_id`, `name`, `created_at` | Identifiers, name and creation time are immutable through this operation. |
| `default_locale` | Exact values `ar`, `en`. The existing database constraint remains in force. |
| `currency` | Exact values `EGP`, `SAR`, `AED`, `USD`. The existing creation default is `EGP`. |
| `time_zone` | Exact values `Africa/Cairo`, `Asia/Riyadh`, `Asia/Dubai`, `Etc/UTC`. The existing creation default is `Africa/Cairo`. |
| `updated_at` | UTC instant stored at microsecond precision. On change, use the later of current UTC time and the previous instant plus one microsecond. A no-op preserves the instant. |

Validate present fields exactly and collect field errors in `default_locale`, `currency`, `time_zone` order. A present value needs to be a supported string. Omitted fields keep their stored values. Preserve existing records. If a legacy currency or time zone is outside the choices, display it as the current value and permit the owner to leave it untouched or choose a supported replacement. A supplied unsupported value is invalid even if it matches a legacy value. P1.04 creates supported records.

## Owner membership

Authorization requires the requested workspace UUID to match the workspace's ID, the authenticated account UUID to match its owner ID, and the workspace and account pair to have a membership with `role=owner` and `status=active`. Use the existing owner uniqueness and membership uniqueness constraints. An update locks the workspace and matching membership in that order after identity locks the session authority. Scope the membership lookup by both account and workspace.

## Version and state changes

The version consists of the workspace UUID and its serialized UTC `updated_at`, with a representation version prefix. Its wire format is defined by the [browser API contract](contracts/browser-api.md). A successful change makes the version unique within the workspace even when the clock repeats or moves backward. Future writers to the same representation must follow the same monotonic update rule.

| Outcome | Effect on workspace | Event records |
| --- | --- | --- |
| Current version and at least one changed value | Update changed fields plus `updated_at`. | Insert one `workspace.updated` v1. |
| Current version and all supplied values already saved | Preserve fields and version. | None. |
| Stale version, validation failure, access failure, or rollback | Preserve the previously committed state. | None. |

## Related records

- `ProvisioningReceipt` keeps the original create response. Its replay never reads live settings.
- `workspace.created` keeps its original data. `workspace.updated` uses the existing integrations `Event` model and the [event contract](contracts/workspace-updated-event.md).
- The update touches one workspace row and inserts at most one event. No account preference, member permission, location, booking, payment or billing records are written.
