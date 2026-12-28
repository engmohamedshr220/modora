from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class LineItemInput:
    description: str
    quantity: int
    unit_amount_minor: int
    sort_order: int = 0
    description_ar: str | None = None


@dataclass(frozen=True)
class ComputedLineItem:
    description: str
    quantity: int
    unit_amount_minor: int
    line_total_minor: int
    sort_order: int
    description_ar: str | None = None


@dataclass(frozen=True)
class RecordTotals:
    subtotal_minor: int
    tax_minor: int
    discount_minor: int
    total_minor: int
    line_items: tuple[ComputedLineItem, ...]


@dataclass(frozen=True)
class BillingSequenceState:
    workspace_id: UUID
    next_number: int


@dataclass(frozen=True)
class BillingRecordDraft:
    record_type: str
    currency: str
    subtotal_minor: int
    tax_minor: int
    discount_minor: int
    total_minor: int
    line_items: tuple[ComputedLineItem, ...]
    title_en: str | None = None
    title_ar: str | None = None
    customer_id: UUID | None = None
    branch_id: UUID | None = None
    department_id: UUID | None = None
    payable_ref_type: str | None = None
    payable_ref_id: UUID | None = None
    reference_record_id: UUID | None = None
    due_at: datetime | None = None
