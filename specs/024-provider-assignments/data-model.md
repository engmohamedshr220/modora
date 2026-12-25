# Data Model: Provider Assignments (P3.04)

## `catalog_provider` (`apps.catalog.models.Provider`)
- `id`: `UUIDField` PK
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=PROTECT, related_name="providers")`
- `membership_id`: `UUIDField(null=True, blank=True)`
- `display_name`: `JSONField` (`{"ar"?: str, "en"?: str}`)
- `is_active`: `BooleanField(default=True)`
- `version`: `PositiveIntegerField(default=1)`
- `created_at`, `updated_at`: `DateTimeField`
- Partial unique constraint: `(workspace, membership_id)` where `membership_id IS NOT NULL` (`catalog_provider_unique_member_per_ws`).
- Index: `(workspace, created_at, id)` (`catalog_prov_ws_cursor_idx`).

## `catalog_providerassignment` (`apps.catalog.models.ProviderAssignment`)
- `id`: `UUIDField` PK
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=PROTECT, related_name="provider_assignments")`
- `provider`: `ForeignKey("catalog.Provider", on_delete=PROTECT, related_name="assignments")`
- `service`: `ForeignKey("catalog.Service", on_delete=PROTECT, related_name="provider_assignments")`
- `location`: `ForeignKey("catalog.Location", on_delete=PROTECT, related_name="provider_assignments")`
- `created_at`: `DateTimeField`
- Unique constraint: `(workspace, provider, service, location)` (`catalog_assign_unique_tuple`).
- Index: `(workspace, created_at, id)` (`catalog_assign_ws_cursor_idx`).
