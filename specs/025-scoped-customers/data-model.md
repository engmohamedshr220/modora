# Data Model: Scoped Customers (P3.05)

## `customers_customeridentitypolicy` (`apps.customers.models.CustomerIdentityPolicy`)
- `id`: `UUIDField` PK
- `workspace`: `OneToOneField("workspaces.Workspace", on_delete=PROTECT)`
- `mode`: `CharField(24)` (`"reuse_existing"` | `"allow_distinct"`, default `"reuse_existing"`)
- `match_fields`: `JSONField(default=list)`
- `allow_guest_booking`: `BooleanField(default=False)`
- `version`: `PositiveIntegerField(default=1)`
- `created_at`, `updated_at`: `DateTimeField`

## `customers_customer` (`apps.customers.models.Customer`)
- `id`: `UUIDField` PK
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=PROTECT)`
- `full_name`: `CharField(160)`
- `email`: `CharField(254, null=True, blank=True)`
- `normalized_email`: `CharField(254, null=True, blank=True, db_index=True)`
- `phone`: `CharField(32, null=True, blank=True)`
- `normalized_phone`: `CharField(32, null=True, blank=True, db_index=True)`
- `preferred_locale`: `CharField(8, null=True, blank=True)` (`"ar"` | `"en"`)
- `notes`: `TextField(default="", blank=True, max_length=2000)`
- `is_active`: `BooleanField(default=True)`
- `version`: `PositiveIntegerField(default=1)`
- `created_at`, `updated_at`: `DateTimeField`
- Index: `(workspace, created_at, id)` (`cust_ws_cursor_idx`)

## `integrations_apicredential` Constraint Update
- `api_cred_valid_scopes`: updated to `scope_mask >= 1 AND scope_mask <= 63`.
