# Contract — Webhook Endpoints HTTP API

**Feature** P2.04 · **Branch** `016-webhook-subscriptions` · **Base** `/v1/webhook_endpoints`

All endpoints require an authenticated active **owner** browser session (`modora_session` cookie), `Modora-Workspace: <workspace_id>` header, and `Origin` (+ CSRF token on `POST`/`PATCH`). Bearer credentials are rejected with `403 permission_denied`. Errors use RFC 9457 Problem Details (`type: "/errors/<code>"`, `errors[]`, localized AR/EN) with `Modora-Request-Id`.

## Endpoints (5 paths, 7 operations)

| Method & Path | Purpose | Success | Idempotency |
| --- | --- | --- | --- |
| `GET /v1/webhook_endpoints` | Cursor-paginated list (`limit` 1..100 default 25, `(created_at, id)`) | `200` `{next, previous, results}` | — |
| `POST /v1/webhook_endpoints` | Create endpoint + initial signing secret | `201` (with `signing_secret` once); replay `200` (`Idempotent-Replayed: true`, no secret) | Required `Idempotency-Key` |
| `GET /v1/webhook_endpoints/{id}` | Read endpoint metadata + active secret prefix/expiry | `200` | — |
| `PATCH /v1/webhook_endpoints/{id}` | Update `label`, `url`, and/or `event_types` (`status` forbidden) | `200` | — |
| `POST /v1/webhook_endpoints/{id}/rotate_secret` | Rotate secret with 24h overlap on previous secret | `200` (with new `signing_secret` once); replay `200` (`Idempotent-Replayed: true`, no secret) | Required `Idempotency-Key` |
| `POST /v1/webhook_endpoints/{id}/disable` | Disable endpoint (idempotent) | `200` (`status: "disabled"`) | — |
| `POST /v1/webhook_endpoints/{id}/enable` | Re-enable endpoint (idempotent) | `200` (`status: "active"`) | — |

## Endpoint Metadata Response Shape

```json
{
  "id": "a1b2c3d4-...",
  "workspace_id": "e5f6a7b8-...",
  "label": "CRM Sync",
  "url": "https://hooks.example.com/modora",
  "event_types": ["workspace.created", "workspace.updated"],
  "status": "active",
  "signing_secret_prefix": "whsec_<prefix>",
  "signing_secret_overlap_until": null,
  "created_at": "2026-12-23T12:00:00Z",
  "updated_at": "2026-12-23T12:00:00Z"
}
```

On first committed `POST /v1/webhook_endpoints` or `POST /v1/webhook_endpoints/{id}/rotate_secret` ONLY, the response includes `"signing_secret": "whsec_<43 chars>"`. Subsequent reads, lists, and replays omit `signing_secret`.

## Request Body Rules

- **`POST /v1/webhook_endpoints`**: exact keys `{"label", "url", "event_types"}`, max 8192 bytes, `application/json`.
- **`PATCH /v1/webhook_endpoints/{id}`**: non-empty subset of `{"label", "url", "event_types"}`, max 8192 bytes, `application/json`. Rejects `status` or unknown fields with `400 validation_error`.
- **`POST /rotate_secret`, `/disable`, `/enable`**: empty JSON object `{}`, max 8192 bytes, `application/json`.

## Rate Limit Budgets (`modora/settings.py`)

| Group | Budgets |
| --- | --- |
| `list` | `account_workspace`: 60/60s, `source`: 120/60s |
| `mutate` (create, update, rotate) | `account_workspace`: 10/60s, `source`: 30/60s |
| `toggle` (disable, enable) | `account_workspace`: 30/60s, `source`: 60/60s |
