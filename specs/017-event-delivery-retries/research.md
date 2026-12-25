# Research — Persist Committed Events & Retry Signed Deliveries

**Feature** P2.05 · **Branch** `017-event-delivery-retries` · **Date** 2026-12-23 · [Specification](spec.md)

## Existing Codebase Findings

- `apps/integrations/application/events.py` already enforces `connection.in_atomic_block` in `record_workspace_created()` and `record_workspace_updated()`.
- `apps/integrations/models.py` already defines `Event` (`id`, `workspace`, `type`, `version`, `occurred_at`, `request_id`, `actor_type`, `actor_id`, `data`).
- `modora/settings.py` defines `CELERY_TASK_SOFT_TIME_LIMIT = 10` and `CELERY_TASK_TIME_LIMIT = 15`. Therefore `WEBHOOK_DELIVERY_TIMEOUT_SECONDS = 5` fits comfortably inside Celery's 10s soft time limit!
- `pyproject.toml` has no `httpx`/`requests` dependency; using Python 3.12 stdlib `http.client` + `ssl` + `socket` provides **exact IP-pinned TLS connections** with zero redirects and **zero new dependencies**.

## Key Design Decisions

### Decision 1 — Two-phase DB claim + lock-free HTTP send
1. Short transaction 1: `SELECT ... FROM integrations_webhookdelivery WHERE id = %s AND status = 'pending' FOR UPDATE SKIP LOCKED`. Verify `attempt_count < max_attempts`, transition `status = 'delivering'`, increment `attempt_count`, set `last_attempt_at = now`, commit.
2. Outside DB transaction: resolve & validate DNS/IP, decrypt active signing secrets, sign raw body bytes, send HTTP `POST` with IP pinning and 5s timeout, discard response body.
3. Short transaction 2: insert `WebhookDeliveryAttempt` row and transition `WebhookDelivery` to `succeeded`, `pending` (with `next_retry_at`), or `exhausted`.

### Decision 2 — Exact IP-pinned TLS via stdlib `http.client`
To defeat DNS rebinding (TOCTOU between DNS check and `connect()`):
- Resolve host once via `socket.getaddrinfo(host, port, type=SOCK_STREAM)`.
- Validate **every** returned IP against `DestinationUrlValidator` blocklist (fail with `ssrf_blocked` if any IP is unsafe).
- Open a TCP socket directly to the first validated IP, wrap with `ssl.create_default_context().wrap_socket(sock, server_hostname=host)` for HTTPS, and send HTTP/1.1 `POST` with explicit `Host` header.
- Never follow `3xx` redirects. Never read/buffer the response body beyond the status line.

### Decision 3 — Multi-secret `Modora-Signature` format
Matches `docs/contract-conventions.md` Part B §6:
```text
Modora-Event-Id: <event.id>
Modora-Event-Type: <event.type>
Modora-Signature: t=<unix_seconds>,v1=<hex1>,v1=<hex2>
```
Each `v1=` is `hmac.new(secret.encode("utf-8"), f"{t}.".encode("ascii") + raw_body, hashlib.sha256).hexdigest()`. Multiple `v1=` entries appear automatically whenever a rotated secret is still inside its 24h overlap window (`revoked_at IS NULL AND (expires_at IS NULL OR expires_at > now)`).

### Decision 4 — Periodic outbox sweep for resilience
`integrations.sweep_pending_deliveries` runs every 30s via Celery Beat, claiming up to 100 rows where:
- `status="pending"` AND (`next_retry_at IS NULL OR next_retry_at <= now`), OR
- `status="delivering"` AND `last_attempt_at <= now - 120s` (stale worker crash recovery).
