# Tasks: Order Submission & Price Snapshots (P11.02)

**Feature**: `065-order-submission-snapshots` | **Prerequisites**: `064-menu-items-availability` (T001–T008)

## Phase 1: Cross-Module Selector & Domain Pricing

- [x] **T001** [P] — Create `apps/customers/application/order_customers.py` exposing `OrderCustomerInfo` and `get_active_order_customer(workspace_id, customer_id)`.
  - **Check**: `ruff check apps/customers/application/order_customers.py`.
- [x] **T002** [P] — Implement pure stdlib `apps/orders/domain/order_pricing.py` (line-item request validation, duplicate `menu_item_id` check, quantity bounds `1..999`, max 50 items, exact integer `line_total_minor` / `subtotal_minor` / `total_minor` / `item_count` calculation, `format_order_number`, guest contact validation, `generate_public_status_token` / `digest_public_status_token` / `verify_public_status_token`).
  - **Check**: `pytest apps/orders/tests/test_order_pricing.py` passes.

## Phase 2: Application & API Submission

- [x] **T003** (depends on T001, T002) — Implement `apps/orders/application/order_selectors.py` (snapshot formatting with `prefetch_related("line_items")`, public non-PII status serializer) and `submit_order` / `submit_public_order` in `apps/orders/application/order_service.py` following `Workspace -> OrderSequence -> MenuItem(id) -> Order` lock order, `IdempotencyService`, and transactional `order.submitted` event + audit.
  - **Check**: `ruff check apps/orders/`.
- [x] **T004** (depends on T003) — Implement `POST /v1/orders` in `apps/orders/api/order_views.py` and `POST /v1/public/profiles/<str:slug>/orders` in `apps/orders/api/public_order_views.py` with `apps/orders/api/order_serializers.py`. Wire routes in `apps/orders/api/urls.py` and update `modora/api/openapi.py`.
  - **Check**: `pytest apps/orders/tests/test_order_submission.py` passes (including PostgreSQL `TransactionTestCase` concurrency test for `OrderSequence`, snapshot immutability test, and `Idempotency-Key` replay/mismatch tests).

## Phase 3: Public Ordering UI

- [x] **T005** (depends on T004) — Implement `frontend/src/public/publicOrderApi.ts` and `frontend/src/public/PublicMenuOrder.tsx` (bilingual EN/AR menu browse, cart with integer minor-unit display, guest order submission with `Idempotency-Key`, order confirmation displaying `order_number` and one-time status lookup), and mount inside `frontend/src/public/PublicProfilePage.tsx`.
  - **Check**: `cd frontend && npm run typecheck && npm run lint && npm run build`.

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
