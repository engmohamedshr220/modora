from datetime import UTC
from hashlib import sha256
from uuid import UUID

from django.db.models import Q

from apps.billing.application.ports import BillingPage, BillingSnapshot
from apps.billing.domain.calculations import compute_balance_due, format_etag
from apps.billing.domain.errors import BillingRecordNotFound, InvalidBillingInput
from apps.billing.models import BillingRecord
from apps.workspaces.application.permissions import ActorScope
from modora.api.pagination import SignedCursorCodec

_CURSOR = SignedCursorCodec("billing.records.cursor")


def _utc_iso(value) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def serialize_line_item(item) -> dict:
    return {
        "id": str(item.pk),
        "description": item.description,
        "description_ar": item.description_ar,
        "quantity": item.quantity,
        "unit_amount_minor": item.unit_amount_minor,
        "line_total_minor": item.line_total_minor,
        "sort_order": item.sort_order,
    }


def serialize_billing_record(record: BillingRecord) -> dict:
    items = list(record.line_items.all())
    return {
        "id": str(record.pk),
        "record_type": record.record_type,
        "invoice_number": record.invoice_number,
        "status": record.status,
        "currency": record.currency,
        "title_en": record.title_en,
        "title_ar": record.title_ar,
        "subtotal_minor": record.subtotal_minor,
        "tax_minor": record.tax_minor,
        "discount_minor": record.discount_minor,
        "total_minor": record.total_minor,
        "paid_minor": record.paid_minor,
        "refunded_minor": record.refunded_minor,
        "balance_due_minor": compute_balance_due(record.total_minor, record.paid_minor),
        "customer_id": str(record.customer_id) if record.customer_id is not None else None,
        "branch_id": str(record.branch_id) if record.branch_id is not None else None,
        "department_id": str(record.department_id) if record.department_id is not None else None,
        "payable_ref_type": record.payable_ref_type,
        "payable_ref_id": str(record.payable_ref_id) if record.payable_ref_id is not None else None,
        "reference_record_id": (
            str(record.reference_record_id) if record.reference_record_id is not None else None
        ),
        "due_at": _utc_iso(record.due_at),
        "issued_at": _utc_iso(record.issued_at),
        "voided_at": _utc_iso(record.voided_at),
        "version": record.version,
        "line_items": [serialize_line_item(item) for item in items],
        "created_at": _utc_iso(record.created_at),
        "updated_at": _utc_iso(record.updated_at),
    }


def snapshot_for_record(record: BillingRecord) -> BillingSnapshot:
    return BillingSnapshot(
        body=serialize_billing_record(record),
        etag=format_etag(record.version),
    )


def _scope_key(
    workspace_id: UUID,
    actor_type: str,
    actor_id: UUID,
    scope: ActorScope,
    filters: dict,
) -> str:
    raw = ":".join(
        (
            str(workspace_id),
            actor_type,
            str(actor_id),
            str(scope.branch_id),
            str(scope.department_id),
            repr(sorted((k, str(v)) for k, v in filters.items())),
        )
    )
    return sha256(raw.encode()).hexdigest()


def visible_billing_queryset(workspace_id: UUID, scope: ActorScope):
    query = BillingRecord.objects.filter(workspace_id=workspace_id)
    if not scope.is_workspace_wide:
        if scope.branch_id is None:
            return query.none()
        query = query.filter(branch_id=scope.branch_id)
        if scope.department_id is not None:
            query = query.filter(department_id=scope.department_id)
    return query


def get_scoped_billing_record(
    workspace_id: UUID,
    record_id: UUID,
    scope: ActorScope,
) -> BillingRecord:
    record = (
        visible_billing_queryset(workspace_id, scope)
        .prefetch_related("line_items")
        .filter(pk=record_id)
        .first()
    )
    if record is None:
        raise BillingRecordNotFound
    return record


def list_scoped_billing_records(
    workspace_id: UUID,
    actor_type: str,
    actor_id: UUID,
    scope: ActorScope,
    *,
    limit: int = 25,
    cursor: str | None = None,
    filters: dict | None = None,
) -> BillingPage:
    active_filters = dict(filters or {})
    query = visible_billing_queryset(workspace_id, scope).prefetch_related("line_items")
    if "status" in active_filters:
        query = query.filter(status=active_filters["status"])
    if "record_type" in active_filters:
        query = query.filter(record_type=active_filters["record_type"])
    if "customer_id" in active_filters:
        query = query.filter(customer_id=active_filters["customer_id"])

    scope_hash = _scope_key(workspace_id, actor_type, actor_id, scope, active_filters)
    direction = "next"
    anchor = None
    if cursor is not None:
        try:
            direction, anchor_ts, anchor_id = _CURSOR.decode(cursor, scope_hash)
            anchor = (anchor_ts, anchor_id)
        except ValueError as error:
            raise InvalidBillingInput([("cursor", "invalid")]) from error

    if direction == "previous" and anchor is not None:
        anchor_ts, anchor_id = anchor
        rows = list(
            query.filter(
                Q(created_at__gt=anchor_ts) | Q(created_at=anchor_ts, id__gt=anchor_id)
            ).order_by("created_at", "id")[: limit + 1]
        )
        has_previous = len(rows) > limit
        rows = list(reversed(rows[:limit]))
        has_next = bool(rows)
    else:
        if anchor is not None:
            anchor_ts, anchor_id = anchor
            query = query.filter(
                Q(created_at__lt=anchor_ts) | Q(created_at=anchor_ts, id__lt=anchor_id)
            )
        rows = list(query.order_by("-created_at", "-id")[: limit + 1])
        has_next = len(rows) > limit
        rows = rows[:limit]
        has_previous = anchor is not None

    next_cursor = None
    previous_cursor = None
    if rows:
        if has_next:
            last = rows[-1]
            next_cursor = _CURSOR.encode(scope_hash, "next", last.created_at, last.pk)
        if has_previous:
            first = rows[0]
            previous_cursor = _CURSOR.encode(scope_hash, "previous", first.created_at, first.pk)

    return BillingPage(
        results=[serialize_billing_record(row) for row in rows],
        next_cursor=next_cursor,
        previous_cursor=previous_cursor,
    )
