# Specification Quality Checklist — Inspect Failures & Replay Authorized Events

**Created** 2026-12-23 · [Specification](../spec.md)

- [x] Zero new migrations and zero new dependencies required.
- [x] `GET /v1/webhook_deliveries` enforces allow-listed filters, paired 31-day UTC date bounds, cursor pagination, and N+1-free `select_related`.
- [x] `POST /v1/webhook_deliveries/{id}/replay` reuses P2.03 `IdempotencyService.run_atomic`, preserves prior attempt history, reuses identical `event.id`, and dispatches post-commit.
- [x] `/v1/openapi.json` updated in lockstep with the P2.02 drift test.
- [x] Bilingual AR/EN RTL/LTR `WorkspaceWebhookDeliveries.tsx` covers filtering, attempt inspection, and confirmed replay.
