# Data Model: Service Locations (P3.02)

## `catalog_location` (`apps.catalog.models.Location`)

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField` | Primary key, `default=uuid.uuid4`, `editable=False` |
| `workspace` | `ForeignKey` | `workspaces.Workspace`, `on_delete=PROTECT`, `related_name="locations"` |
| `name` | `JSONField` | `{"ar"?: str, "en"?: str}`, at least one non-empty string |
| `kind` | `CharField(16)` | `choices=[("physical","physical"),("virtual","virtual")]` |
| `time_zone` | `CharField(64)` | Valid IANA time zone (`zoneinfo.available_timezones()`) |
| `address` | `JSONField` | `null=True, blank=True`, optional `{"ar"?: str, "en"?: str}` |
| `meeting_instructions` | `JSONField` | `null=True, blank=True`, optional `{"ar"?: str, "en"?: str}` |
| `is_active` | `BooleanField` | `default=True` |
| `is_public` | `BooleanField` | `default=True` |
| `version` | `PositiveIntegerField` | `default=1` |
| `created_at` | `DateTimeField` | Non-null |
| `updated_at` | `DateTimeField` | Non-null, monotonic on updates |

### Indexes & Constraints
- Index: `models.Index(fields=["workspace", "created_at", "id"], name="catalog_loc_ws_cursor_idx")`
- `catalog_location_valid_kind`: `kind IN ('physical', 'virtual')`
- `catalog_location_positive_version`: `version >= 1`
- `catalog_location_valid_timestamps`: `updated_at >= created_at`
