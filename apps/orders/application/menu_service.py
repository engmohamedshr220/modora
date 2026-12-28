from datetime import timedelta
from uuid import UUID

from django.db import DatabaseError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.catalog.application.order_catalog import get_active_order_location
from apps.identity.application.ports import DependencyUnavailable
from apps.integrations.application.events import record_menu_item_event
from apps.orders.application.authority import OrdersAuthority
from apps.orders.application.menu_selectors import (
    get_public_menu,
    get_scoped_menu_item,
    list_scoped_menu_items,
    snapshot_for_menu_item,
    visible_menu_items_queryset,
)
from apps.orders.application.ports import (
    CursorPage,
    OrdersAdmissionPort,
    PublicOrdersAdmissionPort,
    ResourceSnapshot,
)
from apps.orders.domain.errors import (
    InvalidMenuItemTransition,
    InvalidOrdersInput,
    OrdersNotFound,
    OrdersPermissionDenied,
    OrdersPreconditionFailed,
    OrdersPreconditionRequired,
    OrdersRateLimited,
    OrdersUnavailable,
)
from apps.orders.domain.menu_validation import (
    parse_etag,
    validate_menu_item_create,
    validate_menu_item_patch,
)
from apps.orders.domain.transitions import (
    MENU_ITEM_STATUSES,
    can_edit_menu_item,
    next_menu_item_status,
)
from apps.orders.models import MenuItem
from apps.workspaces.application.audit import record_menu_audit
from apps.workspaces.application.permissions import scope_allows_target, validate_active_org_scope
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable
from apps.workspaces.application.settings import workspace_currency
from apps.workspaces.domain.audit import (
    MENU_ITEM_ARCHIVED,
    MENU_ITEM_CREATED,
    MENU_ITEM_PUBLISHED,
    MENU_ITEM_UNPUBLISHED,
    MENU_ITEM_UPDATED,
)

_ACTION_AUDIT_AND_EVENT = {
    "publish": (MENU_ITEM_PUBLISHED, "menu.item_published"),
    "unpublish": (MENU_ITEM_UNPUBLISHED, "menu.item_unpublished"),
    "archive": (MENU_ITEM_ARCHIVED, "menu.item_archived"),
}


def _monotonic(now, previous):
    return max(now, previous + timedelta(microseconds=1))


def _require_expected_version(raw_etag: str | None) -> int:
    if raw_etag is None or not str(raw_etag).strip():
        raise OrdersPreconditionRequired
    return parse_etag(raw_etag)


def _resolve_location_and_scope(
    workspace_id: UUID,
    scope,
    *,
    location_id: UUID | None,
    branch_id: UUID | None,
    department_id: UUID | None,
) -> tuple[UUID | None, UUID | None]:
    if location_id is not None:
        location = get_active_order_location(workspace_id, location_id)
        if location is None:
            raise InvalidOrdersInput([("location_id", "invalid")])
        if location.branch_id is not None:
            if branch_id is not None and branch_id != location.branch_id:
                raise InvalidOrdersInput([("branch_id", "invalid")])
            if department_id is not None and department_id != location.department_id:
                raise InvalidOrdersInput([("department_id", "invalid")])
            branch_id = location.branch_id
            department_id = location.department_id
    if department_id is not None and branch_id is None:
        raise InvalidOrdersInput([("department_id", "invalid")])
    if not scope_allows_target(scope, branch_id=branch_id, department_id=department_id):
        raise OrdersPermissionDenied
    if not validate_active_org_scope(workspace_id, branch_id, department_id):
        raise InvalidOrdersInput([("branch_id", "invalid")])
    return branch_id, department_id


def _menu_audit_metadata(item: MenuItem, actor_type: str, **extra) -> dict:
    metadata = {
        "id": str(item.pk),
        "status": item.status,
        "is_available": item.is_available,
        "price_minor": item.price_minor,
        "currency": item.currency,
        "version": item.version,
        "actor_type": actor_type,
    }
    metadata.update(extra)
    return metadata


class MenuService:
    def __init__(
        self,
        authority: OrdersAuthority,
        admission: OrdersAdmissionPort,
        public_admission: PublicOrdersAdmissionPort,
        *,
        clock=None,
    ):
        self.authority = authority
        self.admission = admission
        self.public_admission = public_admission
        self.clock = clock or timezone.now

    def _admit(self, action: str, context, workspace_id: UUID, source: str) -> None:
        decision = self.admission.admit(
            action, context.actor_type, context.actor_id, workspace_id, source
        )
        if not decision.allowed:
            raise OrdersRateLimited(decision.retry_after)

    def _handle_db_error(self, error: Exception) -> None:
        raise OrdersUnavailable from error

    def list_items(
        self,
        actor,
        workspace_id: UUID,
        *,
        limit: int = 25,
        cursor: str | None = None,
        filters: dict | None = None,
    ) -> CursorPage:
        try:
            context = self.authority.authorize_menu(actor, workspace_id, write=False, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise OrdersUnavailable from error
        self._admit("read", context, workspace_id, actor.source)

        cleaned = dict(filters or {})
        if "status" in cleaned and cleaned["status"] not in MENU_ITEM_STATUSES:
            raise InvalidOrdersInput([("status", "invalid")])
        try:
            return list_scoped_menu_items(
                workspace_id,
                context.actor_type,
                context.actor_id,
                context.scope,
                limit=limit,
                cursor=cursor,
                filters=cleaned,
            )
        except (OperationalError, InterfaceError, DatabaseError) as error:
            self._handle_db_error(error)

    def get_item(self, actor, workspace_id: UUID, item_id: UUID) -> ResourceSnapshot:
        try:
            context = self.authority.authorize_menu(actor, workspace_id, write=False, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise OrdersUnavailable from error
        self._admit("read", context, workspace_id, actor.source)
        try:
            item = get_scoped_menu_item(workspace_id, item_id, context.scope)
            return snapshot_for_menu_item(item)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            self._handle_db_error(error)

    def get_public_menu(self, slug: str, *, source: str) -> dict:
        decision = self.public_admission.admit("read", source)
        if not decision.allowed:
            raise OrdersRateLimited(decision.retry_after)
        try:
            return get_public_menu(slug)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            self._handle_db_error(error)

    def create_item(
        self,
        actor,
        workspace_id: UUID,
        raw_payload: object,
        *,
        request_id: str | UUID,
    ) -> ResourceSnapshot:
        try:
            context = self.authority.authorize_menu(actor, workspace_id, write=True, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise OrdersUnavailable from error
        self._admit("write", context, workspace_id, actor.source)

        parsed = validate_menu_item_create(raw_payload)
        parsed_request_id = UUID(str(request_id))
        try:
            with transaction.atomic():
                locked = self.authority.authorize_menu(actor, workspace_id, write=True, lock=True)
                ws_currency = workspace_currency(workspace_id)
                if parsed["currency"] != ws_currency:
                    raise InvalidOrdersInput([("currency", "invalid")])
                branch_id, department_id = _resolve_location_and_scope(
                    workspace_id,
                    locked.scope,
                    location_id=parsed["location_id"],
                    branch_id=parsed["branch_id"],
                    department_id=parsed["department_id"],
                )
                now = self.clock()
                item = MenuItem.objects.create(
                    workspace_id=workspace_id,
                    name_en=parsed["name_en"],
                    name_ar=parsed["name_ar"],
                    description_en=parsed["description_en"],
                    description_ar=parsed["description_ar"],
                    category_en=parsed["category_en"],
                    category_ar=parsed["category_ar"],
                    display_order=parsed["display_order"],
                    price_minor=parsed["price_minor"],
                    currency=ws_currency,
                    status="draft",
                    is_available=parsed["is_available"],
                    location_id=parsed["location_id"],
                    branch_id=branch_id,
                    department_id=department_id,
                    version=1,
                    created_at=now,
                    updated_at=now,
                )
                record_menu_audit(
                    workspace_id,
                    locked.actor_id,
                    action=MENU_ITEM_CREATED,
                    occurred_at=now,
                    metadata=_menu_audit_metadata(item, locked.actor_type),
                    request_id=parsed_request_id,
                )
                record_menu_item_event(
                    workspace_id=workspace_id,
                    event_type="menu.item_created",
                    menu_item_id=item.pk,
                    status=item.status,
                    is_available=item.is_available,
                    price_minor=item.price_minor,
                    currency=item.currency,
                    version=item.version,
                    location_id=item.location_id,
                    branch_id=item.branch_id,
                    department_id=item.department_id,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                )
                return snapshot_for_menu_item(item)
        except (
            DependencyUnavailable,
            WorkspaceUnavailable,
            OperationalError,
            InterfaceError,
        ) as error:
            self._handle_db_error(error)

    def update_item(
        self,
        actor,
        workspace_id: UUID,
        item_id: UUID,
        raw_payload: object,
        *,
        expected_etag: str | None,
        request_id: str | UUID,
    ) -> ResourceSnapshot:
        try:
            context = self.authority.authorize_menu(actor, workspace_id, write=True, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise OrdersUnavailable from error
        self._admit("write", context, workspace_id, actor.source)

        expected_version = _require_expected_version(expected_etag)
        parsed = validate_menu_item_patch(raw_payload)
        parsed_request_id = UUID(str(request_id))
        try:
            with transaction.atomic():
                locked = self.authority.authorize_menu(actor, workspace_id, write=True, lock=True)
                item = (
                    visible_menu_items_queryset(workspace_id, locked.scope)
                    .select_for_update()
                    .filter(pk=item_id)
                    .first()
                )
                if item is None:
                    raise OrdersNotFound
                if item.version != expected_version:
                    raise OrdersPreconditionFailed
                if not can_edit_menu_item(item.status):
                    raise InvalidMenuItemTransition("Archived menu items cannot be edited.")
                ws_currency = workspace_currency(workspace_id)
                if "currency" in parsed and parsed["currency"] != ws_currency:
                    raise InvalidOrdersInput([("currency", "invalid")])

                next_location = parsed.get("location_id", item.location_id)
                next_branch = parsed.get("branch_id", item.branch_id)
                next_dept = parsed.get("department_id", item.department_id)
                if any(k in parsed for k in ("location_id", "branch_id", "department_id")):
                    next_branch, next_dept = _resolve_location_and_scope(
                        workspace_id,
                        locked.scope,
                        location_id=next_location,
                        branch_id=next_branch,
                        department_id=next_dept,
                    )

                changed_fields = sorted(parsed.keys())
                for field in (
                    "name_en",
                    "name_ar",
                    "description_en",
                    "description_ar",
                    "category_en",
                    "category_ar",
                    "display_order",
                    "price_minor",
                    "currency",
                    "is_available",
                ):
                    if field in parsed:
                        setattr(item, field, parsed[field])
                item.location_id = next_location
                item.branch_id = next_branch
                item.department_id = next_dept
                now = _monotonic(self.clock(), item.updated_at)
                item.version += 1
                item.updated_at = now
                item.save()

                record_menu_audit(
                    workspace_id,
                    locked.actor_id,
                    action=MENU_ITEM_UPDATED,
                    occurred_at=now,
                    metadata=_menu_audit_metadata(
                        item, locked.actor_type, changed_fields=changed_fields
                    ),
                    request_id=parsed_request_id,
                )
                record_menu_item_event(
                    workspace_id=workspace_id,
                    event_type="menu.item_updated",
                    menu_item_id=item.pk,
                    status=item.status,
                    is_available=item.is_available,
                    price_minor=item.price_minor,
                    currency=item.currency,
                    version=item.version,
                    location_id=item.location_id,
                    branch_id=item.branch_id,
                    department_id=item.department_id,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                )
                return snapshot_for_menu_item(item)
        except (
            DependencyUnavailable,
            WorkspaceUnavailable,
            OperationalError,
            InterfaceError,
        ) as error:
            self._handle_db_error(error)

    def transition_item(
        self,
        actor,
        workspace_id: UUID,
        item_id: UUID,
        action: str,
        *,
        expected_etag: str | None,
        request_id: str | UUID,
    ) -> ResourceSnapshot:
        try:
            context = self.authority.authorize_menu(actor, workspace_id, write=True, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise OrdersUnavailable from error
        self._admit("write", context, workspace_id, actor.source)

        expected_version = _require_expected_version(expected_etag)
        parsed_request_id = UUID(str(request_id))
        audit_action, event_type = _ACTION_AUDIT_AND_EVENT[action]
        try:
            with transaction.atomic():
                locked = self.authority.authorize_menu(actor, workspace_id, write=True, lock=True)
                item = (
                    visible_menu_items_queryset(workspace_id, locked.scope)
                    .select_for_update()
                    .filter(pk=item_id)
                    .first()
                )
                if item is None:
                    raise OrdersNotFound
                if item.version != expected_version:
                    raise OrdersPreconditionFailed
                previous_status = item.status
                target_status, timestamp_field = next_menu_item_status(previous_status, action)
                now = _monotonic(self.clock(), item.updated_at)
                item.status = target_status
                if timestamp_field is not None:
                    setattr(item, timestamp_field, now)
                item.version += 1
                item.updated_at = now
                update_fields = ["status", "version", "updated_at"]
                if timestamp_field is not None:
                    update_fields.append(timestamp_field)
                item.save(update_fields=update_fields)

                record_menu_audit(
                    workspace_id,
                    locked.actor_id,
                    action=audit_action,
                    occurred_at=now,
                    metadata=_menu_audit_metadata(
                        item, locked.actor_type, previous_status=previous_status
                    ),
                    request_id=parsed_request_id,
                )
                record_menu_item_event(
                    workspace_id=workspace_id,
                    event_type=event_type,
                    menu_item_id=item.pk,
                    status=item.status,
                    previous_status=previous_status,
                    is_available=item.is_available,
                    price_minor=item.price_minor,
                    currency=item.currency,
                    version=item.version,
                    location_id=item.location_id,
                    branch_id=item.branch_id,
                    department_id=item.department_id,
                    updated_at=now,
                    request_id=parsed_request_id,
                    actor_type=locked.actor_type,
                    actor_id=locked.actor_id,
                )
                return snapshot_for_menu_item(item)
        except (
            DependencyUnavailable,
            WorkspaceUnavailable,
            OperationalError,
            InterfaceError,
        ) as error:
            self._handle_db_error(error)
