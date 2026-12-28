# Implementation Plan: Order Submission & Price Snapshots (P11.02)

**Feature**: `065-order-submission-snapshots` (P11.02) | **Branch**: `feat/menus-orders` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Implement `OrderSequence`, `Order`, and `OrderLineItem` snapshot persistence, pure integer pricing & snapshot calculation in `apps/orders/domain/order_pricing.py`, transactional order submission in `apps/orders/application/order_service.py` (supporting private dashboard/API `POST /v1/orders` and public `POST /v1/public/profiles/{slug}/orders`), read-only customer selector `apps/customers/application/order_customers.py`, and the public ordering UI `frontend/src/public/PublicMenuOrder.tsx`.

## Architecture and Layer Boundaries

| Layer | Package / Files | Allowed Dependencies |
| --- | --- | --- |
| Domain | `apps/orders/domain/order_pricing.py`, `apps/orders/domain/models.py`, `apps/orders/domain/errors.py` | Python stdlib only (`dataclasses`, `hashlib`, `hmac`, `secrets`, `re`, `unicodedata`). Zero Django/DRF imports. |
| Application | `apps/orders/application/order_service.py`, `apps/orders/application/order_selectors.py` | `apps/orders/domain`, `apps/orders/models`, `apps/orders/application/authority.py`, `apps/workspaces/application/{permissions,entitlements,audit,settings}.py`, `apps/integrations/application/{idempotency,events}.py`, `apps/catalog/application/{publishing,order_catalog}.py`, `apps/customers/application/order_customers.py`. **ZERO imports from `apps/payments` or `apps/billing`.** |
| Cross-Module Selector | `apps/customers/application/order_customers.py` | `apps/customers/models.py` only; exposes `OrderCustomerInfo` and `get_active_order_customer(workspace_id, customer_id)`. |
| API | `apps/orders/api/order_serializers.py`, `apps/orders/api/order_views.py`, `apps/orders/api/public_order_views.py` | `apps/orders/bootstrap.py` and `apps/orders/application/*` DTOs/exceptions ONLY. |

## Lock Hierarchy & Transaction Flow (Deadlock-Free)

Global lock order across all `apps/orders` transactions:
`Workspace -> OrderSequence -> MenuItem (ORDER BY id ASC) -> Order`

### Order Submission Transaction (`OrderService.submit_order` & `submit_public_order`)
1. Rate limit check (`ORDERS_LIMITS["write"]` or `PUBLIC_ORDERS_LIMITS["write"]`) **before** any DB transaction.
2. Validate payload structure and `Idempotency-Key` header (mandatory). Compute canonical SHA-256 request fingerprint.
3. Acquire `IdempotencyRecord` via `IdempotencyService.begin(...)` (`caller_type`: `"member"`, `"api_credential"`, or `"public_guest"` with `caller_id = uuid5(NAMESPACE_URL, f"modora:public_order:{workspace_id}:{source_ip}")`). If replayed, return cached response with `Idempotent-Replayed: true`.
4. Inside `transaction.atomic()`:
   - Authorize caller (`lock=True`) or resolve published profile + `lock_workspace(workspace_id)` + `require_orders_access(workspace_id)`.
   - Read `ws_currency = workspace_currency(workspace_id)`.
   - Validate optional `customer_id` (via `get_active_order_customer`) and optional `location_id` / `branch_id` / `department_id` (via `get_active_order_location` + `validate_active_org_scope` + `scope_allows_target`).
   - Lock `OrderSequence` (`select_for_update()`), creating row if absent (handling `IntegrityError` savepoint race identically to `BillingSequence`).
   - Lock requested `MenuItem` rows in deterministic PK order: `MenuItem.objects.select_for_update().filter(workspace_id=workspace_id, id__in=sorted_ids).order_by("id")`.
   - Verify:
     - Every requested ID is found in `workspace_id` (else `400 validation_error`).
     - Every item has `status == "published"` and `is_available is True` (else `409 menu_item_unavailable`).
     - Every item has `currency == ws_currency` (else `400 validation_error`).
   - Compute immutable `OrderLineItem` snapshots and `subtotal_minor = total_minor = sum(qty * unit_price_minor)` via pure `apps/orders/domain/order_pricing.py`.
   - Advance `OrderSequence.next_number` and format `ORD-<YYYY>-<NNNNNN>`.
   - For `source == "public"`: generate `raw_token = secrets.token_urlsafe(32)`, store `public_status_token_digest = sha256(raw_token).hexdigest()`.
   - Create `Order` and `OrderLineItem.objects.bulk_create(...)`.
   - Record transactional PII-free `order.submitted` event (`record_order_event`) and audit entry (`record_order_audit`).
   - Complete `IdempotencyRecord` with `response_body` **strictly excluding `public_status_token`**.
5. Return `201 Created` (`ETag: "1"`), attaching `public_status_token: raw_token` ONLY to the live `201` response for `source == "public"`.

## Data Model (`OrderSequence`, `Order`, `OrderLineItem` in `apps/orders/models.py`)

- **`OrderSequence`**: `workspace` (PK OneToOne), `next_number` (`PositiveBigIntegerField(default=1)`), `updated_at`.
- **`Order`**: `id` (UUID PK), `workspace` (FK PROTECT), `order_number` (`CharField(32)`), `status` (`CharField(16)`), `source` (`CharField(16)`), `currency` (`CharField(3)`), `subtotal_minor` (`BigIntegerField`), `total_minor` (`BigIntegerField`), `item_count` (`PositiveIntegerField`), `customer_id` (`UUIDField`, null), `guest_name` (`CharField(120)`), `guest_phone` (`CharField(32)`), `guest_email` (`CharField(254)`), `notes` (`TextField`), `location_id` (`UUIDField`, null), `branch_id` (`UUIDField`, null), `department_id` (`UUIDField`, null), `billing_record_id` (`UUIDField`, null), `public_status_token_digest` (`CharField(64)`, null), `submitted_at`, `confirmed_at`, `preparing_at`, `ready_at`, `completed_at`, `cancelled_at`, `cancellation_reason` (`CharField(200)`), `version` (`PositiveIntegerField(default=1)`), `created_at`, `updated_at`.
- **`OrderLineItem`**: `id` (UUID PK), `order` (FK CASCADE, `related_name="line_items"`), `menu_item_id` (`UUIDField`), `name_en_snapshot` (`CharField(160)`), `name_ar_snapshot` (`CharField(160)`), `unit_price_minor_snapshot` (`BigIntegerField`), `quantity` (`PositiveIntegerField`), `line_total_minor` (`BigIntegerField`), `currency` (`CharField(3)`), `sort_order` (`PositiveSmallIntegerField`).

## Verification Strategy

1. Unit tests (`apps/orders/tests/test_order_pricing.py`): integer minor-unit math, duplicate item rejection, quantity bounds, token digest helper, zero Django imports.
2. Integration & concurrency tests (`apps/orders/tests/test_order_submission.py`, PostgreSQL `TransactionTestCase`):
   - Price snapshot immutability after `MenuItem` edit/unpublish/archive.
   - Rejection of `draft`, `archived`, `is_available=False`, missing, and cross-tenant menu items without incrementing `OrderSequence`.
   - Concurrent order submissions producing consecutive unique `ORD-YYYY-NNNNNN` numbers.
   - Mandatory `Idempotency-Key` replay (`Idempotent-Replayed: true`), mismatch (`409`), and zero plaintext `public_status_token` in `IdempotencyRecord` / `Event` / `WorkspaceAuditEntry`.
3. Frontend (`frontend/src/public/PublicMenuOrder.tsx` integrated into `PublicProfilePage.tsx`): typecheck, lint, build.
