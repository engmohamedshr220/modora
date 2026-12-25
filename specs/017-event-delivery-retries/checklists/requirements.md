# Specification Quality Checklist — Persist Committed Events & Retry Signed Deliveries

**Created** 2026-12-23 · [Specification](../spec.md)

- [x] `WebhookDelivery` and `WebhookDeliveryAttempt` models enforce unique `(event, endpoint)` and `(delivery, attempt_number)` constraints.
- [x] Transactional outbox commits `Event` + `WebhookDelivery` together and dispatches Celery jobs only post-commit with `delivery_id` only.
- [x] Two-phase `skip_locked` claim keeps DB locks completely clear of DNS lookup and outbound HTTP calls.
- [x] Stdlib IP-pinned sender enforces SSRF blocklist at send time, disables redirects, enforces 5s timeout, and signs with all active secrets (`v1=` overlap).
- [x] Bounded exponential backoff, exhaustion, stale-claim recovery, and per-endpoint independence are fully specified and testable.
