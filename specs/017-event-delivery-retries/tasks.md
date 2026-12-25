# Implementation Tasks — Persist Committed Events & Retry Signed Deliveries

**Feature** P2.05 · **Branch** `017-event-delivery-retries`

[Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [Delivery contract](contracts/delivery.md) · [Quickstart](quickstart.md)

## Phase 1 — Foundation

- [X] T001 [P] Create `apps/integrations/domain/delivery.py` (pure Python: `build_event_envelope()`, `sign_payload(raw_body, secrets, timestamp)`, `backoff_delay(attempt_count, schedule)`, `DELIVERY_STATUSES`, `ERROR_CODES`). **Prerequisite** none.
- [X] T002 Add `WebhookDelivery` and `WebhookDeliveryAttempt` to `apps/integrations/models.py` and create `apps/integrations/migrations/0005_webhook_deliveries.py` matching [data-model.md](data-model.md). **Prerequisite** T001.
- [X] T003 [P] Create `apps/integrations/infrastructure/http_delivery.py` using stdlib `socket`, `ssl`, `http.client` with fresh SSRF resolution + IP pinning, TLS SNI/`Host`, no redirects, 5s timeout, and discarded response body. **Prerequisite** none.
- [X] T004 [P] Add `WEBHOOK_DELIVERY_*` settings and 30s `integrations-delivery-sweep` entry to `CELERY_BEAT_SCHEDULE` in `modora/settings.py`. **Prerequisite** none.

**Blocking checkpoint.** Run `uv run ruff check apps/integrations modora/settings.py`.

## Phase 2 — Outbox Fan-Out & Delivery Engine (User Stories 1–3)

- [X] T005 [US1] Update `apps/integrations/application/events.py` with `record_event(...)` persisting `Event` + matching active `WebhookDelivery` rows in the same DB transaction and calling `transaction.on_commit` to enqueue `delivery_id` only; delegate `record_workspace_created` and `record_workspace_updated` to it. **Prerequisite** T002.
- [X] T006 [US2] [US3] Create `apps/integrations/application/delivery.py` implementing two-phase `deliver_webhook(delivery_id)` (short `skip_locked` claim → lock-free HTTP send with multi-secret signing → short outcome commit) and bounded `sweep_pending_deliveries()`. **Prerequisite** T001–T005.
- [X] T007 [US1] [US2] [US3] Add `@shared_task` handlers `integrations.deliver_webhook` and `integrations.sweep_pending_deliveries` in `apps/integrations/tasks.py`. **Prerequisite** T006.

## Phase 3 — Tests & Verification

- [X] T008 [P] Add `apps/integrations/tests/test_event_outbox.py` verifying atomic commit, rollback (0 events / 0 deliveries / 0 tasks), active/disabled/unsubscribed filtering, and `on_commit` dispatch with IDs only. **Prerequisite** T005. *(Implemented consolidated in `apps/integrations/tests/test_delivery_pipeline.py`.)*
- [X] T009 [P] Add `apps/integrations/tests/test_webhook_delivery.py` verifying HMAC-SHA256 signature (single + dual-secret overlap), `2xx`, `3xx` no-redirect, `500` exponential backoff, `exhausted` at max attempts, SSRF/DNS-rebinding block, and per-endpoint independence. **Prerequisite** T007. *(Implemented consolidated in `apps/integrations/tests/test_delivery_pipeline.py`.)*
- [X] T010 [P] Add `apps/integrations/tests/test_delivery_concurrency.py` (`TransactionTestCase`) verifying `skip_locked` claim prevents double-sends and stale-claim sweep recovers crashed `delivering` rows. **Prerequisite** T007. *(Implemented consolidated in `apps/integrations/tests/test_delivery_pipeline.py`.)*
- [X] T011 Run `bash scripts/verify-backend.sh`. **Prerequisite** T008–T010.
