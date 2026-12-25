# Quickstart — Verify P2.06 Delivery Inspection & Replay

**Feature** P2.06 · **Branch** `018-delivery-inspection-replay`

```bash
uv run ruff check . && uv run ruff format --check .
bash scripts/verify-backend.sh
cd frontend && npm run typecheck && npm run build && npm run test:e2e
```

Expected:
- Zero new migrations and zero new dependencies.
- OpenAPI drift test passes with the 3 new `/v1/webhook_deliveries*` paths.
- Query-count, date-bound, isolation, replay idempotency, and EN/AR Playwright tests all pass.
