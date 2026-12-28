# Implementation Plan: Order Processing & Completion (P11.03)

**Feature**: `066-order-processing-completion` (P11.03) | **Branch**: `feat/menus-orders` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Implement the pure stdlib order state machine (`apps/orders/domain/transitions.py`), scoped order listing/detail with O(1) batched `prefetch_related("line_items")` (`apps/orders/application/order_selectors.py`), transactional order transitions (`confirm`, `prepare`, `ready`, `complete`, `cancel`) with `ETag`/`If-Match` and optional `Idempotency-Key` (`apps/orders/application/order_service.py`), constant-time token-verified public order status read (`GET /v1/public/profiles/{slug}/orders/{order_id}`), and the bilingual `WorkspaceOrders.tsx` UI.

## Architecture and Layer Boundaries

| Layer | Package / Files | Allowed Dependencies |
| --- | --- | --- |
| Domain | `apps/orders/domain/transitions.py` | Python stdlib only. Defines `ORDER_STATUSES`, `ORDER_TRANSITIONS`, `can_transition_order`, `next_order_status`. |
| Application | `apps/orders/application/order_service.py`, `apps/orders/application/order_selectors.py` | `apps/orders/domain`, `apps/orders/models`, `apps/orders/application/authority.py`, `apps/workspaces/application/{permissions,entitlements,audit}.py`, `apps/integrations/application/{idempotency,events}.py`, `apps/catalog/application/publishing.py`. |
| API | `apps/orders/api/order_views.py`, `apps/orders/api/public_order_views.py`, `apps/orders/api/urls.py` | `apps/orders/bootstrap.py` and `apps/orders/application/*` ONLY. |

## State Machine Matrix (`apps/orders/domain/transitions.py`)

| Action | Allowed From States | Target State | Timestamp Field | Event / Audit Action |
| --- | --- | --- | --- | --- |
| `confirm` | `submitted` | `confirmed` | `confirmed_at` | `order.confirmed` |
| `prepare` | `confirmed` | `preparing` | `preparing_at` | `order.preparing` |
| `ready` | `preparing` | `ready` | `ready_at` | `order.ready` |
| `complete` | `ready` | `completed` | `completed_at` | `order.completed` |
| `cancel` | `submitted`, `confirmed`, `preparing`, `ready` | `cancelled` | `cancelled_at` | `order.cancelled` |

Terminal states: `completed`, `cancelled`. Any other transition raises `InvalidOrderTransition` (`409 invalid_state_transition`).

## Query & Concurrency Design

1. **O(1) Batched Listing (`GET /v1/orders`)**:
   - Base queryset filtered by `workspace_id`, `ActorScope` (`branch_id` / `department_id`), and optional `status`.
   - Ordered by `"-created_at", "-id"` using `order_ws_order_idx` / `order_ws_status_idx`.
   - Signed cursor encodes `(created_at_iso, str(order_id))` via Django `TimestampSigner` (or HMAC-SHA256 matching `apps/billing/application/selectors.py`).
   - Fetch `limit + 1` rows with `.prefetch_related(Prefetch("line_items", queryset=OrderLineItem.objects.order_by("sort_order", "id")))` -> exactly 2 SQL queries for the page regardless of `limit` (1 for `Order` page, 1 for `OrderLineItem` batch).
2. **Transition Locking & Optimistic Concurrency**:
   - Require `If-Match` (`428 precondition_required` if missing/blank; `400` if malformed).
   - Optional `Idempotency-Key` handled via `IdempotencyService`.
   - Inside `transaction.atomic()`:
     - Authorize (`lock=True`, which acquires `lock_workspace(workspace_id)`).
     - Lock `Order` row via `visible_orders_queryset(workspace_id, scope).select_for_update().filter(pk=order_id).first()` (`404` if missing/outside scope).
     - Check `order.version == expected_version` (`412 precondition_failed` on mismatch).
     - Validate transition via `next_order_status(order.status, action)` (`409 invalid_state_transition` if invalid).
     - Update `status`, timestamp, optional `cancellation_reason`, `version = order.version + 1`, `updated_at = _monotonic(now, order.updated_at)`.
     - Record transactional `record_order_event` and `record_order_audit` (PII-free).
3. **Public Status Proof (`GET /v1/public/profiles/{slug}/orders/{order_id}`)**:
   - Rate limit `PUBLIC_ORDERS_LIMITS["read"]`.
   - Read `X-Order-Token` header; if missing or empty -> `404 not_found`.
   - Resolve `workspace_id = published_profile_workspace_id(slug)` + `require_orders_access(workspace_id)` -> `404` if not published or not entitled.
   - Fetch `Order` with `prefetch_related("line_items")` where `workspace_id=workspace_id, pk=order_id, source="public", public_status_token_digest__isnull=False`.
   - Verify `hmac.compare_digest(sha256(token).hexdigest(), order.public_status_token_digest)` -> `404` if mismatch.
   - Serialize strictly non-PII public status payload.

## Verification Strategy

1. Unit tests (`apps/orders/tests/test_order_transitions.py`): full state-machine matrix (valid + invalid transitions).
2. Integration, query-count & concurrency tests (`apps/orders/tests/test_order_processing.py`, PostgreSQL `TransactionTestCase`):
   - End-to-end `submitted -> confirmed -> preparing -> ready -> completed`.
   - Cancellation from each pre-completion state + rejection from `completed` / `cancelled`.
   - Concurrent transitions on same `ETag` (one `200`, one `412`).
   - O(1) query-count assertion on `GET /v1/orders` with 30 orders (`<= 6` queries).
   - Public status endpoint valid token `200` (zero PII), wrong/missing token `404`, unpublished profile `404`.
   - Tenant isolation & `ActorScope` isolation (`404`).
   - Webhook events (`order.confirmed`..`order.cancelled`) & audit entries (zero PII).
3. Frontend (`WorkspaceOrders.tsx`, `ordersApi.ts`): `npm run typecheck && npm run lint && npm run build`.
