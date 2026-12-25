# Data Model: Workspace Onboarding (P3.06)

## `workspaces_workspaceonboarding` (`apps.workspaces.models.WorkspaceOnboarding`)
- `id`: `UUIDField` PK
- `workspace`: `OneToOneField(Workspace, on_delete=PROTECT, related_name="onboarding")`
- `status`: `CharField(16)` (`"in_progress"` | `"confirmed"`, default `"in_progress"`)
- `current_step`: `CharField(40)` (default `"profile"`)
- `selected_modules`: `JSONField(default=list)`
- `draft_payload`: `JSONField(default=dict)`
- `confirmed_at`: `DateTimeField(null=True, blank=True)`
- `version`: `PositiveIntegerField(default=1)`
- `created_at`, `updated_at`: `DateTimeField`

### Constraints
- `workspace_onboarding_valid_status`: `status IN ('in_progress', 'confirmed')`
- `workspace_onboarding_positive_version`: `version >= 1`
- `workspace_onboarding_confirmed_at_matches_status`: `(status = 'in_progress' AND confirmed_at IS NULL) OR (status = 'confirmed' AND confirmed_at IS NOT NULL)`
- `workspace_onboarding_valid_timestamps`: `updated_at >= created_at`
