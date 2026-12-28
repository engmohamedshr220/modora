# Feature Specification — Order Processing & Completion (P11.03)

**Feature ID** `066-order-processing-completion`  
**Created** 2026-12-27  
**Status** Ready for implementation  
**Input** P11.03 "Process and complete orders" and Modora strict-DDD, concurrency, and N+1 rules.

## Clarifications

No material product ambiguity blocks implementation. `Order` follows a strict, pure-stdlib state machine in `apps/orders/domain/transitions.py`:
- Forward fulfillment path: `submitted -> confirmed -> preparing -> ready -> completed`.
- Cancellation path: `submitted | confirmed | preparing | ready -> cancelled` (with optional `cancellation_reason`, 0–200 chars).
- Terminal states: `completed` and `cancelled` (no outgoing transitions permitted; any transition attempt returns `409 invalid_state_transition`).
- Skipping states (e.g., `submitted -> ready` or `submitted -> completed`) is explicitly rejected with `409 invalid_state_transition`.

Every transition requires `If-Match` (`ETag` optimistic concurrency -> `428` if missing, `412` if stale), supports optional `Idempotency-Key` for safe retries, locks the `Order` row via `SELECT FOR UPDATE`, increments `version`, stamps the corresponding transition timestamp (`confirmed_at`, `preparing_at`, `ready_at`, `completed_at`, `cancelled_at`), and emits a transactional PII-free integration event (`order.confirmed`, `order.preparing`, `order.ready`, `order.completed`, `order.cancelled`) and workspace audit entry.

Public customers can check their order status safely via `GET /v1/public/profiles/{slug}/orders/{order_id}` by supplying `X-Order-Token: <public_status_token>` (verified in constant time against `Order.public_status_token_digest`). The public status response NEVER leaks customer/guest PII (`guest_name`, `guest_phone`, `guest_email`, `notes`, `customer_id`).

## User Scenarios & Testing

### User Story 1 — Process an order end-to-end through fulfillment states (Priority P1)

Authorized staff (`orders:write` session or Bearer credential) advance an order step-by-step: `confirm` (`submitted -> confirmed`), `prepare` (`confirmed -> preparing`), `ready` (`preparing -> ready`), and `complete` (`ready -> completed`), passing `If-Match` on each step.

**Why this priority** Core operational workflow for kitchens, cafes, clinics, and retail counters fulfilling incoming orders.

**Independent test** Walk an order through `confirm -> prepare -> ready -> complete` using each response's `ETag`. Verify timestamps (`confirmed_at`, `preparing_at`, `ready_at`, `completed_at`), `version` increments (`1 -> 2 -> 3 -> 4 -> 5`), and all 4 integration events + audit entries are recorded with zero PII. Verify attempting `complete` from `submitted` or `cancel` from `completed` returns `409 invalid_state_transition`. Verify stale `If-Match` returns `412 precondition_failed`.

### User Story 2 — Cancel a pre-completion order and browse scoped order queue (Priority P1)

Authorized staff cancel an order from any pre-completion state (`submitted`, `confirmed`, `preparing`, or `ready`) with an optional `reason` via `POST /v1/orders/{id}/cancel`, and browse orders via `GET /v1/orders` with `status` filter and cursor pagination (O(1) batched `prefetch_related("line_items")` — zero N+1 queries).

**Why this priority** Allows operators to handle cancellations cleanly and monitor live order queues without database query blowups.

**Independent test** Create 30 orders across multiple statuses, fetch `GET /v1/orders?status=submitted&limit=25`, assert bounded query count (`<= 6` queries with `assertNumQueries` / `CaptureQueriesContext` — zero N+1 per order), follow `next_cursor` to page 2, verify zero duplicates or missing rows, and verify `ActorScope` + cross-tenant isolation (`404`).

### User Story 3 — Safe public order status check and bilingual operator UI (Priority P1)

A public customer checks their order status via `GET /v1/public/profiles/{slug}/orders/{order_id}` with `X-Order-Token: <token>` and sees live status updates without exposing any PII. Staff operate the full order queue (`WorkspaceOrders.tsx`) in EN LTR and AR RTL.

**Why this priority** Completes the end-to-end customer + operator experience for P11.

**Independent test** Fetch public order status with valid `X-Order-Token` -> `200 OK` with live `status` and line items, zero PII keys (`guest_name`, `guest_phone`, `guest_email`, `notes`, `customer_id` absent). Fetch with missing/wrong `X-Order-Token` or wrong `slug` -> `404 not_found`.

## Requirements

### Functional Requirements

- **FR-001** — `apps/orders/domain/transitions.py` MUST define the exact order state machine:
  - `confirm`: `submitted -> confirmed`
  - `prepare`: `confirmed -> preparing`
  - `ready`: `preparing -> ready`
  - `complete`: `ready -> completed`
  - `cancel`: `submitted | confirmed | preparing | ready -> cancelled`
  - Terminal states: `completed`, `cancelled`.
- **FR-002** — Transition endpoints (`POST /v1/orders/{id}/{confirm,prepare,ready,complete,cancel}`) MUST support session (`orders:write`, CSRF + Origin) and Bearer (`orders:write`), require `If-Match` (`428` missing, `412` stale), support optional `Idempotency-Key`, enforce `orders` entitlement and `ActorScope` (`404` outside scope), and lock `Workspace -> Order` (`select_for_update()`).
- **FR-003** — Each committed transition MUST record a transactional PII-free integration event (`order.confirmed`, `order.preparing`, `order.ready`, `order.completed`, `order.cancelled`) and workspace audit entry (`record_order_audit`).
- **FR-004** — `GET /v1/orders` MUST support `status` filter, `limit` (`1..100`, default `25`), and signed opaque `cursor` ordered by `(-created_at, -id)`, using `prefetch_related("line_items")` so query count is constant O(1) regardless of page size. `GET /v1/orders/{id}` MUST return the full scoped order snapshot with `ETag: "<version>"`.
- **FR-005** — `GET /v1/public/profiles/{slug}/orders/{order_id}` MUST validate `X-Order-Token` header via `hmac.compare_digest(sha256(token), order.public_status_token_digest)` (returning `404 not_found` on any mismatch, missing token, private/non-public order, unpublished slug, or disabled entitlement), apply `PUBLIC_ORDERS_LIMITS["read"]`, set `Cache-Control: no-store`, and omit ALL customer/guest PII and internal tenant IDs.
- **FR-006** — `WorkspaceOrders.tsx` MUST provide a bilingual EN LTR / AR RTL order operations dashboard (status filter tabs, order list with line-item snapshots, action buttons for Confirm / Start Preparing / Mark Ready / Complete / Cancel with `<dialog>` confirmation for cancel, and private "New Order" creation drawer/form) consuming `/v1/orders`.

### Key Entities

- **Order** — Stateful fulfillment aggregate transitioning monotonically to `completed` or `cancelled`.

## Success Criteria

- **SC-001** — Full state-machine test matrix covers every valid and invalid transition, `ETag`/`If-Match` conflict (`412`/`428`), optional `Idempotency-Key` replay, and concurrent transition race in PostgreSQL `TransactionTestCase` (one wins `200`, concurrent stale writer fails `412`).
- **SC-002** — Query-count test proves `GET /v1/orders` executes constant O(1) queries with zero N+1 as order count grows.
- **SC-003** — Public status endpoint passes constant-time token verification, rejects wrong/missing tokens with `404`, and leaks zero PII.
- **SC-004** — `WorkspaceOrders.tsx` + `WorkspaceMenu.tsx` + `PublicMenuOrder.tsx` pass typecheck, lint, build, and end-to-end Playwright verification in EN LTR and AR RTL.
