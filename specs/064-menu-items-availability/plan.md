# Implementation Plan: Menu Items & Availability (P11.01)

**Feature**: `064-menu-items-availability` (P11.01) | **Branch**: `feat/menus-orders` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Scaffold `apps/orders` following Modora's strict layered DDD architecture, add the shared P11 platform foundation (`orders` entitlement, RBAC permissions, audit actions, 64-bit `ApiCredential.scope_mask` widening, webhook event types, `session_transport` allowlists, settings rate limits), implement `MenuItem` persistence and dual-channel `/v1/menu_items` + public `/v1/public/profiles/{slug}/menu` APIs, and deliver the bilingual `WorkspaceMenu.tsx` UI.

## Architecture and Layer Boundaries

| Layer | Package / Files | Allowed Dependencies |
| --- | --- | --- |
| Domain | `apps/orders/domain/models.py`, `apps/orders/domain/menu_validation.py`, `apps/orders/domain/transitions.py`, `apps/orders/domain/errors.py` | Python stdlib only (`dataclasses`, `re`, `unicodedata`). Zero Django/DRF imports. |
| Application | `apps/orders/application/ports.py`, `apps/orders/application/authority.py`, `apps/orders/application/menu_selectors.py`, `apps/orders/application/menu_service.py` | `apps/orders/domain`, `apps/orders/models`, `apps/workspaces/application/{permissions,entitlements,audit,settings}.py`, `apps/integrations/application/{idempotency,events,credential_auth,credential_types}.py`, `apps/catalog/application/{publishing,order_catalog}.py`, `apps/identity/application/{sessions,ports}.py`. |
| Infrastructure | `apps/orders/infrastructure/rate_limit.py` | `modora/redis_admission.py`. |
| Wiring | `apps/orders/bootstrap.py` | Binds `MenuService`, `OrderService`, `OrdersRateLimiter`, `PublicOrdersRateLimiter`. |
| API | `apps/orders/api/transport.py`, `apps/orders/api/menu_serializers.py`, `apps/orders/api/menu_views.py`, `apps/orders/api/urls.py` | `apps/orders/bootstrap.py` and `apps/orders/application/*` DTOs/exceptions ONLY. Never imports `domain` or `models`. |

## Shared Cross-Module Additions (P11 Foundation — Done Once for P11.01–P11.03)

1. **`apps/workspaces/`**:
   - `domain/entitlements.py`: add `ORDERS = "orders"` (`unit_limit is None`).
   - `domain/permissions.py`: add `READ_MENU = "menu:read"` (`_STAFF_OPERATIONAL`), `WRITE_MENU = "menu:write"` (`_OWNER_ONLY`), `READ_ORDERS = "orders:read"` (`_STAFF_OPERATIONAL`), `WRITE_ORDERS = "orders:write"` (`_STAFF_OPERATIONAL`).
   - `domain/audit.py`: add `MENU_ITEM_CREATED`, `MENU_ITEM_UPDATED`, `MENU_ITEM_PUBLISHED`, `MENU_ITEM_UNPUBLISHED`, `MENU_ITEM_ARCHIVED` (`MENU_AUDIT_ACTIONS`) and `ORDER_SUBMITTED`, `ORDER_CONFIRMED`, `ORDER_PREPARING`, `ORDER_READY`, `ORDER_COMPLETED`, `ORDER_CANCELLED` (`ORDER_AUDIT_ACTIONS`).
   - `application/entitlements.py`: add `require_orders_access(workspace_id)` and `grant_orders(workspace_id)`.
   - `application/settings.py`: add `workspace_currency(workspace_id) -> str` (returns `Workspace.objects.values_list("currency", flat=True).get(pk=workspace_id)`).
   - `application/audit.py`: add `record_menu_audit(...)` and `record_order_audit(...)` with forbidden PII key guard (`guest_name`, `guest_email`, `guest_phone`, `notes`, `customer_name`, `email`, `phone`, `public_status_token`, `token`).
   - `models.py` + `migrations/0017_orders_entitlement_and_audit.py`: update `workspace_entitlement_valid_module_limit` and `workspace_audit_valid_action` constraints.

2. **`apps/integrations/`**:
   - `domain/credentials.py`: add `MENU_READ = "menu:read"` (`1073741824` = `2^30`), `MENU_WRITE = "menu:write"` (`2147483648` = `2^31`), `ORDERS_READ = "orders:read"` (`4294967296` = `2^32`), `ORDERS_WRITE = "orders:write"` (`8589934592` = `2^33`).
   - `models.py`: change `ApiCredential.scope_mask = models.PositiveBigIntegerField()` and update `api_cred_valid_scopes` constraint to `scope_mask__gte=1, scope_mask__lte=17179869183`.
   - `migrations/0020_orders_credential_scopes_bigint.py`: depends on `("integrations", "0019_billing_payments_credential_scopes")` and `("workspaces", "0017_orders_entitlement_and_audit")`. Sequence: `RemoveConstraint("apicredential", "api_cred_valid_scopes")` -> `AlterField("apicredential", "scope_mask", PositiveBigIntegerField())` -> `AddConstraint(..., scope_mask__lte=17179869183)`.
   - `domain/webhooks.py`: add all 11 event types (`menu.item_*`, `order.*`) to `ALLOWED_EVENT_TYPES`.
   - `application/events.py`: add `record_menu_item_event(...)` and `record_order_event(...)` (strictly PII-free).

3. **`apps/catalog/application/order_catalog.py`** (new read-only selector):
   - Exposes `OrderLocationInfo(id, workspace_id, name, is_active, is_public, branch_id, department_id)` and `get_active_order_location(workspace_id, location_id) -> OrderLocationInfo | None`.
   - Reuses existing `published_profile_workspace_id(slug)` from `apps/catalog/application/publishing.py`.

4. **`apps/identity/api/session_transport.py`**:
   - Add `is_orders_path(path)` (`/v1/menu_items`, `/v1/menu_items/...`, `/v1/orders`, `/v1/orders/...`) and `is_public_orders_path(path)` (`/v1/public/profiles/{slug}/menu`, `/v1/public/profiles/{slug}/orders`, `/v1/public/profiles/{slug}/orders/{order_id}`).
   - Wire both into `SessionResponseMiddleware`, `is_identity_browser_path`, `permitted`, and `csrf_failure`.

5. **`modora/settings.py`, `modora/urls.py`, `modora/api/openapi.py`**:
   - Add `"apps.orders.apps.OrdersConfig"` to `INSTALLED_APPS`.
   - Add `ORDERS_RATE_NAMESPACE = "modora:orders:v1"`, `PUBLIC_ORDERS_RATE_NAMESPACE = "modora:orders:public:v1"`, `ORDERS_LIMITS`, `PUBLIC_ORDERS_LIMITS`.
   - Include `path("v1/", include("apps.orders.api.urls"))` in `modora/urls.py`.
   - Register P11 schemas and paths in `modora/api/openapi.py`.

## Data Model (`apps/orders/models.py`, `apps/orders/migrations/0001_initial.py`)

`MenuItem` table (created in `0001_initial.py` together with `OrderSequence`, `Order`, `OrderLineItem` for clean single-migration P11 schema):
- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="menu_items")`
- `name_en`: `CharField(max_length=160)`
- `name_ar`: `CharField(max_length=160)`
- `description_en`: `TextField(blank=True, default="")`
- `description_ar`: `TextField(blank=True, default="")`
- `category_en`: `CharField(max_length=80, blank=True, default="")`
- `category_ar`: `CharField(max_length=80, blank=True, default="")`
- `display_order`: `PositiveIntegerField(default=0)`
- `price_minor`: `BigIntegerField()` (`>= 0`)
- `currency`: `CharField(max_length=3)`
- `status`: `CharField(max_length=16, default="draft")` (`draft | published | archived`)
- `is_available`: `BooleanField(default=True)`
- `location_id`: `UUIDField(null=True, blank=True)`
- `branch_id`: `UUIDField(null=True, blank=True)`
- `department_id`: `UUIDField(null=True, blank=True)`
- `version`: `PositiveIntegerField(default=1)`
- `published_at`: `DateTimeField(null=True, blank=True)`
- `archived_at`: `DateTimeField(null=True, blank=True)`
- `created_at`: `DateTimeField()`
- `updated_at`: `DateTimeField()`

Constraints & Indexes:
- `menu_item_valid_status`, `menu_item_nonneg_price`, `menu_item_positive_version`, `menu_item_dept_requires_branch`, `menu_item_valid_timestamps`.
- `menu_item_ws_public_idx` on `(workspace, status, display_order, created_at, id)`.
- `menu_item_ws_order_idx` on `(workspace, display_order, created_at, id)`.

## Verification Strategy

1. Unit tests (`apps/orders/tests/test_menu_domain.py`): pure validation, ETag parsing, lifecycle transitions, zero Django imports.
2. Integration & API tests (`apps/orders/tests/test_menu_api.py`): CRUD, `ETag`/`If-Match` (`412`/`428`), workspace currency mismatch (`400`), location/org scope validation, tenant isolation (`404`), RBAC (`menu:read` vs `menu:write`), `ApiCredential` with `2^30..2^33` scopes on PostgreSQL, public menu filtering (`published` only, `404` for unpublished profile or disabled entitlement), webhook event + audit recording.
3. Frontend (`frontend/src/workspaces/WorkspaceMenu.tsx`, `menuApi.ts`): `npm run typecheck && npm run lint && npm run build`.
