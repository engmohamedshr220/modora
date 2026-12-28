from datetime import UTC
from hashlib import sha256
from uuid import UUID

from django.db.models import Prefetch, Q

from apps.catalog.application.publishing import published_profile_workspace_id
from apps.orders.application.ports import CursorPage, ResourceSnapshot
from apps.orders.domain.errors import InvalidOrdersInput, OrdersNotFound
from apps.orders.domain.menu_validation import format_etag
from apps.orders.domain.order_pricing import verify_public_status_token
from apps.orders.models import Order, OrderLineItem
from apps.workspaces.application.entitlements import require_orders_access
from apps.workspaces.application.permissions import ActorScope
from apps.workspaces.application.ports import EntitlementRequired
from modora.api.pagination import SignedCursorCodec

_ORDER_CURSOR = SignedCursorCodec("orders.orders.cursor.v1")
_LINE_ITEMS_PREFETCH = Prefetch(
    "line_items",
    queryset=OrderLineItem.objects.order_by("sort_order", "id"),
)


def _utc_iso(value) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def serialize_order_line_item(item: OrderLineItem) -> dict:
    return {
        "id": str(item.pk),
        "menu_item_id": str(item.menu_item_id),
        "name_en_snapshot": item.name_en_snapshot,
        "name_ar_snapshot": item.name_ar_snapshot,
        "unit_price_minor_snapshot": item.unit_price_minor_snapshot,
        "quantity": item.quantity,
        "line_total_minor": item.line_total_minor,
        "currency": item.currency,
        "sort_order": item.sort_order,
    }


def serialize_order(order: Order) -> dict:
    return {
        "id": str(order.pk),
        "order_number": order.order_number,
        "status": order.status,
        "source": order.source,
        "currency": order.currency,
        "subtotal_minor": order.subtotal_minor,
        "total_minor": order.total_minor,
        "item_count": order.item_count,
        "customer_id": str(order.customer_id) if order.customer_id is not None else None,
        "guest_name": order.guest_name,
        "guest_phone": order.guest_phone,
        "guest_email": order.guest_email,
        "notes": order.notes,
        "location_id": str(order.location_id) if order.location_id is not None else None,
        "branch_id": str(order.branch_id) if order.branch_id is not None else None,
        "department_id": str(order.department_id) if order.department_id is not None else None,
        "billing_record_id": (
            str(order.billing_record_id) if order.billing_record_id is not None else None
        ),
        "line_items": [serialize_order_line_item(line) for line in order.line_items.all()],
        "submitted_at": _utc_iso(order.submitted_at),
        "confirmed_at": _utc_iso(order.confirmed_at),
        "preparing_at": _utc_iso(order.preparing_at),
        "ready_at": _utc_iso(order.ready_at),
        "completed_at": _utc_iso(order.completed_at),
        "cancelled_at": _utc_iso(order.cancelled_at),
        "cancellation_reason": order.cancellation_reason,
        "version": order.version,
        "created_at": _utc_iso(order.created_at),
        "updated_at": _utc_iso(order.updated_at),
    }


def serialize_public_order_submission(order: Order) -> dict:
    return {
        "id": str(order.pk),
        "order_number": order.order_number,
        "status": order.status,
        "currency": order.currency,
        "subtotal_minor": order.subtotal_minor,
        "total_minor": order.total_minor,
        "item_count": order.item_count,
        "line_items": [serialize_order_line_item(line) for line in order.line_items.all()],
        "submitted_at": _utc_iso(order.submitted_at),
        "updated_at": _utc_iso(order.updated_at),
    }


def serialize_public_order_status(order: Order) -> dict:
    return {
        "id": str(order.pk),
        "order_number": order.order_number,
        "status": order.status,
        "currency": order.currency,
        "subtotal_minor": order.subtotal_minor,
        "total_minor": order.total_minor,
        "item_count": order.item_count,
        "line_items": [serialize_order_line_item(line) for line in order.line_items.all()],
        "submitted_at": _utc_iso(order.submitted_at),
        "confirmed_at": _utc_iso(order.confirmed_at),
        "preparing_at": _utc_iso(order.preparing_at),
        "ready_at": _utc_iso(order.ready_at),
        "completed_at": _utc_iso(order.completed_at),
        "cancelled_at": _utc_iso(order.cancelled_at),
        "updated_at": _utc_iso(order.updated_at),
    }


def snapshot_for_order(order: Order) -> ResourceSnapshot:
    return ResourceSnapshot(body=serialize_order(order), etag=format_etag(order.version))


def _scope_hash(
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
    return sha256(raw.encode("utf-8")).hexdigest()


def visible_orders_queryset(workspace_id: UUID, scope: ActorScope):
    query = Order.objects.filter(workspace_id=workspace_id)
    if not scope.is_workspace_wide:
        if scope.branch_id is None:
            return query.none()
        query = query.filter(branch_id=scope.branch_id)
        if scope.department_id is not None:
            query = query.filter(department_id=scope.department_id)
    return query


def get_scoped_order(workspace_id: UUID, order_id: UUID, scope: ActorScope) -> Order:
    order = (
        visible_orders_queryset(workspace_id, scope)
        .prefetch_related(_LINE_ITEMS_PREFETCH)
        .filter(pk=order_id)
        .first()
    )
    if order is None:
        raise OrdersNotFound
    return order


def list_scoped_orders(
    workspace_id: UUID,
    actor_type: str,
    actor_id: UUID,
    scope: ActorScope,
    *,
    limit: int = 25,
    cursor: str | None = None,
    filters: dict | None = None,
) -> CursorPage:
    active_filters = dict(filters or {})
    query = visible_orders_queryset(workspace_id, scope).prefetch_related(_LINE_ITEMS_PREFETCH)
    if "status" in active_filters:
        query = query.filter(status=active_filters["status"])

    scope_digest = _scope_hash(workspace_id, actor_type, actor_id, scope, active_filters)
    if cursor is not None:
        try:
            direction, anchor_ts, anchor_id = _ORDER_CURSOR.decode(cursor, scope_digest)
        except ValueError as error:
            raise InvalidOrdersInput([("cursor", "invalid")]) from error
        if direction != "next":
            raise InvalidOrdersInput([("cursor", "invalid")])
        query = query.filter(
            Q(created_at__lt=anchor_ts) | Q(created_at=anchor_ts, id__lt=anchor_id)
        )

    rows = list(query.order_by("-created_at", "-id")[: limit + 1])
    has_next = len(rows) > limit
    rows = rows[:limit]
    next_cursor = None
    if has_next and rows:
        last = rows[-1]
        next_cursor = _ORDER_CURSOR.encode(scope_digest, "next", last.created_at, last.pk)
    return CursorPage(items=[serialize_order(row) for row in rows], next_cursor=next_cursor)


def get_public_order_status(
    slug: str, order_id: UUID, raw_token: str | None, *, recovery_cutoff
) -> dict:
    if not raw_token or not isinstance(raw_token, str):
        raise OrdersNotFound
    workspace_id = published_profile_workspace_id(slug)
    if workspace_id is None:
        raise OrdersNotFound
    try:
        require_orders_access(workspace_id)
    except EntitlementRequired as error:
        raise OrdersNotFound from error
    order = (
        Order.objects.filter(
            workspace_id=workspace_id,
            pk=order_id,
            source="public",
            public_status_token_digest__isnull=False,
        )
        .filter(Q(public_account_id__isnull=True) | Q(submitted_at__gt=recovery_cutoff))
        .prefetch_related(_LINE_ITEMS_PREFETCH)
        .first()
    )
    if order is None or not verify_public_status_token(raw_token, order.public_status_token_digest):
        raise OrdersNotFound
    return serialize_public_order_status(order)
