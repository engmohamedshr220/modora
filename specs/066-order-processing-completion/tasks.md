# Tasks: Order Processing & Completion (P11.03)

**Feature**: `066-order-processing-completion` | **Prerequisites**: `065-order-submission-snapshots` (T001–T004)

## Phase 1: Order List, Detail & Transitions (Backend)

- [x] **T001** — Complete `list_orders`, `get_order`, `transition_order` (`confirm`, `prepare`, `ready`, `complete`, `cancel`), and `get_public_order_status` in `apps/orders/application/order_service.py` and `apps/orders/application/order_selectors.py` (with signed cursor pagination, `prefetch_related("line_items")`, `If-Match`, optional `Idempotency-Key`, and transactional PII-free events/audit).
  - **Check**: `ruff check apps/orders/`.
- [x] **T002** (depends on T001) — Wire `GET /v1/orders`, `GET /v1/orders/<uuid:order_id>`, `POST /v1/orders/<uuid:order_id>/{confirm,prepare,ready,complete,cancel}` in `apps/orders/api/order_views.py`, `GET /v1/public/profiles/<str:slug>/orders/<uuid:order_id>` in `apps/orders/api/public_order_views.py`, `apps/orders/api/urls.py`, and `modora/api/openapi.py`.
  - **Check**: `pytest apps/orders/tests/` passes (unit + API + O(1) query-count + PostgreSQL `TransactionTestCase` concurrency + public status token security).

## Phase 2: Bilingual Operator Order Queue UI

- [x] **T003** (depends on T002) — Implement `frontend/src/workspaces/ordersApi.ts`, `frontend/src/workspaces/WorkspaceOrders.tsx` (status filters, cursor pagination, line-item snapshot expansion, Confirm / Prepare / Ready / Complete / `<dialog>` Cancel actions, and private order creation form), add bilingual `ordersMessages` in `frontend/src/i18n/messages.ts`, and mount `WorkspaceOrders` in `frontend/src/workspaces/WorkspacePage.tsx`.
  - **Check**: `cd frontend && npm run typecheck && npm run lint && npm run build`.

## Phase 3: Full P11 Verification Gate

- [x] **T004** (depends on T002, T003) — Run full P11 verification suite:
  - `ruff check . && ruff format --check .`
  - `pytest apps/orders/tests/ apps/workspaces/tests/ apps/integrations/tests/`
  - `cd frontend && npm run typecheck && npm run lint && npm run build`
  - **Check**: All gates exit 0 with zero warnings or skipped P11 tests.

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
