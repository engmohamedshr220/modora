# Implementation Plan: Billing Records, Invoices & Dues

**Feature**: `063-billing-records` (P10.04) | **Branch**: `feat/payments-billing` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Introduce `apps/billing` as a clean, provider-neutral DDD module owning `BillingRecord`, `BillingLineItem`, and `BillingSequence`. Implement pure integer minor-unit arithmetic and state transitions in `apps/billing/domain/`, transactional use cases and the public `apps/billing/application/settlement.py` contract for `apps/payments`, dual-channel `/v1/billing_records` APIs, and the bilingual P10 workspace UI (`WorkspaceBilling.tsx`, `WorkspacePayments.tsx`).

## Architecture and Layer Boundaries

| Layer | Package / Files | Allowed Dependencies |
| --- | --- | --- |
| Domain | `apps/billing/domain/models.py`, `apps/billing/domain/calculations.py`, `apps/billing/domain/transitions.py`, `apps/billing/domain/errors.py` | Python stdlib only (`dataclasses`, `decimal`, `re`). Zero Django/DRF/payments imports. |
| Application | `apps/billing/application/billing_service.py`, `apps/billing/application/settlement.py`, `apps/billing/application/selectors.py` | `apps/billing/domain`, `apps/billing/models`, `apps/workspaces/application/{permissions,entitlements,audit,settings}.py`, `apps/integrations/application/{idempotency,events}.py`. **NEVER imports `apps/payments`.** |
| Infrastructure | `apps/billing/infrastructure/rate_limit.py` | `modora/redis_admission.py`. |
| Wiring | `apps/billing/bootstrap.py` | Binds `BillingService` and `BillingRateLimiter`. |
| API | `apps/billing/api/views.py`, `apps/billing/api/serializers.py`, `apps/billing/api/urls.py`, `apps/billing/api/errors.py` | `apps/billing/bootstrap.py` and `apps/billing/application/*` DTOs/exceptions ONLY. Never imports `domain` or `models`. |

## Public Cross-Module Settlement Contract (`apps/billing/application/settlement.py`)

`apps/payments` MUST interact with `apps/billing` ONLY through these exact symbols:

```python
@dataclass(frozen=True)
class PayableRecordSnapshot:
    billing_record_id: UUID
    workspace_id: UUID
    invoice_number: str | None
    record_type: str
    status: str
    currency: str
    total_minor: int
    paid_minor: int
    refunded_minor: int
    balance_due_minor: int
    branch_id: UUID | None
    department_id: UUID | None
    payable_ref_type: str | None
    payable_ref_id: UUID | None
    version: int


@dataclass(frozen=True)
class SettlementResult:
    applied: bool
    late_payment: bool
    reason: str | None
    snapshot: PayableRecordSnapshot


def get_payable_snapshot(
    *, workspace_id: UUID, billing_record_id: UUID
) -> PayableRecordSnapshot: ...
def lock_billing_record_for_settlement(
    *, workspace_id: UUID, billing_record_id: UUID
) -> PayableRecordSnapshot: ...
def apply_payment_settlement(
    *,
    workspace_id: UUID,
    billing_record_id: UUID,
    settled_minor: int,
    currency: str,
    occurred_at: datetime,
    request_id: UUID | None,
    actor_type: str,
    actor_id: UUID,
) -> SettlementResult: ...
def apply_refund_settlement(
    *,
    workspace_id: UUID,
    billing_record_id: UUID,
    refunded_minor: int,
    currency: str,
    occurred_at: datetime,
    request_id: UUID | None,
    actor_type: str,
    actor_id: UUID,
) -> PayableRecordSnapshot: ...
```

## Data Model (`apps/billing/models.py`, `apps/billing/migrations/0001_initial.py`)

### `BillingSequence`
- `workspace`: `OneToOneField("workspaces.Workspace", on_delete=models.PROTECT, primary_key=True)`
- `next_number`: `PositiveBigIntegerField(default=1)`
- `updated_at`: `DateTimeField()`

### `BillingRecord`
- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)`
- `record_type`: `CharField(max_length=16)` (`invoice | receipt | due | credit_note`)
- `invoice_number`: `CharField(max_length=32, null=True, blank=True)`
- `status`: `CharField(max_length=16, default="draft")` (`draft | issued | partially_paid | paid | void`)
- `currency`: `CharField(max_length=3)` (ISO 4217 uppercase)
- `subtotal_minor`: `BigIntegerField()` (`>= 0`)
- `tax_minor`: `BigIntegerField(default=0)` (`>= 0`)
- `discount_minor`: `BigIntegerField(default=0)` (`>= 0`)
- `total_minor`: `BigIntegerField()` (`>= 0`, `subtotal_minor + tax_minor - discount_minor`)
- `paid_minor`: `BigIntegerField(default=0)` (`0 <= paid_minor <= total_minor`)
- `refunded_minor`: `BigIntegerField(default=0)` (`0 <= refunded_minor <= paid_minor`)
- `customer_id`: `UUIDField(null=True, blank=True, db_index=True)`
- `branch_id`: `UUIDField(null=True, blank=True)`
- `department_id`: `UUIDField(null=True, blank=True)`
- `payable_ref_type`: `CharField(max_length=32, null=True, blank=True)` (`appointment | capacity_booking | manual`)
- `payable_ref_id`: `UUIDField(null=True, blank=True)`
- `due_at`: `DateTimeField(null=True, blank=True)`
- `issued_at`: `DateTimeField(null=True, blank=True)`
- `voided_at`: `DateTimeField(null=True, blank=True)`
- `version`: `PositiveIntegerField(default=1)`
- `created_at`, `updated_at`: `DateTimeField()`
- **Constraints**:
  - `UniqueConstraint(fields=["workspace", "invoice_number"], condition=Q(invoice_number__isnull=False), name="bill_rec_unique_number")`
  - `CheckConstraint(condition=Q(record_type__in=["invoice", "receipt", "due", "credit_note"]), name="bill_rec_valid_type")`
  - `CheckConstraint(condition=Q(status__in=["draft", "issued", "partially_paid", "paid", "void"]), name="bill_rec_valid_status")`
  - `CheckConstraint(condition=Q(subtotal_minor__gte=0, tax_minor__gte=0, discount_minor__gte=0, total_minor__gte=0, paid_minor__gte=0, refunded_minor__gte=0), name="bill_rec_nonnegative_amounts")`
  - `CheckConstraint(condition=Q(paid_minor__lte=F("total_minor")), name="bill_rec_paid_lte_total")`
  - `CheckConstraint(condition=Q(refunded_minor__lte=F("paid_minor")), name="bill_rec_refunded_lte_paid")`
  - `CheckConstraint(condition=Q(version__gte=1), name="bill_rec_positive_version")`
- **Indexes**:
  - `Index(fields=["workspace", "-created_at", "-id"], name="bill_rec_ws_order_idx")`
  - `Index(fields=["workspace", "status", "-created_at"], name="bill_rec_ws_status_idx")`

### `BillingLineItem`
- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `billing_record`: `ForeignKey(BillingRecord, on_delete=models.CASCADE, related_name="line_items")`
- `description`: `CharField(max_length=200)`
- `quantity`: `PositiveIntegerField()` (`>= 1`)
- `unit_amount_minor`: `BigIntegerField()` (`>= 0`)
- `line_total_minor`: `BigIntegerField()` (`>= 0`)
- `sort_order`: `PositiveSmallIntegerField(default=0)`
- **Constraints**:
  - `CheckConstraint(condition=Q(quantity__gte=1, unit_amount_minor__gte=0, line_total_minor__gte=0), name="bill_line_valid_amounts")`

## Frontend Architecture (`p10-frontend`)

- `frontend/src/workspaces/billingApi.ts` & `frontend/src/workspaces/paymentsApi.ts`: typed `/v1` API clients with `Idempotency-Key`, `If-Match`, `Modora-Workspace`, and CSRF support.
- `frontend/src/workspaces/WorkspaceBilling.tsx`: list/create/edit/issue/void billing records, line-item builder, minor-unit currency formatting, and "Initiate Checkout" action.
- `frontend/src/workspaces/WorkspacePayments.tsx`: owner-only gateway configuration panel (showing `sandbox_verified` vs `unverified_pending_official_docs` badges, never showing plaintext secrets), payment attempts list with reconciliation & late-payment resolution actions, and owner-only refund dialog (`<dialog>`).
- Wire into `WorkspacePage.tsx`, `WorkspaceCredentials.tsx` (new scopes), `WorkspaceWebhooks.tsx` (new event types), and `frontend/src/i18n/messages.ts` (full EN/AR copy).
