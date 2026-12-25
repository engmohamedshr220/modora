# Implementation Plan — Inspect Failures & Replay Authorized Events

**Feature** P2.06 · **Branch** `018-delivery-inspection-replay` · **Date** 2026-12-23 · [Specification](spec.md)

## Summary

Add owner-scoped webhook delivery history reads (cursor-paginated, filtered, N+1-free) and safe idempotent manual replay (reusing P2.03 `IdempotencyService.run_atomic` and P2.05 `integrations.deliver_webhook`), plus a bilingual AR/EN RTL/LTR dashboard view (`WorkspaceWebhookDeliveries.tsx`). Zero new migrations and zero new dependencies.

## Project Structure

| Path | Responsibility |
| --- | --- |
| `apps/integrations/application/delivery_history.py` | `DeliveryHistoryService` (`list_deliveries`, `get_delivery`, `replay_delivery`) with `select_related("event", "endpoint")`, paired 31-day date-range validation, owner lock ordering, `IdempotencyService.run_atomic`, and `transaction.on_commit` dispatch. |
| `apps/integrations/bootstrap.py` | Wire `delivery_history()` with `SignedCursorCodec("modora.webhook_deliveries.cursor.v1")`, `SharedRateLimiter`, and `IdempotencyService`. |
| `apps/integrations/api/deliveries.py`, `apps/integrations/api/urls.py` | HTTP endpoints for list, detail, and replay. |
| `apps/identity/api/session_transport.py` | Extend browser path recognition for `/v1/webhook_deliveries*`. |
| `modora/api/openapi.py` | Add the 3 new `/v1/webhook_deliveries*` paths (3 operations). |
| `modora/settings.py` | Add `WEBHOOK_DELIVERY_HISTORY_LIMITS` (`list`, `replay`). |
| `frontend/src/workspaces/deliveryApi.ts`, `frontend/src/workspaces/WorkspaceWebhookDeliveries.tsx`, `frontend/src/workspaces/WorkspacePage.tsx`, `frontend/src/i18n/messages.ts` | Bilingual AR/EN RTL/LTR delivery history filters, sanitized attempt detail view, and inline-confirmed manual replay. |
| `apps/integrations/tests/test_delivery_history.py`, `frontend/tests/workspace-webhook-deliveries.spec.ts` | Pagination, filters, date bounds, N+1 query count, replay idempotency, cross-tenant `404`, and EN/AR Playwright E2E. |

## Execution Order

1. Add `WEBHOOK_DELIVERY_HISTORY_LIMITS`, `delivery_history.py`, and bootstrap wiring.
2. Add HTTP handlers, URLs, `SessionResponseMiddleware` path recognition, and `modora/api/openapi.py` entries.
3. Add backend tests (`test_delivery_history.py`) and verify OpenAPI drift test.
4. Add bilingual frontend UI (`WorkspaceWebhookDeliveries.tsx`) and Playwright E2E (`workspace-webhook-deliveries.spec.ts`).

## Planning Artifacts

[Research](research.md) · [Data model](data-model.md) · [HTTP contract](contracts/http.md) · [Quickstart](quickstart.md) · [Tasks](tasks.md)
