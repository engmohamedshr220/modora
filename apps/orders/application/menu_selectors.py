import json
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from django.core import signing
from django.db.models import Q

from apps.catalog.application.publishing import published_profile_workspace_id
from apps.orders.application.ports import CursorPage, ResourceSnapshot
from apps.orders.domain.errors import InvalidOrdersInput, OrdersNotFound
from apps.orders.domain.menu_validation import format_etag
from apps.orders.models import MenuItem
from apps.workspaces.application.entitlements import require_orders_access
from apps.workspaces.application.permissions import ActorScope
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.application.settings import workspace_currency

_MENU_CURSOR_SIGNER = signing.Signer(salt="orders.menu_items.cursor.v1")
_MAX_CURSOR_LENGTH = 1024


def _utc_iso(value) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def serialize_menu_item(item: MenuItem) -> dict:
    return {
        "id": str(item.pk),
        "name_en": item.name_en,
        "name_ar": item.name_ar,
        "description_en": item.description_en,
        "description_ar": item.description_ar,
        "category_en": item.category_en,
        "category_ar": item.category_ar,
        "display_order": item.display_order,
        "price_minor": item.price_minor,
        "currency": item.currency,
        "status": item.status,
        "is_available": item.is_available,
        "location_id": str(item.location_id) if item.location_id is not None else None,
        "branch_id": str(item.branch_id) if item.branch_id is not None else None,
        "department_id": str(item.department_id) if item.department_id is not None else None,
        "version": item.version,
        "published_at": _utc_iso(item.published_at),
        "archived_at": _utc_iso(item.archived_at),
        "created_at": _utc_iso(item.created_at),
        "updated_at": _utc_iso(item.updated_at),
    }


def serialize_public_menu_item(item: MenuItem) -> dict:
    return {
        "id": str(item.pk),
        "name_en": item.name_en,
        "name_ar": item.name_ar,
        "description_en": item.description_en,
        "description_ar": item.description_ar,
        "category_en": item.category_en,
        "category_ar": item.category_ar,
        "display_order": item.display_order,
        "price_minor": item.price_minor,
        "currency": item.currency,
        "is_available": item.is_available,
        "location_id": str(item.location_id) if item.location_id is not None else None,
    }


def snapshot_for_menu_item(item: MenuItem) -> ResourceSnapshot:
    return ResourceSnapshot(body=serialize_menu_item(item), etag=format_etag(item.version))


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


def _encode_menu_cursor(scope_digest: str, display_order: int, created_at, item_id: UUID) -> str:
    payload = [scope_digest, display_order, created_at.isoformat(), str(item_id)]
    return _MENU_CURSOR_SIGNER.sign(json.dumps(payload, separators=(",", ":")))


def _decode_menu_cursor(cursor: str, scope_digest: str) -> tuple[int, datetime, UUID]:
    try:
        if not isinstance(cursor, str) or len(cursor) > _MAX_CURSOR_LENGTH:
            raise ValueError
        digest, display_order, raw_ts, raw_id = json.loads(_MENU_CURSOR_SIGNER.unsign(cursor))
        if digest != scope_digest:
            raise ValueError
        if isinstance(display_order, bool) or not isinstance(display_order, int):
            raise ValueError
        created_at = datetime.fromisoformat(raw_ts)
        item_id = UUID(raw_id)
        if created_at.tzinfo is None or str(item_id) != raw_id:
            raise ValueError
        return display_order, created_at, item_id
    except (ValueError, TypeError, signing.BadSignature) as error:
        raise InvalidOrdersInput([("cursor", "invalid")]) from error


def visible_menu_items_queryset(workspace_id: UUID, scope: ActorScope):
    query = MenuItem.objects.filter(workspace_id=workspace_id)
    if not scope.is_workspace_wide:
        if scope.branch_id is None:
            return query.none()
        if scope.department_id is not None:
            query = query.filter(
                Q(branch_id__isnull=True)
                | Q(branch_id=scope.branch_id, department_id=scope.department_id)
            )
        else:
            query = query.filter(Q(branch_id__isnull=True) | Q(branch_id=scope.branch_id))
    return query


def get_scoped_menu_item(workspace_id: UUID, item_id: UUID, scope: ActorScope) -> MenuItem:
    item = visible_menu_items_queryset(workspace_id, scope).filter(pk=item_id).first()
    if item is None:
        raise OrdersNotFound
    return item


def list_scoped_menu_items(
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
    query = visible_menu_items_queryset(workspace_id, scope)
    if "status" in active_filters:
        query = query.filter(status=active_filters["status"])
    if "is_available" in active_filters:
        query = query.filter(is_available=active_filters["is_available"])

    digest = _scope_hash(workspace_id, actor_type, actor_id, scope, active_filters)
    if cursor is not None:
        anchor_order, anchor_ts, anchor_id = _decode_menu_cursor(cursor, digest)
        query = query.filter(
            Q(display_order__gt=anchor_order)
            | Q(display_order=anchor_order, created_at__gt=anchor_ts)
            | Q(display_order=anchor_order, created_at=anchor_ts, id__gt=anchor_id)
        )

    rows = list(query.order_by("display_order", "created_at", "id")[: limit + 1])
    has_next = len(rows) > limit
    rows = rows[:limit]
    next_cursor = None
    if has_next and rows:
        last = rows[-1]
        next_cursor = _encode_menu_cursor(digest, last.display_order, last.created_at, last.pk)
    return CursorPage(items=[serialize_menu_item(row) for row in rows], next_cursor=next_cursor)


def get_public_menu(slug: str) -> dict:
    workspace_id = published_profile_workspace_id(slug)
    if workspace_id is None:
        raise OrdersNotFound
    try:
        require_orders_access(workspace_id)
    except EntitlementRequired as error:
        raise OrdersNotFound from error
    currency = workspace_currency(workspace_id)
    rows = list(
        MenuItem.objects.filter(workspace_id=workspace_id, status="published").order_by(
            "display_order", "created_at", "id"
        )
    )
    return {
        "profile_slug": slug,
        "currency": currency,
        "items": [serialize_public_menu_item(row) for row in rows],
    }
