# Feature Specification — Order Submission & Price Snapshots (P11.02)

**Feature ID** `065-order-submission-snapshots`  
**Created** 2026-12-27  
**Status** Ready for implementation  
**Input** P11.02 "Submit an order with price snapshots" and Modora booking/billing/orders invariants.

## Clarifications

No material product ambiguity blocks implementation. Every submitted `Order` captures immutable `OrderLineItem` price and bilingual name snapshots (`menu_item_id`, `name_en_snapshot`, `name_ar_snapshot`, `unit_price_minor_snapshot`, `quantity`, `line_total_minor`, `currency`) at submission time using exact integer minor-unit arithmetic (`total_minor = subtotal_minor = sum(line_total_minor)`). After submission, orders NEVER join back to `MenuItem.price_minor` or `MenuItem.name_*` — subsequent menu price changes, unpublishing, or archiving have zero effect on historical order line items or totals.

Order lifecycle state is strictly decoupled from payment and billing state (`apps/orders` has ZERO imports from `apps/payments` or `apps/billing`). An optional `billing_record_id` UUID field is stored only as a decoupled reference.

## User Scenarios & Testing

### User Story 1 — Submit a private dashboard or API order with immutable price snapshots (Priority P1)

An authorized operator (`orders:write` session or Bearer credential) submits an order with one or more `{menu_item_id, quantity}` items, optional `customer_id` (validated via `apps/customers/application/order_customers.py`), optional `notes`, optional `location_id`, and a mandatory `Idempotency-Key`. The server locks `Workspace -> OrderSequence -> MenuItem (sorted by id)`, verifies all items are `published` and `is_available=True` in the workspace currency, assigns the next sequential `order_number` (`ORD-<YYYY>-<NNNNNN>`), persists `Order` + `OrderLineItem` snapshots, and emits `order.submitted` event + audit entry atomically.

**Why this priority** Establishes tamper-proof server-side order pricing, sequential numbering, and duplicate-submission protection.

**Independent test** Publish a menu item at `price_minor=6500`. Submit `POST /v1/orders` with `quantity=2` and `Idempotency-Key`. Verify `201 Created`, `order_number="ORD-2026-000001"`, `total_minor=13000`, `unit_price_minor_snapshot=6500`, `status="submitted"`. Now update `MenuItem.price_minor=9000` and archive the item. Re-fetch `GET /v1/orders/{id}`; verify `unit_price_minor_snapshot` is still `6500` and `total_minor` is still `13000`. Replay the original `POST /v1/orders` with the same `Idempotency-Key`; verify `Idempotent-Replayed: true` and no duplicate order created.

### User Story 2 — Reject invalid, unavailable, draft, archived, or cross-tenant menu items (Priority P1)

If any requested `menu_item_id` is missing, belongs to another workspace, is `draft`, is `archived`, has `is_available=False`, or has a currency mismatch, the entire order submission is rejected atomically (zero partial orders or sequence gaps).

**Why this priority** Prevents selling unavailable/unpublished items and enforces strict tenant isolation.

**Independent test** Attempt to submit orders referencing: (a) a `draft` item, (b) an `archived` item, (c) a `published` item with `is_available=False`, (d) a `MenuItem` from workspace B, (e) an empty items list or `quantity=0`. Verify every request fails with `409 menu_item_unavailable` (for unavailable/non-published in-workspace items) or `400 validation_error` (for missing/cross-tenant/invalid quantity), with zero `Order` rows created and `OrderSequence` unchanged.

### User Story 3 — Submit a public guest order from a published profile menu (Priority P1)

An unauthenticated customer on `/p/{slug}` submits `POST /v1/public/profiles/{slug}/orders` with `Idempotency-Key`, CSRF + Origin validation, `items`, and guest contact details (`guest_name` required, `guest_phone` or `guest_email` required). The server enforces `PUBLIC_ORDERS_LIMITS` Redis rate limiting (per source IP and per workspace/slug), creates the order with `source="public"`, generates a one-time unguessable `public_status_token` (`secrets.token_urlsafe(32)`), stores ONLY its SHA-256 hex digest (`public_status_token_digest`), and returns the raw `public_status_token` ONCE in the `201 Created` response (never persisted in plaintext in `Order`, `IdempotencyRecord`, `Event`, or `WorkspaceAuditEntry`).

**Why this priority** Enables direct customer ordering from Modora's public profile pages without requiring customer accounts while protecting against abuse and PII leakage.

**Independent test** Submit a public order to `/v1/public/profiles/{slug}/orders` with `Idempotency-Key`. Verify `201 Created` with `public_status_token` present, `Order.public_status_token_digest == sha256(token)`, `IdempotencyRecord.response_body` contains no `public_status_token`, and concurrent submissions receive consecutive `order_number`s (`ORD-YYYY-000001`, `ORD-YYYY-000002`) in a PostgreSQL `TransactionTestCase`.

## Requirements

### Functional Requirements

- **FR-001** — `Order` MUST store `order_number` (`ORD-<YYYY>-<NNNNNN>`, unique per workspace via `OrderSequence` row lock under `lock_workspace`), `status` (initially `submitted`), `source` (`dashboard | api | public`), `currency`, `subtotal_minor`, `total_minor` (`== subtotal_minor`), `item_count` (`sum(quantity) >= 1`), optional `customer_id`, optional guest contact snapshot (`guest_name`, `guest_phone`, `guest_email`), optional `notes` (0–500 chars), optional `location_id`/`branch_id`/`department_id`, optional decoupled `billing_record_id`, nullable `public_status_token_digest` (64-char SHA-256 hex), lifecycle timestamps, and `version >= 1`.
- **FR-002** — `OrderLineItem` MUST store `menu_item_id` (UUID, no live price join), `name_en_snapshot`, `name_ar_snapshot`, `unit_price_minor_snapshot` (`BigIntegerField >= 0`), `quantity` (`1 <= quantity <= 999`), `line_total_minor = quantity * unit_price_minor_snapshot`, `currency`, and `sort_order`. Max 50 distinct line items per order; duplicate `menu_item_id` entries in a single request MUST be rejected with `400 validation_error` (or merged deterministically — reject duplicates with `400 validation_error` for unambiguous client intent).
- **FR-003** — All price math MUST use exact Python integer arithmetic (zero `float`). Client-supplied prices or totals are NEVER accepted.
- **FR-004** — Submission MUST validate every `menu_item_id` inside `transaction.atomic()` after `lock_workspace(workspace_id)` and `MenuItem.objects.select_for_update().order_by("id")`: reject missing or cross-tenant items (`400 validation_error`), reject `draft`/`archived`/`is_available=False` items (`409 menu_item_unavailable`), and reject currency mismatch (`400 validation_error`).
- **FR-005** — Both `POST /v1/orders` and `POST /v1/public/profiles/{slug}/orders` MUST require `Idempotency-Key` via `IdempotencyService` (`IdempotencyRecord`) with canonical request fingerprinting (`409 idempotency_key_reused` on payload mismatch, `409 idempotency_in_progress` on concurrent duplicate, `Idempotent-Replayed: true` on safe replay).
- **FR-006** — Public order submission MUST enforce `PUBLIC_ORDERS_LIMITS` (`source` + `workspace` Redis buckets), browser Origin/CSRF checks, `Cache-Control: no-store`, and one-time `public_status_token` issuance (never stored in plaintext in DB or `IdempotencyRecord`).
- **FR-007** — Committed order submission MUST emit transactional PII-free `order.submitted` integration event and `order.submitted` workspace audit entry (zero guest PII or notes in events/audit).

### Key Entities

- **OrderSequence** — Workspace-scoped monotonic sequence row locked via `SELECT FOR UPDATE` for gap-free `order_number` assignment.
- **Order** — Workspace-scoped customer order aggregate with frozen totals, source channel, and status timestamps.
- **OrderLineItem** — Immutable line-item snapshot capturing menu item bilingual names and minor-unit price at order submission time.

## Success Criteria

- **SC-001** — Subsequent edits, price updates, unpublishing, or archiving of a `MenuItem` NEVER alter existing `Order` or `OrderLineItem` snapshots.
- **SC-002** — Concurrent order submissions in PostgreSQL `TransactionTestCase` produce consecutive unique `order_number`s with zero deadlocks or duplicate numbers.
- **SC-003** — Mandatory `Idempotency-Key` prevents duplicate order creation on retries and rejects fingerprint mismatches with `409`.
- **SC-004** — Public ordering UI (`PublicMenuOrder.tsx` on `/p/{slug}`) allows browsing published items, adding to cart, submitting an order, and viewing the confirmation + order number in EN LTR and AR RTL.
