# Data Model: Professional Profile (P3.01)

## `catalog_professionalprofile` (`apps.catalog.models.ProfessionalProfile`)

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField` | Primary key, `default=uuid.uuid4`, `editable=False` |
| `workspace` | `OneToOneField` | `workspaces.Workspace`, `on_delete=PROTECT`, `related_name="professional_profile"` |
| `slug` | `CharField(64)` | `unique=True`, lowercase `[a-z0-9-]{3,64}`, no leading/trailing/consecutive hyphens |
| `display_name` | `JSONField` | `{"ar"?: str, "en"?: str}`, at least one non-empty string |
| `headline` | `JSONField` | `default=dict`, optional `{"ar"?: str, "en"?: str}` |
| `bio` | `JSONField` | `default=dict`, optional `{"ar"?: str, "en"?: str}` |
| `status` | `CharField(16)` | `choices=[("draft","draft"),("published","published")]`, `default="draft"` |
| `published_at` | `DateTimeField` | `null=True, blank=True` |
| `version` | `PositiveIntegerField` | `default=1` |
| `created_at` | `DateTimeField` | Non-null |
| `updated_at` | `DateTimeField` | Non-null, monotonic on updates |

### Database Check Constraints
- `catalog_profile_valid_status`: `status IN ('draft', 'published')`
- `catalog_profile_positive_version`: `version >= 1`
- `catalog_profile_published_at_matches_status`: `(status = 'draft' AND published_at IS NULL) OR (status = 'published' AND published_at IS NOT NULL)`
- `catalog_profile_valid_timestamps`: `updated_at >= created_at`

## `integrations_apicredential` Constraint Update
- `api_cred_valid_scopes`: updated from `scope_mask IN (1, 2, 3)` to `scope_mask >= 1 AND scope_mask <= 15` to support `catalog:read` (4) and `catalog:write` (8).
