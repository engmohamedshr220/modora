# Tasks: Menu Items & Availability (P11.01)

**Feature**: `064-menu-items-availability` | **Prerequisites**: None (P11 foundation)

## Phase 1: Shared Platform Foundation (Cross-Module)

- [x] **T001** — Update `apps/workspaces/domain/entitlements.py`, `apps/workspaces/domain/permissions.py`, `apps/workspaces/domain/audit.py`, `apps/workspaces/application/entitlements.py`, `apps/workspaces/application/settings.py`, `apps/workspaces/application/audit.py`, and `apps/workspaces/models.py` to add `orders` entitlement (`require_orders_access`, `grant_orders`), `workspace_currency(workspace_id)`, `menu:read`/`menu:write`/`orders:read`/`orders:write` permissions, all 11 P11 audit actions, `record_menu_audit`, and `record_order_audit`. Create `apps/workspaces/migrations/0017_orders_entitlement_and_audit.py`.
  - **Check**: `pytest apps/workspaces/tests/` passes.
- [x] **T002** — Update `apps/integrations/domain/credentials.py`, `apps/integrations/domain/webhooks.py`, `apps/integrations/application/events.py`, and `apps/integrations/models.py` to widen `ApiCredential.scope_mask` to `PositiveBigIntegerField`, add bits `2^30..2^33` (`menu:read`, `menu:write`, `orders:read`, `orders:write`, max mask `17179869183`), register all 11 P11 event types, and add `record_menu_item_event` / `record_order_event`. Create `apps/integrations/migrations/0020_orders_credential_scopes_bigint.py`.
  - **Check**: `python manage.py migrate && pytest apps/integrations/tests/` passes.
- [x] **T003** [P] — Create `apps/catalog/application/order_catalog.py` exposing `OrderLocationInfo` and `get_active_order_location(workspace_id, location_id)` (zero cross-module model leakage).
  - **Check**: `ruff check apps/catalog/application/order_catalog.py`.
- [x] **T004** — Update `apps/identity/api/session_transport.py`, `modora/settings.py`, and `modora/urls.py` to register `apps.orders.apps.OrdersConfig`, `ORDERS_RATE_NAMESPACE`, `PUBLIC_ORDERS_RATE_NAMESPACE`, `ORDERS_LIMITS`, `PUBLIC_ORDERS_LIMITS`, `is_orders_path`, `is_public_orders_path`, and `path("v1/", include("apps.orders.api.urls"))`.
  - **Check**: `pytest apps/identity/tests/` passes.

## Phase 2: `apps/orders` Domain & Schema (P11.01)

- [x] **T005** (depends on T001–T004) — Scaffold `apps/orders/` (`apps.py`, `models.py`, `migrations/0001_initial.py`) with `MenuItem` (and `OrderSequence`, `Order`, `OrderLineItem` tables per P11.02/03 plans).
  - **Check**: `python manage.py makemigrations --check --dry-run && python manage.py migrate`.
- [x] **T006** [P] (depends on T005) — Implement pure stdlib domain modules: `apps/orders/domain/errors.py`, `apps/orders/domain/transitions.py` (menu + order state machines), `apps/orders/domain/menu_validation.py` (bilingual text, currency, minor-unit price, ETag format/parse).
  - **Check**: `pytest apps/orders/tests/test_menu_domain.py` passes (including AST/import check verifying zero Django/DRF imports in `apps/orders/domain/`).

## Phase 3: Application, Infrastructure & API (P11.01)

- [x] **T007** (depends on T005, T006) — Implement `apps/orders/infrastructure/rate_limit.py`, `apps/orders/application/ports.py`, `apps/orders/application/authority.py` (`OrdersAuthority` supporting session + Bearer `ApiCredential`, `orders` entitlement, `ActorScope`), `apps/orders/application/menu_selectors.py`, `apps/orders/application/menu_service.py`, and `apps/orders/bootstrap.py`.
  - **Check**: `ruff check apps/orders/`.
- [x] **T008** (depends on T007) — Implement `apps/orders/api/transport.py`, `apps/orders/api/menu_serializers.py`, `apps/orders/api/menu_views.py`, and `apps/orders/api/urls.py` for `/v1/menu_items`, `/v1/menu_items/<uuid:item_id>`, `/v1/menu_items/<uuid:item_id>/{publish,unpublish,archive}`, and `/v1/public/profiles/<str:slug>/menu`. Update `modora/api/openapi.py`.
  - **Check**: `pytest apps/orders/tests/test_menu_api.py` passes (covering CRUD, ETag/If-Match, 64-bit credential scopes, RBAC, tenant isolation, public menu filtering, events/audit).

## Phase 4: Bilingual Frontend UI (P11.01)

- [x] **T009** (depends on T008) — Implement `frontend/src/workspaces/menuApi.ts`, `frontend/src/workspaces/WorkspaceMenu.tsx`, bilingual `menuMessages` in `frontend/src/i18n/messages.ts`, and mount `WorkspaceMenu` in `frontend/src/workspaces/WorkspacePage.tsx`.
  - **Check**: `cd frontend && npm run typecheck && npm run lint && npm run build`.

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
