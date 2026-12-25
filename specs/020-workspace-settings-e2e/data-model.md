# Data Model — Integrate Workspace Settings End to End

**Feature** P2.08 · **Branch** `020-workspace-settings-e2e` · **Date** 2026-12-23 · [Specification](spec.md)

## Database Changes

**None.** Reuses:
- `workspaces.Workspace`, `workspaces.Membership`, `workspaces.WorkspaceAuditEntry` (P1.04–P1.08)
- `integrations.ApiCredential` (P2.01)
- `integrations.IdempotencyRecord` (P2.03)
- `integrations.WebhookEndpoint`, `integrations.WebhookSigningSecret` (P2.04)
- `integrations.Event`, `integrations.WebhookDelivery`, `integrations.WebhookDeliveryAttempt` (P2.05)

## Event Payload Attribution (`workspace.updated`)

```json
{
  "id": "6c2b8f0e-...",
  "type": "workspace.updated",
  "version": 1,
  "occurred_at": "2026-12-23T15:00:00Z",
  "workspace_id": "a1b2c3d4-...",
  "request_id": "b3e0c7a2-...",
  "actor": {
    "type": "api_credential",
    "id": "c9d8e7f6-..."
  },
  "data": {
    "object": "workspace",
    "id": "a1b2c3d4-...",
    "default_locale": "ar",
    "currency": "EGP",
    "time_zone": "Africa/Cairo",
    "updated_at": "2026-12-23T15:00:00Z"
  }
}
```
(`actor.type` is `"member"` with `membership.id` for dashboard session updates, or `"api_credential"` with `credential.id` for Bearer API updates.)
