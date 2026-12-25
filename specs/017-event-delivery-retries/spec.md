# Feature Specification — Persist Committed Events & Retry Signed Deliveries

**Feature** P2.05 · **Branch** `017-event-delivery-retries` · **Created** 2026-12-23 · **Status** Planned

## User Scenarios & Testing

### User Story 1 — Atomically record events and fan out deliveries (P1)

As a platform engineer, I want every committed business transition to persist its `Event` and matching `WebhookDelivery` outbox rows inside the same PostgreSQL transaction, dispatching delivery jobs only after commit so rollbacks never leak ghost webhooks.

**Independent test.** Commit a `workspace.updated` transaction with two subscribed active endpoints and one disabled/unsubscribed endpoint; verify exactly 1 `Event` and 2 `pending` `WebhookDelivery` rows exist and jobs enqueue post-commit. Force a rollback and verify 0 events, 0 deliveries, and 0 queued tasks.

1. **Given** an active DB transaction and active endpoints subscribed to `event.type`, **when** `record_event()` runs, **then** it creates the `Event` and one `WebhookDelivery` (`status="pending"`, `attempt_count=0`) per matching active endpoint in the same transaction.
2. **Given** the outer transaction commits, **when** `transaction.on_commit` fires, **then** Celery tasks are enqueued with **only** `delivery_id` (no payload, no secrets).
3. **Given** the outer transaction rolls back, **when** the request finishes, **then** zero `Event` rows, zero `WebhookDelivery` rows, and zero Celery tasks exist.
4. **Given** broker publish fails transiently after commit, **when** the periodic outbox sweep runs, **then** due `pending` deliveries are picked up and dispatched.

### User Story 2 — Deliver signed webhooks with SSRF protection and dual-secret rotation (P1)

As a webhook receiver developer, I want every delivery signed with timestamped HMAC-SHA256 over the raw JSON body (`Modora-Signature`) and sent safely with no redirects and fresh SSRF validation so I can verify authenticity and rotate secrets with zero downtime.

**Independent test.** Deliver an event to a local test receiver with both a primary secret and an overlapping rotated secret still within its 24h grace period; verify `Modora-Event-Id`, `Modora-Event-Type`, and `Modora-Signature: t=<unix>,v1=<hex1>,v1=<hex2>` match the exact raw body bytes. Point a destination at a redirect or private/metadata IP and verify delivery fails without following the redirect or sending data.

1. **Given** a due `WebhookDelivery`, **when** the worker processes it, **then** it builds the canonical event envelope JSON bytes once, re-validates destination DNS/IP against the SSRF blocklist (no DB locks held during HTTP), signs `f"{t}.{raw_body}"` with every active `WebhookSigningSecret` (primary + non-expired overlap), and sends a `POST` with bounded timeout and redirects disabled.
2. **Given** the receiver returns any `2xx` status within the timeout, **when** the response finishes, **then** the attempt records `response_status`, `duration_ms`, and `error_code=None`, and the delivery transitions to `succeeded`.
3. **Given** the destination resolves to a private/loopback/link-local/metadata IP or returns a `3xx` redirect, **when** delivery runs, **then** the send is rejected/not followed, recorded as a failed attempt (`ssrf_blocked` / `redirect_not_allowed`), and retried or exhausted according to policy.

### User Story 3 — Retry with bounded exponential backoff and independent exhaustion (P1)

As a workspace owner, I want failing endpoints retried automatically with bounded exponential backoff and identical `event.id` without blocking healthy endpoints, and marked `exhausted` once retries run out.

**Independent test.** Subscribe two endpoints to the same event: Endpoint A returns `500`, Endpoint B returns `200`. Confirm Endpoint B transitions immediately to `succeeded` on attempt 1 while Endpoint A retries with increasing `next_retry_at`, preserving the exact same `Modora-Event-Id`, and marks `exhausted` after `MAX_ATTEMPTS` (default 5).

1. **Given** a delivery attempt fails (timeout, connection error, redirect, non-`2xx`, SSRF block), **when** `attempt_count < MAX_ATTEMPTS`, **then** the delivery returns to `pending` with `next_retry_at = now + backoff(attempt_count)`.
2. **Given** a delivery reaches `attempt_count == MAX_ATTEMPTS` on failure, **when** the attempt finishes, **then** the delivery transitions to `exhausted` with `next_retry_at = None`, preserving all `WebhookDeliveryAttempt` rows for P2.06 history/replay.
3. **Given** a receiver returns `200` on attempt 1 for Endpoint B and `500` for Endpoint A, **when** both run, **then** Endpoint A's failure never delays or blocks Endpoint B.

### Edge Cases

- DB row locks are **never** held during DNS lookup, secret decryption (if slow), or outbound HTTP `POST` calls. Worker claims the row in a short transaction (`pending` → `delivering` with `select_for_update(skip_locked=True)`), commits, sends HTTP outside the transaction, then records the outcome in a second short transaction.
- Worker crash while `status="delivering"` is recovered by the periodic sweep when `last_attempt_at` is older than a stale-claim threshold (e.g., 2 minutes).
- If an endpoint is `disabled` before a queued delivery runs, the worker skips sending and records no HTTP call (marking `error_code="endpoint_disabled"` or leaving ready for manual replay — default: mark `exhausted` with attempt `error_code="endpoint_disabled"` so it never loops silently).
- If an endpoint has zero active (non-expired, non-revoked) signing secrets at send time, fail the attempt with `error_code="no_active_secret"` without sending an unsigned webhook.
- Never log plaintext signing secrets, raw ciphertext, or full response bodies from customer receivers.
- Existing P1 `record_workspace_created` / `record_workspace_updated` callers keep working identically (delegating to `record_event`).

## Requirements

- **FR-001** Persist `WebhookDelivery` and `WebhookDeliveryAttempt` in `apps/integrations/models.py` (additive migration `0005_webhook_deliveries.py`) with unique `(event, endpoint)` delivery constraint, unique `(delivery, attempt_number)` attempt constraint, status checks, and outbox/history indexes.
- **FR-002** Provide `record_event(...)` inside `apps/integrations/application/events.py` requiring an active DB transaction, persisting `Event` + matching active `WebhookDelivery` rows atomically, and registering `transaction.on_commit` Celery dispatches with only `delivery_id`. Keep `record_workspace_created` and `record_workspace_updated` backwards-compatible.
- **FR-003** Implement delivery claim, payload construction, multi-secret HMAC-SHA256 signing (`Modora-Event-Id`, `Modora-Event-Type`, `Modora-Signature: t=<unix>,v1=<hex>,...`), and outcome persistence in `apps/integrations/application/delivery.py` with **zero DB locks held during HTTP calls**.
- **FR-004** Implement safe outbound HTTP transport in `apps/integrations/infrastructure/http_delivery.py` (stdlib `http.client` / `ssl` — zero new dependencies) that re-validates destination IP against the SSRF blocklist at send time, pins the validated IP for the socket connection while preserving TLS SNI/`Host`, disables redirects, and enforces bounded connect/read timeout (default `5s`).
- **FR-005** Configure bounded exponential backoff (`WEBHOOK_DELIVERY_BACKOFF_SECONDS = (60, 300, 1800, 7200)` — 4 retries after initial attempt = `MAX_ATTEMPTS = 5`), Celery delivery task `integrations.deliver_webhook`, and periodic sweep task `integrations.sweep_pending_deliveries` (every 30s, batch cap `100`).
- **FR-006** Ensure strict per-endpoint independence and identical `event.id` / payload across every retry attempt.
- **FR-007** Add zero new Python runtime dependencies.

## Invariants & Allowed Transitions

- **Unique delivery:** At most one `WebhookDelivery` row per `(event_id, endpoint_id)`.
- **Unique attempt number:** Strictly sequential `attempt_number` (`1..MAX_ATTEMPTS` for automatic delivery; higher values reserved for P2.06 manual replay) unique per `delivery_id`.
- **Delivery state machine:**
  - `pending` → `delivering` (worker claim with `skip_locked=True`)
  - `delivering` → `succeeded` (HTTP `2xx` received; terminal)
  - `delivering` → `pending` (failure with `attempt_count < MAX_ATTEMPTS`, `next_retry_at` set)
  - `delivering` → `exhausted` (failure with `attempt_count >= MAX_ATTEMPTS`, `next_retry_at = None`)
  - `delivering` → `pending` (stale-claim recovery sweep)
- **Outbox atomicity:** No `Event` is committed without its matching `WebhookDelivery` rows; no delivery task is dispatched before commit.

## Permissions & Security

- Outbox/worker is internal (Celery only; no public HTTP endpoint in P2.05).
- DNS rebinding protection: re-resolve and validate destination IP at send time, then connect directly to the validated IP with TLS hostname verification (`server_hostname` / `Host` header).
- Redirects are never followed.
- Receiver response bodies are discarded immediately (never stored, bounded read skipped/ignored after status line).
- Minimal event payload rule from `docs/contract-conventions.md` Part B §3 continues to apply (no personal contact details, notes, secrets, or payment data).

## Failure Cases & Error Codes (`WebhookDeliveryAttempt.error_code`)

| Error code | Meaning |
| --- | --- |
| `http_error` | Receiver returned non-`2xx` (non-`3xx`) HTTP status |
| `redirect_not_allowed` | Receiver returned `3xx` redirect (not followed) |
| `timeout` | Connect or read exceeded `WEBHOOK_DELIVERY_TIMEOUT_SECONDS` (5s) |
| `connection_error` | TCP/TLS failure or DNS resolution error |
| `ssrf_blocked` | Resolved IP matched private/loopback/link-local/metadata/reserved range |
| `endpoint_disabled` | Endpoint was disabled before delivery attempt ran |
| `no_active_secret` | No valid (non-expired, non-revoked) signing secret available |

## Success Criteria

- **SC-001** Committing a transaction with `record_event()` atomically persists `Event` and matching active `WebhookDelivery` rows and enqueues Celery tasks only post-commit; rollback leaves 0 events, 0 deliveries, and 0 queued tasks.
- **SC-002** Outbound deliveries send exact raw JSON body with `Modora-Event-Id`, `Modora-Event-Type`, and valid `Modora-Signature` (single `v1=` normally, multiple `v1=` during active 24h rotation grace window), verified with constant-time HMAC-SHA256.
- **SC-003** SSRF-blocked destinations and `3xx` redirects fail safely with no redirect followed and no internal network request sent; DNS rebinding is blocked by IP pinning.
- **SC-004** Failing endpoints retry with bounded exponential backoff keeping the exact same `event.id`, transition to `exhausted` at `MAX_ATTEMPTS = 5`, never block healthy endpoints, and pass `bash scripts/verify-backend.sh` including PostgreSQL concurrency (`skip_locked`) claim tests.

## Dependencies and Assumptions

- Builds on P2.04 (`WebhookEndpoint`, `WebhookSigningSecret`, Fernet cipher, `DestinationUrlValidator`).
- Reuses Celery + Beat configured in `modora/settings.py`.
- History read & manual replay API/UI belong to P2.06.
