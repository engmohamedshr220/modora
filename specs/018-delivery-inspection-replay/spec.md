# Feature Specification — Inspect Failures & Replay Authorized Events

**Feature** P2.06 · **Branch** `018-delivery-inspection-replay` · **Created** 2026-12-23 · **Status** Planned

## User Scenarios & Testing

### User Story 1 — Filter and inspect webhook delivery history (P1)

As a workspace owner, I want to list and filter my workspace's webhook deliveries and inspect each delivery's sanitized attempt history so I can diagnose failed integrations quickly.

**Independent test.** Seed deliveries across two workspaces, multiple endpoints, statuses, and dates. Query `GET /v1/webhook_deliveries` with status, endpoint, event type, and bounded date-range filters, then fetch `GET /v1/webhook_deliveries/{id}` and verify sanitized attempt history and zero cross-workspace leakage.

1. **Given** an authorized owner, **when** they call `GET /v1/webhook_deliveries`, **then** they receive a cursor-paginated `{next, previous, results}` envelope ordered by `(created_at, id)` using `limit` default 25 max 100.
2. **Given** allow-listed filters (`endpoint_id`, `event_type`, `status`, `created_from` + `created_to`), **when** valid values are supplied, **then** results filter in PostgreSQL with `select_related("event", "endpoint")` (no N+1 queries).
3. **Given** an owner requests `GET /v1/webhook_deliveries/{id}`, **when** the delivery belongs to their workspace, **then** the server returns the delivery summary plus sanitized `attempts[]` ordered by `attempt_number`.
4. **Given** a delivery in another workspace or nonexistent ID, **when** inspected, **then** the server returns identical `404 not_found`.

### User Story 2 — Replay an exhausted or succeeded delivery safely (P1)

As a workspace owner, I want to manually replay a delivery with the exact same `event.id` and payload while preserving prior attempt history so my receiver can recover after an outage or bug fix.

**Independent test.** Replay an `exhausted` delivery with `Idempotency-Key`, verify `202 Accepted` with `status: "pending"`, confirm all prior `WebhookDeliveryAttempt` rows remain intact, verify the exact same `Idempotency-Key` replays `202` with `Idempotent-Replayed: true` without re-enqueueing, and confirm the worker sends the identical `Modora-Event-Id`.

1. **Given** an `exhausted` or `succeeded` delivery whose endpoint is `active`, **when** the owner calls `POST /v1/webhook_deliveries/{id}/replay` with `Idempotency-Key`, **then** the delivery transitions to `pending` (`next_retry_at = now`), preserves all prior attempts, enqueues `integrations.deliver_webhook` via `transaction.on_commit`, and returns `202 Accepted`.
2. **Given** a delivery currently `pending` or `delivering`, or whose endpoint is `disabled`, **when** replay is attempted, **then** the server returns `409 invalid_state_transition` and makes no change.
3. **Given** a retried replay request with the same `Idempotency-Key` and fingerprint, **when** processed, **then** `IdempotencyService` returns the original `202` status and body with `Idempotent-Replayed: true` and dispatches no duplicate task.

### User Story 3 — Bilingual delivery history & replay UI (P1)

As a workspace owner using Arabic (RTL) or English (LTR), I want to filter deliveries by status and endpoint, inspect attempt outcomes, and trigger manual replay with confirmation directly inside the workspace dashboard.

**Independent test.** In Chromium Playwright tests (EN & AR), filter to `exhausted` deliveries, inspect attempt details (`response_status`, `error_code`, `duration_ms`), confirm replay, and verify status updates to `pending` with prior attempts preserved.

### Edge Cases

- Date-range filtering requires **both** `created_from` and `created_to` in RFC 3339 UTC (`Z`), with `created_from < created_to` and maximum span of **31 days**. Single-bound, inverted, or oversized spans return `400 validation_error`.
- Unknown query parameters or duplicate filter parameters return `400 validation_error` (`field: "query"`).
- `endpoint_id` pointing to another workspace returns an empty page `results: []` (never confirms whether that endpoint exists elsewhere).
- Attempt history contains only sanitized operational metadata (`attempt_number`, `started_at`, `finished_at`, `response_status`, `error_code`, `duration_ms`, `request_id`). No signing secrets, receiver response bodies, stack traces, or internal hostnames ever appear.
- Replay is protected by `SharedRateLimiter` (`replay` budget) and fails closed with `503 service_unavailable` on Redis outage.
- Replaying a delivery does NOT create a new `Event` row and keeps the exact same `Modora-Event-Id` and event payload bytes.

## Requirements

- **FR-001** Expose `GET /v1/webhook_deliveries` with cursor pagination (`modora.webhook_deliveries.cursor.v1`), allow-listed filters (`endpoint_id`, `event_type`, `status`, paired `created_from`/`created_to` max 31 days), and N+1-free queries.
- **FR-002** Expose `GET /v1/webhook_deliveries/{id}` returning delivery metadata plus sanitized `attempts[]` ordered by `attempt_number`.
- **FR-003** Expose `POST /v1/webhook_deliveries/{id}/replay` requiring owner authority (`MANAGE_WEBHOOKS`), CSRF/Origin, `Modora-Workspace`, `Idempotency-Key` via P2.03 `IdempotencyService.run_atomic`, and shared Redis rate limiting. Transitions `exhausted`/`succeeded` → `pending` (for active endpoints only), preserves attempt history, and dispatches Celery post-commit with `delivery_id` only.
- **FR-004** Return identical `404 not_found` across workspaces and enforce P2.02 RFC 9457 Problem Details + `Modora-Request-Id`.
- **FR-005** Update `modora/api/openapi.py` with the 3 new paths (3 operations) so the P2.02 route-coverage drift test stays green.
- **FR-006** Add bilingual AR/EN RTL/LTR `WorkspaceWebhookDeliveries.tsx` reusing `WorkspaceCredentials.tsx` / `WorkspaceWebhooks.tsx` patterns.
- **FR-007** Add zero new database migrations and zero new runtime dependencies.

## Invariants & Allowed Transitions

- **Replay state transitions:**
  - `exhausted` → `pending` (when endpoint is `active`)
  - `succeeded` → `pending` (when endpoint is `active`)
  - `pending` / `delivering` → rejected (`409 invalid_state_transition`)
  - Any state on `disabled` endpoint → rejected (`409 invalid_state_transition`)
- **Immutable history:** Previous `WebhookDeliveryAttempt` rows are never modified or deleted on replay.
- **Stable identity:** Replays always reuse the exact same `event.id` and payload.

## Success Criteria

- **SC-001** Filtered cursor-paginated `GET /v1/webhook_deliveries` and detail `GET /v1/webhook_deliveries/{id}` pass query-count checks (no N+1), date-range bound tests (paired bounds, max 31 days), and two-workspace isolation tests.
- **SC-002** `POST /v1/webhook_deliveries/{id}/replay` enforces `Idempotency-Key` replay (`Idempotent-Replayed: true`), rejects `pending`/`delivering`/disabled endpoint (`409`), preserves attempt history, reuses the exact `Modora-Event-Id`, and fails closed (`503`) on Redis outage.
- **SC-003** OpenAPI drift test, `bash scripts/verify-backend.sh`, and Playwright E2E tests (`frontend/tests/workspace-webhook-deliveries.spec.ts`) pass with zero new migrations and zero new dependencies.

## Dependencies and Assumptions

- Builds on P2.02 (`modora/api/`), P2.03 (`IdempotencyService`, `SharedRateLimiter`), P2.04 (`MANAGE_WEBHOOKS`, `WebhookEndpoint`), and P2.05 (`WebhookDelivery`, `WebhookDeliveryAttempt`, `integrations.deliver_webhook`).
