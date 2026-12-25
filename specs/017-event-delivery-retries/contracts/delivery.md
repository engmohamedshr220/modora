# Contract — Signed Webhook Delivery & Envelope

**Feature** P2.05 · **Branch** `017-event-delivery-retries`

## 1. Outbound Request Format

- **Method:** `POST`
- **Content-Type:** `application/json`
- **Headers:**
  - `Modora-Event-Id: <event.id>` (stable across all retries and replays)
  - `Modora-Event-Type: <event.type>` (e.g. `workspace.updated`)
  - `Modora-Signature: t=<unix_seconds>,v1=<hex_hmac_sha256>[,v1=<hex_hmac_sha256>]`
  - `User-Agent: Modora-Webhooks/1.0`
- **Raw body JSON (exact bytes signed):**
  ```json
  {
    "id": "6c2b8f0e-3f7a-4d0c-9a51-0d1f6c9e2a10",
    "type": "workspace.updated",
    "version": 1,
    "occurred_at": "2026-12-23T12:00:00Z",
    "workspace_id": "a7d4...",
    "request_id": "b3e0c7a2-...",
    "actor": { "type": "member", "id": "e19f..." },
    "data": { ... }
  }
  ```
- **Signature formula:** `HMAC-SHA256(secret, f"{t}.".encode("ascii") + raw_body)` hex-encoded lowercase.
- **Verification note:** Receivers verify over the **raw** bytes using `hmac.compare_digest` and reject timestamps outside a default 5-minute window.

## 2. Retry & Backoff Policy (`modora/settings.py`)

| Setting | Default | Meaning |
| --- | --- | --- |
| `WEBHOOK_DELIVERY_TIMEOUT_SECONDS` | `5` | Socket connect + read timeout |
| `WEBHOOK_DELIVERY_MAX_ATTEMPTS` | `5` | 1 initial attempt + 4 retries |
| `WEBHOOK_DELIVERY_BACKOFF_SECONDS` | `(60, 300, 1800, 7200)` | Delay after attempt 1, 2, 3, 4 |
| `WEBHOOK_DELIVERY_STALE_SECONDS` | `120` | Reclaim stale `delivering` rows after 2 min |
| `WEBHOOK_DELIVERY_SWEEP_BATCH` | `100` | Max deliveries queued per 30s sweep |

- Any `2xx` marks `succeeded`.
- `3xx` redirects are NOT followed (`redirect_not_allowed`).
- All non-`2xx` outcomes retry until `attempt_count >= WEBHOOK_DELIVERY_MAX_ATTEMPTS`, then transition to `exhausted`.
