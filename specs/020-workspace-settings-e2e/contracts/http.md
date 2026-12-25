# Contract — Dual-Channel Workspace Settings HTTP API

**Feature** P2.08 · **Branch** `020-workspace-settings-e2e` · **Path** `/v1/workspaces/current`

## Authentication Channels (Mutually Exclusive)

| Channel | Headers | Required Scope / Role | CSRF/Origin |
| --- | --- | --- | --- |
| Dashboard session | `Cookie: modora_session=...`, `Modora-Workspace: <uuid>` | Active owner membership | Required on `PATCH` |
| External API credential | `Authorization: Bearer mdc_<43 chars>` (NO cookie, NO `Modora-Workspace`) | `workspace_settings:read` (`GET`) / `workspace_settings:write` (`PATCH`) | Not required |

## Operations

- **`GET /v1/workspaces/current`**
  - Success: `200 OK` with workspace settings JSON and `ETag: "workspace-v1:<id>:<updated_at>"`.
  - Errors: `401 authentication_required` (`WWW-Authenticate: Bearer` on bearer channel), `403 permission_denied`, `404 not_found`, `429 rate_limited`, `503 service_unavailable`.
- **`PATCH /v1/workspaces/current`**
  - Required header: `If-Match: "workspace-v1:<id>:<updated_at>"` (`428 precondition_required` if missing, `412 precondition_failed` if stale).
  - Optional header: `Idempotency-Key: <1..255 printable ASCII>` (replays original status/body with `Idempotent-Replayed: true`; mismatched fingerprint returns `409 idempotency_key_reused`).
  - Body: non-empty subset of `{"default_locale", "currency", "time_zone"}`.
  - Success: `200 OK` with updated settings JSON and new `ETag`. No-op diff emits zero events.
  - Emits `workspace.updated` with `actor.type` = `"member"` or `"api_credential"` and fans out signed webhooks post-commit.

## Response Headers
- `Modora-Request-Id` (echoed or generated UUID)
- `Cache-Control: no-store`
- `Vary: Cookie, Authorization, Modora-Workspace, Accept-Language`
- `ETag` (on `200`)
- `Idempotent-Replayed: true` (on replayed `PATCH`)
