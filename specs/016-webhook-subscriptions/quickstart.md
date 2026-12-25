# Quickstart — Verify P2.04 Webhook Endpoints

**Feature** P2.04 · **Branch** `016-webhook-subscriptions`

```bash
uv run ruff check . && uv run ruff format --check .
bash scripts/verify-backend.sh
cd frontend && npm run typecheck && npm run build && npm run test:e2e
```

Expected:
- Migration `integrations.0004_webhook_endpoints` applies cleanly with zero drift.
- OpenAPI route-coverage drift test passes with the 5 new `/v1/webhook_endpoints*` paths (7 operations).
- SSRF, encryption, two-workspace isolation, concurrent rotation, and EN/AR Playwright E2E tests all pass.
