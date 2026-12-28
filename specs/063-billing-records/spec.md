# Feature Specification — Billing Records, Invoices & Dues (P10.04)

**Feature ID** `063-billing-records`  
**Created** 2026-12-27  
**Status** Ready for implementation  
**Input** P10.04 “Billing records, invoices, and dues” and Section 7 of `MODORA_CODING_RESTRICTIONS.md`.

## Clarifications

No material product ambiguity blocks implementation. `apps/billing` owns `BillingRecord` (invoices, receipts, dues, credit notes), `BillingLineItem`, and workspace-scoped sequential numbering (`BillingSequence`). All monetary amounts are stored as exact integer minor units (`BigIntegerField`, e.g., piasters/cents) and calculated strictly server-side using exact integer/`Decimal` arithmetic — never binary `float`. `apps/billing` has ZERO imports from `apps/payments` and ZERO coupling to payment gateway payload shapes. Instead, `apps/billing/application/settlement.py` exposes a narrow, provider-neutral settlement interface that `apps/payments` calls inside the shared lock hierarchy (`Workspace -> BillingRecord -> PaymentAttempt -> Refund`).

## User Scenarios & Testing

### User Story 1 — Create and edit a draft billing record with line items (Priority P1)

An authorized operator (owner, receptionist, or `billing:write` integration) creates a `draft` `BillingRecord` (`invoice`, `receipt`, `due`, or `credit_note`) in the workspace's currency with one or more `BillingLineItem`s. The server computes `subtotal_minor`, `tax_minor`, `discount_minor`, `total_minor`, and `balance_due_minor`.

**Why this priority** Establishes the provider-neutral financial source of truth before any payment is attempted.

**Independent test** Create a draft invoice with two line items (`qty=2, unit_amount_minor=10000`, `qty=1, unit_amount_minor=5000`, `tax_minor=3500`, `discount_minor=1000`). Verify server-computed `subtotal_minor=25000`, `total_minor=27500`, `paid_minor=0`, `balance_due_minor=27500`, `invoice_number=null`, and `status="draft"`.

1. **Given** an authorized writer with `billing` entitlement, **when** they POST `/v1/billing_records` with line items, **then** a `draft` `BillingRecord` is created with exact server-calculated minor-unit totals and `billing_record.created` audit entry.
2. **Given** a `draft` `BillingRecord`, **when** an authorized writer updates its line items or due date with `If-Match`, **then** totals recalculate server-side and `version` increments.
3. **Given** a non-draft (`issued`, `partially_paid`, `paid`, `void`) `BillingRecord`, **when** a caller attempts to edit its line items or currency, **then** the request is rejected with `409 invalid_state_transition`.

### User Story 2 — Issue a billing record with sequential workspace numbering (Priority P1)

An authorized writer issues a `draft` `BillingRecord` with `Idempotency-Key` and `If-Match`. The system locks the workspace's `BillingSequence` row, assigns the next gap-free sequential `invoice_number` (e.g., `INV-2026-000001`), freezes line items and totals, transitions `draft -> issued`, and atomically records `billing_record.issued` event and audit entry.

**Why this priority** Issued records have legal/accounting identity and become eligible for payment checkout in P10.01.

**Independent test** Issue two draft invoices concurrently in a PostgreSQL `TransactionTestCase`; verify they receive distinct consecutive sequential numbers (`INV-YYYY-000001`, `INV-YYYY-000002`) with zero duplicates or race failures. Retry issuing the first with the same `Idempotency-Key`; verify `Idempotent-Replayed: true`.

1. **Given** a `draft` `BillingRecord` with `total_minor > 0`, **when** issued via `POST /v1/billing_records/{id}/issue` with `Idempotency-Key` and `If-Match`, **then** `invoice_number` is assigned monotonically per workspace, `status` becomes `issued`, `issued_at` is set, and `billing_record.issued` integration event + audit entry commit together.
2. **Given** an `issued` `BillingRecord` with `paid_minor == 0`, **when** voided via `POST /v1/billing_records/{id}/void` with `If-Match`, **then** `status` transitions to `void`, `voided_at` is set, and `billing_record.voided` event + audit entry commit together.
3. **Given** a `partially_paid` or `paid` `BillingRecord`, **when** a caller attempts to void it, **then** the system rejects with `409 invalid_state_transition` (paid records require refunds/credit notes, not silent voiding).

### User Story 3 — Browse billing records and operate the bilingual P10 workspace UI (Priority P1)

Authorized staff browse, filter, create, issue, void, initiate sandbox checkout, inspect payment attempts, reconcile, and (as owner) refund payments in English LTR and Arabic RTL at 320px and 1280px viewports.

**Why this priority** Delivers end-to-end operator usability across P10.01–P10.04 on the same `/v1` API.

**Independent test** In Playwright (EN LTR and AR RTL), create and issue an invoice, initiate a sandbox checkout, verify billing record remains `issued` until settled, inspect attempts, and verify unauthorized roles cannot see or trigger owner-only gateway config or refund actions.

## Requirements

### Functional Requirements

- **FR-001** — `BillingRecord` MUST support `record_type` (`invoice | receipt | due | credit_note`), fixed 3-letter ISO 4217 `currency`, `status` (`draft | issued | partially_paid | paid | void`), integer minor-unit totals (`subtotal_minor`, `tax_minor`, `discount_minor`, `total_minor`, `paid_minor`, `refunded_minor`), optional `customer_id`, optional `branch_id`/`department_id`, optional `payable_ref_type`/`payable_ref_id`, nullable unique `(workspace, invoice_number)`, `due_at`, `issued_at`, `voided_at`, and `version`.
- **FR-002** — `BillingLineItem` MUST store `description` (1–200 chars), `quantity` (positive integer), `unit_amount_minor` (non-negative integer), `line_total_minor = quantity * unit_amount_minor` (computed server-side), and `sort_order`. No `float` arithmetic is permitted anywhere.
- **FR-003** — Sequential `invoice_number` generation MUST use a workspace-scoped `BillingSequence` row locked via `SELECT FOR UPDATE` in `Workspace -> BillingSequence -> BillingRecord` order, formatted `<PREFIX>-<YYYY>-<NNNNNN>` (`INV`, `REC`, `DUE`, `CRD`), unique per `(workspace, invoice_number)`.
- **FR-004** — State transitions MUST enforce: `draft -> issued`, `draft -> void`, `issued -> void` (only if `paid_minor == 0`), `issued -> partially_paid | paid` (via `apply_payment_settlement`), `partially_paid -> partially_paid | paid` (via `apply_payment_settlement`). Terminal states `paid` and `void` cannot transition further.
- **FR-005** — `apps/billing/application/settlement.py` MUST expose `PayableRecordSnapshot`, `SettlementResult`, `get_payable_snapshot`, `lock_billing_record_for_settlement`, `apply_payment_settlement`, and `apply_refund_settlement` for `apps/payments`, with zero imports from `apps/payments`.
- **FR-006** — All `/v1/billing_records` endpoints MUST enforce the `billing` entitlement, `billing:read` / `billing:write` permissions and Bearer scopes, workspace + `ActorScope` isolation (hidden IDs -> `404`), `BILLING_LIMITS` Redis rate limiting, and `Idempotency-Key` on create and issue.
- **FR-007** — Committed `billing_record.issued` and `billing_record.voided` transitions MUST emit transactional integration events and workspace audit entries containing only technical IDs, `invoice_number`, `record_type`, minor-unit totals, currency, and status (zero customer PII or free-text line descriptions).

### Key Entities

- **BillingRecord** — Workspace-scoped financial statement (invoice, receipt, due, credit note) with fixed currency and immutable post-issue totals.
- **BillingLineItem** — Individual server-calculated line item belonging to one `BillingRecord`.
- **BillingSequence** — Workspace-scoped monotonic counter row locked during issuance to guarantee gap-free sequential `invoice_number`s.

## Success Criteria

- **SC-001** — Draft creation, line-item editing, sequential issuance, settlement to `partially_paid` and `paid`, and voiding of unpaid records all enforce exact integer minor-unit invariants and state transitions.
- **SC-002** — Concurrent issuance in PostgreSQL `TransactionTestCase` produces unique, monotonic `invoice_number`s with zero collisions.
- **SC-003** — `apps/billing` has zero imports from `apps/payments`, and `apps/billing/domain/` has zero Django/DRF imports.
- **SC-004** — Bilingual EN/AR frontend (`WorkspaceBilling.tsx`, `WorkspacePayments.tsx`) passes typecheck, lint, build, and Playwright E2E tests at 320px and 1280px.
