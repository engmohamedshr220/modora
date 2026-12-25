# Data Model: Catalog Services (P3.03)

## `catalog_service` (`apps.catalog.models.Service`)

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField` | Primary key, `default=uuid.uuid4`, `editable=False` |
| `workspace` | `ForeignKey` | `workspaces.Workspace`, `on_delete=PROTECT`, `related_name="services"` |
| `name` | `JSONField` | `{"ar"?: str, "en"?: str}`, at least one non-empty string |
| `description` | `JSONField` | `default=dict`, optional `{"ar"?: str, "en"?: str}` |
| `booking_model` | `CharField(16)` | `choices=[("appointment","appointment"),("capacity","capacity")]`, `default="appointment"` |
| `duration_minutes` | `PositiveIntegerField` | `5 <= duration_minutes <= 1440` |
| `price_amount` | `DecimalField(12, 2)` | `null=True, blank=True`, `>= 0` when present |
| `currency` | `CharField(3)` | 3-char uppercase ISO 4217 |
| `is_active` | `BooleanField` | `default=True` |
| `is_public` | `BooleanField` | `default=True` |
| `version` | `PositiveIntegerField` | `default=1` |
| `created_at` | `DateTimeField` | Non-null |
| `updated_at` | `DateTimeField` | Non-null, monotonic on updates |

### Indexes & Constraints
- Index: `models.Index(fields=["workspace", "created_at", "id"], name="catalog_svc_ws_cursor_idx")`
- `catalog_service_valid_booking_model`: `booking_model IN ('appointment', 'capacity')`
- `catalog_service_valid_duration`: `duration_minutes >= 5 AND duration_minutes <= 1440`
- `catalog_service_non_negative_price`: `price_amount IS NULL OR price_amount >= 0`
- `catalog_service_positive_version`: `version >= 1`
- `catalog_service_valid_timestamps`: `updated_at >= created_at`
