# Data Model — Module Entitlements and Limits

## WorkspaceEntitlement

Add the Workspaces-owned model to `apps/workspaces/models.py` and its additive migration to `apps/workspaces/migrations/0002_workspaceentitlement.py`, depending on `0001_initial`.

| Field | Proposed storage and rule |
| --- | --- |
| `id` | Django's default primary key for this app. |
| `workspace` | Required foreign key to `Workspace` with `PROTECT`, following the existing Workspaces records. |
| `module_code` | `CharField(max_length=32)`. Exact supported codes are `professional_profile` and `service_catalog`. |
| `is_enabled` | `BooleanField(default=False)`. Only an enabled row grants the module. |
| `unit_limit` | Nullable `PositiveIntegerField`. Null only for Professional Profile. Service Catalog requires an explicit value from 0 to 2,147,483,647, including when disabled. |

Create `workspace_entitlement_unique_module` on `(workspace, module_code)`. Create `workspace_entitlement_valid_module_limit` as a check constraint permitting either `professional_profile` with a null limit, or `service_catalog` with a non-null limit in range. Express the non-null condition explicitly in the service branch to handle SQL null semantics. The existing workspace foreign key and the composite uniqueness constraint cover scoped lookups.

The migration creates the table with zero rows and has no data migration or default grants. It must keep existing workspaces, memberships, provisioning receipts, and create and settings events intact. P1.07 does not expose grant mutation. Future trusted grant writers update the same row in place and take its row lock for updates, preserving the lock order in the [application contract](contracts/application.md#limited-additions).

## Usage definition

| Module | Unit | Limit behavior |
| --- | --- | --- |
| `professional_profile` | None | A valid enabled grant passes the module-access check. Capacity checks for this module are invalid programming calls. |
| `service_catalog` | One retained service record in the workspace, including draft and inactive records if supported | A valid enabled grant passes module access. Adding units requires a separate capacity check in the transaction that persists those units. A zero limit does not grant any additional units. |

A limited addition passes when `current_usage + requested_units <= unit_limit`. Current usage is a nonnegative integer and requested units a strictly positive integer. Boolean values are invalid quantities. An allowance change preserves existing records and affects the next decision. An existing row at or above the limit can still pass the separate module access check if its grant is enabled.

Service records arrive with P3.03. The application contract receives a same-transaction usage selector supplied by the consuming application. It persists no usage counter, receipt or event of its own. Tests use a clearly synthetic usage table in the owned PostgreSQL test database.
