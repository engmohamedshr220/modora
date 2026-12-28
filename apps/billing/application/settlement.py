from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from django.db import connection

from apps.billing.domain.calculations import compute_balance_due, validate_currency
from apps.billing.domain.errors import BillingRecordNotFound, InvalidBillingInput
from apps.billing.domain.transitions import next_status_after_settlement
from apps.billing.models import BillingRecord
from apps.workspaces.application.audit import record_billing_audit
from apps.workspaces.domain.audit import BILLING_RECORD_SETTLED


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


def _to_snapshot(record: BillingRecord) -> PayableRecordSnapshot:
    return PayableRecordSnapshot(
        billing_record_id=record.pk,
        workspace_id=record.workspace_id,
        invoice_number=record.invoice_number,
        record_type=record.record_type,
        status=record.status,
        currency=record.currency,
        total_minor=record.total_minor,
        paid_minor=record.paid_minor,
        refunded_minor=record.refunded_minor,
        balance_due_minor=compute_balance_due(record.total_minor, record.paid_minor),
        branch_id=record.branch_id,
        department_id=record.department_id,
        payable_ref_type=record.payable_ref_type,
        payable_ref_id=record.payable_ref_id,
        version=record.version,
    )


def get_payable_snapshot(*, workspace_id: UUID, billing_record_id: UUID) -> PayableRecordSnapshot:
    record = BillingRecord.objects.filter(workspace_id=workspace_id, pk=billing_record_id).first()
    if record is None:
        raise BillingRecordNotFound
    return _to_snapshot(record)


def lock_billing_record_for_settlement(
    *, workspace_id: UUID, billing_record_id: UUID
) -> PayableRecordSnapshot:
    if not connection.in_atomic_block:
        raise RuntimeError("Locking a billing record requires an active transaction.")
    record = (
        BillingRecord.objects.select_for_update()
        .filter(workspace_id=workspace_id, pk=billing_record_id)
        .first()
    )
    if record is None:
        raise BillingRecordNotFound
    return _to_snapshot(record)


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
) -> SettlementResult:
    if not connection.in_atomic_block:
        raise RuntimeError("Payment settlement requires an active transaction.")
    if isinstance(settled_minor, bool) or not isinstance(settled_minor, int) or settled_minor <= 0:
        raise InvalidBillingInput([("settled_minor", "invalid")])
    normalized_currency = validate_currency(currency)

    record = (
        BillingRecord.objects.select_for_update()
        .filter(workspace_id=workspace_id, pk=billing_record_id)
        .first()
    )
    if record is None:
        raise BillingRecordNotFound
    if record.currency != normalized_currency:
        raise InvalidBillingInput([("currency", "invalid")])

    if record.status == "void":
        return SettlementResult(
            applied=False,
            late_payment=True,
            reason="billing_record_void",
            snapshot=_to_snapshot(record),
        )
    if record.status == "draft":
        return SettlementResult(
            applied=False,
            late_payment=True,
            reason="billing_record_not_issued",
            snapshot=_to_snapshot(record),
        )
    if record.status == "paid" or record.paid_minor + settled_minor > record.total_minor:
        return SettlementResult(
            applied=False,
            late_payment=True,
            reason="overpayment",
            snapshot=_to_snapshot(record),
        )

    new_paid_minor = record.paid_minor + settled_minor
    new_status = next_status_after_settlement(record.status, record.total_minor, new_paid_minor)
    effective_at = max(occurred_at, record.updated_at)

    record.paid_minor = new_paid_minor
    record.status = new_status
    record.version += 1
    record.updated_at = effective_at
    record.save(update_fields=["paid_minor", "status", "version", "updated_at"])

    audit_request_id = request_id if request_id is not None else uuid4()
    record_billing_audit(
        workspace_id,
        actor_id,
        action=BILLING_RECORD_SETTLED,
        occurred_at=effective_at,
        metadata={
            "id": str(record.pk),
            "invoice_number": record.invoice_number,
            "record_type": record.record_type,
            "status": record.status,
            "currency": record.currency,
            "settled_minor": settled_minor,
            "paid_minor": record.paid_minor,
            "total_minor": record.total_minor,
            "version": record.version,
            "actor_type": actor_type,
        },
        request_id=audit_request_id,
    )
    return SettlementResult(
        applied=True,
        late_payment=False,
        reason=None,
        snapshot=_to_snapshot(record),
    )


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
) -> PayableRecordSnapshot:
    if not connection.in_atomic_block:
        raise RuntimeError("Refund settlement requires an active transaction.")
    if (
        isinstance(refunded_minor, bool)
        or not isinstance(refunded_minor, int)
        or refunded_minor <= 0
    ):
        raise InvalidBillingInput([("refunded_minor", "invalid")])
    normalized_currency = validate_currency(currency)

    record = (
        BillingRecord.objects.select_for_update()
        .filter(workspace_id=workspace_id, pk=billing_record_id)
        .first()
    )
    if record is None:
        raise BillingRecordNotFound
    if record.currency != normalized_currency:
        raise InvalidBillingInput([("currency", "invalid")])
    if record.refunded_minor + refunded_minor > record.paid_minor:
        raise InvalidBillingInput([("refunded_minor", "invalid")])

    effective_at = max(occurred_at, record.updated_at)
    record.refunded_minor += refunded_minor
    record.version += 1
    record.updated_at = effective_at
    record.save(update_fields=["refunded_minor", "version", "updated_at"])

    audit_request_id = request_id if request_id is not None else uuid4()
    record_billing_audit(
        workspace_id,
        actor_id,
        action=BILLING_RECORD_SETTLED,
        occurred_at=effective_at,
        metadata={
            "id": str(record.pk),
            "invoice_number": record.invoice_number,
            "record_type": record.record_type,
            "status": record.status,
            "currency": record.currency,
            "refunded_delta_minor": refunded_minor,
            "refunded_minor": record.refunded_minor,
            "paid_minor": record.paid_minor,
            "total_minor": record.total_minor,
            "version": record.version,
            "actor_type": actor_type,
        },
        request_id=audit_request_id,
    )
    return _to_snapshot(record)
