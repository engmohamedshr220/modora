# Research — Inspect Failures & Replay Authorized Events

**Feature** P2.06 · **Branch** `018-delivery-inspection-replay` · **Date** 2026-12-23 · [Specification](spec.md)

## Design Decisions

1. **Zero new migrations:** Reuses P2.05 `WebhookDelivery` and `WebhookDeliveryAttempt` plus P2.03 `IdempotencyRecord`.
2. **Reuse `IdempotencyService.run_atomic`:** Unlike credential/webhook creation, delivery replay returns **no plaintext secrets**, so it is safe and ideal to use the generic P2.03 `IdempotencyService` returning exact `202` status & body with `Idempotent-Replayed: true`.
3. **Replay triggers `transaction.on_commit`:** Inside `run_atomic`, the delivery transitions to `pending` (`next_retry_at = now`). Celery `integrations.deliver_webhook.delay(str(delivery.id))` is registered via `transaction.on_commit` **only** on the non-replayed path so idempotent replays never enqueue duplicate jobs.
4. **Attempt number continuity on replay:** When `deliver_webhook` claims a replayed delivery, it uses `attempt_count + 1` as `attempt_number` so manual replays extend the sequence cleanly without colliding with `webhook_attempt_unique_number`.
5. **Filter bounds:** `created_from` and `created_to` are paired RFC 3339 UTC bounds capped at 31 days (`MAX_DATE_SPAN = timedelta(days=31)`), matching `docs/contract-conventions.md` Part A §6.
6. **N+1 prevention:** List query uses `.select_related("event", "endpoint")` and returns lightweight summary objects (attempt count from `delivery.attempt_count`, no per-row attempts fetch). Detail query uses one `WebhookDelivery` query + one bounded `WebhookDeliveryAttempt` query ordered by `attempt_number`.
