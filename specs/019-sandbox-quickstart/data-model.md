# Data Model — Isolated Sandbox, Test Data & Developer Quickstart

**Feature** P2.07 · **Branch** `019-sandbox-quickstart` · **Date** 2026-12-23 · [Specification](spec.md)

## Database Changes

**None.** `seed_sandbox` creates standard isolated rows using existing models:
- `identity.PlatformAccount` (`email="sandbox-<slug>@example.invalid"`, verified)
- `workspaces.Workspace` (`name="Sandbox Workspace"`, `default_locale="en"`, `currency="EGP"`, `time_zone="Africa/Cairo"`)
- `workspaces.Membership` (`role="owner"`, `status="active"`)
- `integrations.ApiCredential` (scopes `workspace_settings:read`, `workspace_settings:write`)
- `integrations.CredentialLifecycleEntry` (`action="issued"`)
- Optional (`--with-sample-event`): `integrations.Event` (`type="workspace.updated"`)

## CLI Output Schema (`seed_sandbox --json`)

```json
{
  "workspace_id": "uuid",
  "owner_email": "sandbox-demo@example.invalid",
  "credential_id": "uuid",
  "scopes": ["workspace_settings:read", "workspace_settings:write"],
  "api_credential_secret": "mdc_... (printed once, never logged)",
  "sample_event_id": "uuid | null"
}
```
