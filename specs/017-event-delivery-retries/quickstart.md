# Quickstart — Verify P2.05 Event Outbox & Signed Delivery Retries

**Feature** P2.05 · **Branch** `017-event-delivery-retries`

```bash
uv run ruff check . && uv run ruff format --check .
bash scripts/verify-backend.sh
```

Expected:
- Migration `integrations.0005_webhook_deliveries` applies cleanly with zero drift.
- Rollback leaves zero events, zero deliveries, and zero queued Celery tasks.
- Dual-secret `Modora-Signature` verification, SSRF/no-redirect, exponential backoff, exhaustion, and `skip_locked` concurrency tests all pass.
