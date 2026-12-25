# Implementation Plan — Persist Committed Events & Retry Signed Deliveries

**Feature** P2.05 · **Branch** `017-event-delivery-retries` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Turn `apps/integrations/application/events.py` into a transactional outbox that persists `Event` and matching active `WebhookDelivery` rows together inside the caller's DB transaction and dispatches Celery jobs only after commit. Deliver events lock-free via IP-pinned HTTPS (`http.client`/`ssl`), multi-secret HMAC-SHA256 signing (`Modora-Signature`), no redirects, bounded exponential backoff, and per-endpoint exhaustion.

## Project Structure

| Path | Responsibility |
| --- | --- |
| `apps/integrations/domain/delivery.py` | Pure state transition helpers, `build_event_envelope()`, `sign_payload()`, `backoff_delay(attempt_count)`. |
| `apps/integrations/models.py`, `apps/integrations/migrations/0005_webhook_deliveries.py` | `WebhookDelivery` and `WebhookDeliveryAttempt` models, unique & check constraints, outbox/history indexes. |
| `apps/integrations/infrastructure/http_delivery.py` | Stdlib `http.client`/`ssl` IP-pinned sender with fresh SSRF validation, no redirects, bounded 5s timeout, discarded response body. |
| `apps/integrations/application/events.py` | `record_event(...)` transactional outbox fan-out + `transaction.on_commit` dispatch; keep `record_workspace_created`/`record_workspace_updated` compatible. |
| `apps/integrations/application/delivery.py` | `deliver_webhook(delivery_id)` two-phase claim + lock-free HTTP send + outcome persistence, and `sweep_pending_deliveries()`. |
| `apps/integrations/tasks.py` | Celery tasks `integrations.deliver_webhook` and `integrations.sweep_pending_deliveries`. |
| `modora/settings.py` | Delivery timeout, max attempts, backoff tuple, stale-claim threshold, sweep batch size, 30s Celery Beat entry. |
| `apps/integrations/tests/test_event_outbox.py` | Commit vs rollback atomicity, `on_commit` dispatch with `delivery_id` only, active/disabled/unsubscribed filtering. |
| `apps/integrations/tests/test_webhook_delivery.py` | Signature verification (single + dual-secret overlap), `2xx`, `3xx` no-redirect, `500` backoff, `exhausted`, SSRF/DNS-rebinding block, endpoint independence. |
| `apps/integrations/tests/test_delivery_concurrency.py` | `TransactionTestCase` verifying `skip_locked` claim safety and stale-claim recovery. |

## Execution Order

1. Add `domain/delivery.py`, models/migration `0005`, settings, and `infrastructure/http_delivery.py`.
2. Update `application/events.py` with transactional outbox fan-out + `on_commit` dispatch.
3. Add `application/delivery.py` and wire Celery tasks in `tasks.py`.
4. Add unit, outbox, delivery, SSRF, and concurrency tests; run `bash scripts/verify-backend.sh`.

## Planning Artifacts

[Research](research.md) · [Data model](data-model.md) · [Delivery contract](contracts/delivery.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)
