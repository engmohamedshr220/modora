# Contract — Webhook Delivery History & Replay HTTP API

**Feature** P2.06 · **Branch** `018-delivery-inspection-replay` · **Base** `/v1/webhook_deliveries`

All endpoints require an authenticated active **owner** browser session (`modora_session` cookie), `Modora-Workspace: <workspace_id>` header, and `Origin` (+ CSRF token on `POST`). Bearer credentials are rejected with `403 permission_denied`. Errors use P2.02 RFC 9457 Problem Details + `Modora-Request-Id`.

## Endpoints (3 paths, 3 operations)

| Method & Path | Purpose | Success | Idempotency |
| --- | --- | --- | --- |
| `GET /v1/webhook_deliveries` | Cursor-paginated list with allow-listed filters | `200` `{next, previous, results}` | — |
| `GET /v1/webhook_deliveries/{id}` | Delivery summary + sanitized `attempts[]` | `200` `WebhookDeliveryDetail` | — |
| `POST /v1/webhook_deliveries/{id}/replay` | Schedule new attempt preserving `event.id` and history | `202` `WebhookDeliverySummary` (`Idempotent-Replayed: true` on replay) | Required `Idempotency-Key` |

## Allow-Listed Query Parameters (`GET /v1/webhook_deliveries`)

| Parameter | Rule |
| --- | --- |
| `limit` | Integer `1..100`, default `25` |
| `cursor` | Opaque signed cursor (`modora.webhook_deliveries.cursor.v1`, max 1024) |
| `endpoint_id` | Optional canonical UUID |
| `event_type` | Optional allow-listed string (`workspace.created`, `workspace.updated`) |
| `status` | Optional enum (`pending`, `delivering`, `succeeded`, `exhausted`) |
| `created_from` / `created_to` | Optional **paired** RFC 3339 UTC `Z` bounds; `created_from < created_to`; max span 31 days |

## Rate Limit Budgets (`modora/settings.py`)

| Group | Budgets |
| --- | --- |
| `list` | `account_workspace`: 60/60s, `source`: 120/60s |
| `replay` | `account_workspace`: 20/60s, `source`: 60/60s |
