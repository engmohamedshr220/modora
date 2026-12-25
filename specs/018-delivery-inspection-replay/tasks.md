# Implementation Tasks — Inspect Failures & Replay Authorized Events

**Feature** P2.06 · **Branch** `018-delivery-inspection-replay`

[Spec](spec.md) · [Plan](plan.md) · [Data model](data-model.md) · [HTTP contract](contracts/http.md) · [Quickstart](quickstart.md)

## Phase 1 — Backend Service & API (User Stories 1–2)

- [X] T001 [P] Add `WEBHOOK_DELIVERY_HISTORY_LIMITS` (`list`, `replay`) to `modora/settings.py`. **Prerequisite** none.
- [X] T002 Create `apps/integrations/application/delivery_history.py` implementing `list_deliveries` (with `select_related("event", "endpoint")`, allow-listed filters, paired 31-day date-range bounds), `get_delivery` (delivery + ordered sanitized attempts), and `replay_delivery` (owner lock, `exhausted`/`succeeded` + active endpoint check, `IdempotencyService.run_atomic`, `transaction.on_commit` dispatch of `delivery_id` only). Wire in `apps/integrations/bootstrap.py`. **Prerequisite** T001.
- [X] T003 Create `apps/integrations/api/deliveries.py`, register the 3 routes in `apps/integrations/api/urls.py`, extend `apps/identity/api/session_transport.py` for `/v1/webhook_deliveries*`, and update `modora/api/openapi.py` (3 paths, 3 operations). **Prerequisite** T002.

**Blocking checkpoint.** Run `uv run ruff check . && uv run pytest tests/test_openapi_contract.py`.

## Phase 2 — Backend Verification

- [X] T004 Add `apps/integrations/tests/test_delivery_history.py` testing cursor pagination, all filters, paired 31-day date bounds, N+1 query bound, `404` two-workspace isolation, replay state checks (`pending`/`delivering`/disabled endpoint → `409`), idempotent replay (`Idempotent-Replayed: true`, single task dispatch), preserved attempt history, and identical `Modora-Event-Id`. **Prerequisite** T003.

## Phase 3 — Bilingual Frontend UI & E2E (User Story 3)

- [X] T005 [US3] Create `frontend/src/workspaces/deliveryApi.ts` and `frontend/src/workspaces/WorkspaceWebhookDeliveries.tsx`, mount in `frontend/src/workspaces/WorkspacePage.tsx`, and add EN/AR copy in `frontend/src/i18n/messages.ts`. **Prerequisite** T003. *(API client named `frontend/src/workspaces/webhookDeliveryApi.ts`.)*
- [X] T006 [US3] Add `frontend/tests/workspace-webhook-deliveries.spec.ts` covering EN/AR status & endpoint filters, sanitized attempt detail view, and inline-confirmed replay with `crypto.randomUUID()` idempotency key. **Prerequisite** T005.
- [X] T007 Run `bash scripts/verify-backend.sh` and `cd frontend && npm run typecheck && npm run build && npm run test:e2e`. **Prerequisite** T004, T006.
