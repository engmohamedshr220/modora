from datetime import UTC, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from django.db import DatabaseError, IntegrityError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from apps.catalog.application.order_catalog import get_active_order_location
from apps.catalog.application.publishing import published_profile_workspace_id
from apps.customers.application.order_customers import get_active_order_customer
from apps.identity.application.ports import AuthenticationRequired, DependencyUnavailable
from apps.identity.application.sessions import current_account_id, locked_account_id
from apps.integrations.application.events import record_order_event
from apps.integrations.application.idempotency import IdempotencyScope, IdempotencyService
from apps.orders.application.authority import OrdersAuthority
from apps.orders.application.order_selectors import (
    get_public_order_status,
    get_scoped_order,
    list_scoped_orders,
    serialize_order,
    serialize_public_order_submission,
    snapshot_for_order,
    visible_orders_queryset,
)
from apps.orders.application.ports import (
    CursorPage,
    OrdersAdmissionPort,
    PublicOrdersAdmissionPort,
    ResourceSnapshot,
)
from apps.orders.domain.errors import (
    InvalidOrdersInput,
    MenuItemUnavailable,
    OrdersNotFound,
    OrdersPermissionDenied,
    OrdersPreconditionFailed,
    OrdersPreconditionRequired,
    OrdersRateLimited,
    OrdersUnavailable,
)
from apps.orders.domain.menu_validation import format_etag, parse_etag
from apps.orders.domain.order_pricing import (
    MenuItemPricingSnapshot,
    calculate_order_totals,
    format_order_number,
    generate_public_status_token,
    hash_public_status_token,
    validate_cancel_payload,
    validate_private_order_payload,
    validate_public_order_payload,
)
from apps.orders.domain.transitions import ORDER_STATUSES, next_order_status
from apps.orders.models import MenuItem, Order, OrderLineItem, OrderSequence
from apps.workspaces.application.audit import record_order_audit
from apps.workspaces.application.entitlements import require_orders_access
from apps.workspaces.application.permissions import (
    lock_workspace,
    scope_allows_target,
    validate_active_org_scope,
)
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.application.ports import Unavailable as WorkspaceUnavailable
from apps.workspaces.application.settings import workspace_currency
from apps.workspaces.domain.audit import (
    ORDER_CANCELLED,
    ORDER_COMPLETED,
    ORDER_CONFIRMED,
    ORDER_PREPARING,
    ORDER_READY,
    ORDER_SUBMITTED,
)

_ACTION_AUDIT_ACTIONS = {
    "confirm": ORDER_CONFIRMED,
    "prepare": ORDER_PREPARING,
    "ready": ORDER_READY,
    "complete": ORDER_COMPLETED,
    "cancel": ORDER_CANCELLED,
}
_ACCOUNT_RECOVERY_WINDOW = timedelta(days=30)


def _monotonic(now, previous):
    return max(now, previous + timedelta(microseconds=1))


def _require_expected_version(raw_etag: str | None) -> int:
    if raw_etag is None or not str(raw_etag).strip():
        raise OrdersPreconditionRequired
    return parse_etag(raw_etag)


def _public_guest_caller_id(workspace_id: UUID, source: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"modora:public_order:{workspace_id}:{source}")


def _lock_order_sequence(workspace_id: UUID, now) -> OrderSequence:
    try:
        with transaction.atomic():
            seq = (
                OrderSequence.objects.select_for_update().filter(workspace_id=workspace_id).first()
            )
            if seq is None:
                seq = OrderSequence.objects.create(
                    workspace_id=workspace_id,
                    next_number=1,
                    updated_at=now,
                )
    except IntegrityError:
        seq = OrderSequence.objects.select_for_update().get(workspace_id=workspace_id)
    return seq


def _advance_order_sequence(seq: OrderSequence, now) -> str:
    assigned = seq.next_number
    seq.next_number = assigned + 1
    seq.updated_at = _monotonic(now, seq.updated_at)
    seq.save(update_fields=["next_number", "updated_at"])
    return format_order_number(now.astimezone(UTC).year, assigned)


def _order_audit_metadata(order: Order, actor_type: str, **extra) -> dict:
    metadata = {
        "id": str(order.pk),
        "order_number": order.order_number,
        "status": order.status,
        "source": order.source,
        "currency": order.currency,
        "subtotal_minor": order.subtotal_minor,
        "total_minor": order.total_minor,
        "item_count": order.item_count,
        "version": order.version,
        "actor_type": actor_type,
    }
    metadata.update(extra)
    return metadata


def _load_and_validate_menu_items(
    workspace_id: UUID,
    requested_items,
    ws_currency: str,
    *,
    scope=None,
) -> dict[UUID, MenuItemPricingSnapshot]:
    sorted_ids = sorted({item.menu_item_id for item in requested_items}, key=str)
    locked_rows = list(
        MenuItem.objects.select_for_update()
        .filter(workspace_id=workspace_id, id__in=sorted_ids)
        .order_by("id")
    )
    rows_by_id = {row.pk: row for row in locked_rows}

    missing_or_hidden = []
    unavailable_ids = []
    snapshots: dict[UUID, MenuItemPricingSnapshot] = {}

    for req in requested_items:
        row = rows_by_id.get(req.menu_item_id)
        if row is None:
            missing_or_hidden.append(str(req.menu_item_id))
            continue
        if (
            scope is not None
            and not scope.is_workspace_wide
            and row.branch_id is not None
            and not scope_allows_target(
                scope, branch_id=row.branch_id, department_id=row.department_id
            )
        ):
            missing_or_hidden.append(str(req.menu_item_id))
            continue
        if row.status != "published" or not row.is_available:
            unavailable_ids.append(str(req.menu_item_id))
            continue
        if row.currency != ws_currency:
            raise InvalidOrdersInput([("currency", "invalid")])
        snapshots[req.menu_item_id] = MenuItemPricingSnapshot(
            menu_item_id=row.pk,
            name_en=row.name_en,
            name_ar=row.name_ar,
            unit_price_minor=row.price_minor,
            currency=row.currency,
        )

    if missing_or_hidden:
        raise InvalidOrdersInput([("items", "invalid")])
    if unavailable_ids:
        raise MenuItemUnavailable(unavailable_ids)
    return snapshots


def _persist_order_and_lines(
    *,
    workspace_id: UUID,
    order_number: str,
    source: str,
    totals,
    guest_name: str,
    guest_phone: str,
    guest_email: str,
    notes: str,
    customer_id: UUID | None = None,
    location_id: UUID | None = None,
    branch_id: UUID | None = None,
    department_id: UUID | None = None,
    billing_record_id: UUID | None = None,
    public_status_token_digest: str | None = None,
    public_account_id: UUID | None = None,
    now,
) -> Order:
    order = Order.objects.create(
        workspace_id=workspace_id,
        order_number=order_number,
        status="submitted",
        source=source,
        currency=totals.currency,
        subtotal_minor=totals.subtotal_minor,
        total_minor=totals.total_minor,
        item_count=totals.item_count,
        customer_id=customer_id,
        guest_name=guest_name,
        guest_phone=guest_phone,
        guest_email=guest_email,
        notes=notes,
        location_id=location_id,
        branch_id=branch_id,
        department_id=department_id,
        billing_record_id=billing_record_id,
        public_status_token_digest=public_status_token_digest,
        public_account_id=public_account_id,
        submitted_at=now,
        version=1,
        created_at=now,
        updated_at=now,
    )
    OrderLineItem.objects.bulk_create(
        [
            OrderLineItem(
                order=order,
                menu_item_id=line.menu_item_id,
                name_en_snapshot=line.name_en_snapshot,
                name_ar_snapshot=line.name_ar_snapshot,
                unit_price_minor_snapshot=line.unit_price_minor_snapshot,
                quantity=line.quantity,
                line_total_minor=line.line_total_minor,
                currency=line.currency,
                sort_order=line.sort_order,
            )
            for line in totals.line_items
        ]
    )
    return Order.objects.prefetch_related("line_items").get(pk=order.pk)


class OrderService:
    def __init__(
        self,
        authority: OrdersAuthority,
        admission: OrdersAdmissionPort,
        public_admission: PublicOrdersAdmissionPort,
        idempotency: IdempotencyService,
        *,
        clock=None,
    ):
        self.authority = authority
        self.admission = admission
        self.public_admission = public_admission
        self.idempotency = idempotency
        self.clock = clock or timezone.now

    def _admit(self, action: str, context, workspace_id: UUID, source: str) -> None:
        decision = self.admission.admit(
            action, context.actor_type, context.actor_id, workspace_id, source
        )
        if not decision.allowed:
            raise OrdersRateLimited(decision.retry_after)

    def _handle_db_error(self, error: Exception) -> None:
        raise OrdersUnavailable from error

    def list_orders(
        self,
        actor,
        workspace_id: UUID,
        *,
        limit: int = 25,
        cursor: str | None = None,
        filters: dict | None = None,
    ) -> CursorPage:
        try:
            context = self.authority.authorize_orders(actor, workspace_id, write=False, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise OrdersUnavailable from error
        self._admit("read", context, workspace_id, actor.source)

        cleaned = dict(filters or {})
        if "status" in cleaned and cleaned["status"] not in ORDER_STATUSES:
            raise InvalidOrdersInput([("status", "invalid")])
        try:
            return list_scoped_orders(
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

    def get_order(self, actor, workspace_id: UUID, order_id: UUID) -> ResourceSnapshot:
        try:
            context = self.authority.authorize_orders(actor, workspace_id, write=False, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise OrdersUnavailable from error
        self._admit("read", context, workspace_id, actor.source)
        try:
            order = get_scoped_order(workspace_id, order_id, context.scope)
            return snapshot_for_order(order)
        except (OperationalError, InterfaceError, DatabaseError) as error:
            self._handle_db_error(error)

    def submit_order(
        self,
        actor,
        workspace_id: UUID,
        raw_payload: object,
        *,
        idempotency_key: str | None,
        request_id: str | UUID,
    ) -> tuple[ResourceSnapshot, bool]:
        try:
            context = self.authority.authorize_orders(actor, workspace_id, write=True, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise OrdersUnavailable from error
        self._admit("write", context, workspace_id, actor.source)

        parsed = validate_private_order_payload(raw_payload)
        parsed_request_id = UUID(str(request_id))
        source_channel = "api" if context.actor_type == "api_credential" else "dashboard"
        idempotency_scope = IdempotencyScope(
            workspace_id=workspace_id,
            caller_type=context.actor_type,
            caller_id=context.actor_id,
            operation="orders.order.submit",
            method="POST",
            route="/v1/orders",
        )

        def _action():
            # Lock order: Workspace -> OrderSequence -> MenuItem (ORDER BY id ASC) -> Order
            locked = self.authority.authorize_orders(actor, workspace_id, write=True, lock=True)
            ws_currency = workspace_currency(workspace_id)

            customer_id = parsed["customer_id"]
            if (
                customer_id is not None
                and get_active_order_customer(workspace_id, customer_id) is None
            ):
                raise InvalidOrdersInput([("customer_id", "invalid")])

            branch_id = parsed["branch_id"]
            department_id = parsed["department_id"]
            location_id = parsed["location_id"]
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
            if branch_id is None and not locked.scope.is_workspace_wide:
                branch_id = locked.scope.branch_id
                department_id = locked.scope.department_id
            if not scope_allows_target(
                locked.scope, branch_id=branch_id, department_id=department_id
            ):
                raise OrdersPermissionDenied
            if not validate_active_org_scope(workspace_id, branch_id, department_id):
                raise InvalidOrdersInput([("branch_id", "invalid")])

            now = self.clock()
            seq = _lock_order_sequence(workspace_id, now)
            snapshots = _load_and_validate_menu_items(
                workspace_id, parsed["items"], ws_currency, scope=locked.scope
            )
            totals = calculate_order_totals(parsed["items"], snapshots, ws_currency)
            order_number = _advance_order_sequence(seq, now)
            loaded = _persist_order_and_lines(
                workspace_id=workspace_id,
                order_number=order_number,
                source=source_channel,
                totals=totals,
                guest_name=parsed["guest_name"],
                guest_phone=parsed["guest_phone"],
                guest_email=parsed["guest_email"],
                notes=parsed["notes"],
                customer_id=customer_id,
                location_id=location_id,
                branch_id=branch_id,
                department_id=department_id,
                billing_record_id=parsed["billing_record_id"],
                now=now,
            )
            record_order_audit(
                workspace_id,
                locked.actor_id,
                action=ORDER_SUBMITTED,
                occurred_at=now,
                metadata=_order_audit_metadata(loaded, locked.actor_type),
                request_id=parsed_request_id,
            )
            record_order_event(
                workspace_id=workspace_id,
                event_type="order.submitted",
                order_id=loaded.pk,
                order_number=loaded.order_number,
                status=loaded.status,
                source=loaded.source,
                currency=loaded.currency,
                subtotal_minor=loaded.subtotal_minor,
                total_minor=loaded.total_minor,
                item_count=loaded.item_count,
                version=loaded.version,
                location_id=loaded.location_id,
                branch_id=loaded.branch_id,
                department_id=loaded.department_id,
                updated_at=now,
                request_id=parsed_request_id,
                actor_type=locked.actor_type,
                actor_id=locked.actor_id,
            )
            return 201, serialize_order(loaded)

        try:
            outcome = self.idempotency.run_atomic(
                idempotency_scope, idempotency_key, raw_payload, _action
            )
        except (
            DependencyUnavailable,
            WorkspaceUnavailable,
            OperationalError,
            InterfaceError,
        ) as error:
            self._handle_db_error(error)
        return (
            ResourceSnapshot(body=outcome.body, etag=format_etag(outcome.body["version"])),
            outcome.replayed,
        )

    def submit_public_order(
        self,
        slug: str,
        raw_payload: object,
        *,
        source: str,
        idempotency_key: str | None,
        request_id: str | UUID,
        session_token: str | None = None,
    ) -> tuple[dict, bool]:
        decision = self.public_admission.admit("write", source)
        if not decision.allowed:
            raise OrdersRateLimited(decision.retry_after)

        parsed = validate_public_order_payload(raw_payload)
        parsed_request_id = UUID(str(request_id))
        account_id = current_account_id(session_token) if parsed["account_recovery"] else None
        workspace_id = self._public_workspace_id(slug)
        caller_type = "public_account" if account_id is not None else "public_guest"
        caller_id = account_id or _public_guest_caller_id(workspace_id, source)
        idempotency_scope = IdempotencyScope(
            workspace_id=workspace_id,
            caller_type=caller_type,
            caller_id=caller_id,
            operation="orders.public.submit",
            method="POST",
            route=f"/v1/public/profiles/{slug}/orders",
        )
        issued_raw_token: list[str] = []

        def _action():
            # Account credential -> Workspace -> OrderSequence -> ordered MenuItem rows.
            if account_id is not None and locked_account_id(session_token) != account_id:
                raise AuthenticationRequired
            self._lock_public_workspace(slug, workspace_id)

            ws_currency = workspace_currency(workspace_id)
            now = self.clock()
            seq = _lock_order_sequence(workspace_id, now)
            snapshots = _load_and_validate_menu_items(workspace_id, parsed["items"], ws_currency)
            totals = calculate_order_totals(parsed["items"], snapshots, ws_currency)
            order_number = _advance_order_sequence(seq, now)

            raw_token = generate_public_status_token()
            token_digest = hash_public_status_token(raw_token)
            issued_raw_token.append(raw_token)

            loaded = _persist_order_and_lines(
                workspace_id=workspace_id,
                order_number=order_number,
                source="public",
                totals=totals,
                guest_name=parsed["guest_name"],
                guest_phone=parsed["guest_phone"],
                guest_email=parsed["guest_email"],
                notes=parsed["notes"],
                public_status_token_digest=token_digest,
                public_account_id=account_id,
                now=now,
            )
            record_order_audit(
                workspace_id,
                caller_id,
                action=ORDER_SUBMITTED,
                occurred_at=now,
                metadata=_order_audit_metadata(loaded, caller_type),
                request_id=parsed_request_id,
            )
            record_order_event(
                workspace_id=workspace_id,
                event_type="order.submitted",
                order_id=loaded.pk,
                order_number=loaded.order_number,
                status=loaded.status,
                source=loaded.source,
                currency=loaded.currency,
                subtotal_minor=loaded.subtotal_minor,
                total_minor=loaded.total_minor,
                item_count=loaded.item_count,
                version=loaded.version,
                location_id=loaded.location_id,
                branch_id=loaded.branch_id,
                department_id=loaded.department_id,
                updated_at=now,
                request_id=parsed_request_id,
                actor_type=caller_type,
                actor_id=caller_id,
            )
            # NEVER include raw public_status_token in IdempotencyRecord.response_body.
            return 201, serialize_public_order_submission(loaded)

        try:
            outcome = self.idempotency.run_atomic(
                idempotency_scope, idempotency_key, raw_payload, _action
            )
        except (
            DependencyUnavailable,
            WorkspaceUnavailable,
            OperationalError,
            InterfaceError,
        ) as error:
            self._handle_db_error(error)

        response_body = dict(outcome.body)
        if not outcome.replayed and issued_raw_token:
            response_body["public_status_token"] = issued_raw_token[0]
        elif account_id is not None:
            # An expired recovery window must leave the same-key order replay idempotent.
            try:
                recovered = self._rotate_public_status_credential(
                    slug,
                    workspace_id,
                    UUID(response_body["id"]),
                    session_token,
                    expected_account_id=account_id,
                )
            except OrdersNotFound:
                pass
            else:
                response_body.update(recovered)
        return response_body, outcome.replayed

    @staticmethod
    def _public_workspace_id(slug: str) -> UUID:
        workspace_id = published_profile_workspace_id(slug)
        if workspace_id is None:
            raise OrdersNotFound
        try:
            require_orders_access(workspace_id)
        except EntitlementRequired as error:
            raise OrdersNotFound from error
        return workspace_id

    def _lock_public_workspace(self, slug: str, workspace_id: UUID) -> None:
        if not lock_workspace(workspace_id) or self._public_workspace_id(slug) != workspace_id:
            raise OrdersNotFound

    def list_recoverable_public_orders(
        self,
        slug: str,
        *,
        session_token: str | None,
        source: str,
    ) -> dict:
        decision = self.public_admission.admit("read", source)
        if not decision.allowed:
            raise OrdersRateLimited(decision.retry_after)
        account_id = current_account_id(session_token)
        workspace_id = self._public_workspace_id(slug)
        try:
            rows = list(
                Order.objects.filter(
                    workspace_id=workspace_id,
                    source="public",
                    public_account_id=account_id,
                    submitted_at__gt=self.clock() - _ACCOUNT_RECOVERY_WINDOW,
                )
                .order_by("-submitted_at", "-id")
                .values("id", "order_number", "status")[:25]
            )
        except (OperationalError, InterfaceError, DatabaseError) as error:
            self._handle_db_error(error)
        return {"results": rows}

    def recover_public_order(
        self,
        slug: str,
        order_id: UUID,
        *,
        session_token: str | None,
        source: str,
    ) -> dict:
        decision = self.public_admission.admit("write", source)
        if not decision.allowed:
            raise OrdersRateLimited(decision.retry_after)
        account_id = current_account_id(session_token)
        workspace_id = self._public_workspace_id(slug)
        return self._rotate_public_status_credential(
            slug,
            workspace_id,
            order_id,
            session_token,
            expected_account_id=account_id,
        )

    def _rotate_public_status_credential(
        self,
        slug: str,
        workspace_id: UUID,
        order_id: UUID,
        session_token: str | None,
        *,
        expected_account_id: UUID,
    ) -> dict:
        try:
            with transaction.atomic():
                if locked_account_id(session_token) != expected_account_id:
                    raise AuthenticationRequired
                self._lock_public_workspace(slug, workspace_id)
                order = (
                    Order.objects.select_for_update()
                    .filter(
                        pk=order_id,
                        workspace_id=workspace_id,
                        source="public",
                        public_account_id=expected_account_id,
                        submitted_at__gt=self.clock() - _ACCOUNT_RECOVERY_WINDOW,
                    )
                    .prefetch_related("line_items")
                    .first()
                )
                if order is None:
                    raise OrdersNotFound
                raw_token = generate_public_status_token()
                order.public_status_token_digest = hash_public_status_token(raw_token)
                order.save(update_fields=["public_status_token_digest"])
                return {
                    **serialize_public_order_submission(order),
                    "public_status_token": raw_token,
                }
        except (OperationalError, InterfaceError, DatabaseError) as error:
            self._handle_db_error(error)

    def get_public_status(
        self,
        slug: str,
        order_id: UUID,
        raw_token: str | None,
        *,
        source: str,
    ) -> dict:
        decision = self.public_admission.admit("read", source)
        if not decision.allowed:
            raise OrdersRateLimited(decision.retry_after)
        try:
            return get_public_order_status(
                slug,
                order_id,
                raw_token,
                recovery_cutoff=self.clock() - _ACCOUNT_RECOVERY_WINDOW,
            )
        except (OperationalError, InterfaceError, DatabaseError) as error:
            self._handle_db_error(error)

    def transition_order(
        self,
        actor,
        workspace_id: UUID,
        order_id: UUID,
        action: str,
        *,
        expected_etag: str | None,
        idempotency_key: str | None,
        raw_payload: object,
        request_id: str | UUID,
    ) -> tuple[ResourceSnapshot, bool]:
        try:
            context = self.authority.authorize_orders(actor, workspace_id, write=True, lock=False)
        except (DependencyUnavailable, WorkspaceUnavailable) as error:
            raise OrdersUnavailable from error
        self._admit("write", context, workspace_id, actor.source)

        expected_version = _require_expected_version(expected_etag)
        cancellation_reason = validate_cancel_payload(raw_payload) if action == "cancel" else ""
        if action != "cancel" and raw_payload not in (None, {}):
            raise InvalidOrdersInput([("body", "invalid")])
        parsed_request_id = UUID(str(request_id))
        audit_action = _ACTION_AUDIT_ACTIONS[action]

        def _execute() -> tuple[int, dict]:
            locked = self.authority.authorize_orders(actor, workspace_id, write=True, lock=True)
            order = (
                visible_orders_queryset(workspace_id, locked.scope)
                .select_for_update()
                .filter(pk=order_id)
                .first()
            )
            if order is None:
                raise OrdersNotFound
            if order.version != expected_version:
                raise OrdersPreconditionFailed
            previous_status = order.status
            target_status, timestamp_field, event_type = next_order_status(previous_status, action)
            now = _monotonic(self.clock(), order.updated_at)
            order.status = target_status
            setattr(order, timestamp_field, now)
            update_fields = ["status", timestamp_field, "version", "updated_at"]
            if action == "cancel":
                order.cancellation_reason = cancellation_reason
                update_fields.append("cancellation_reason")
            order.version += 1
            order.updated_at = now
            order.save(update_fields=update_fields)

            record_order_audit(
                workspace_id,
                locked.actor_id,
                action=audit_action,
                occurred_at=now,
                metadata=_order_audit_metadata(
                    order, locked.actor_type, previous_status=previous_status
                ),
                request_id=parsed_request_id,
            )
            record_order_event(
                workspace_id=workspace_id,
                event_type=event_type,
                order_id=order.pk,
                order_number=order.order_number,
                status=order.status,
                previous_status=previous_status,
                source=order.source,
                currency=order.currency,
                subtotal_minor=order.subtotal_minor,
                total_minor=order.total_minor,
                item_count=order.item_count,
                version=order.version,
                location_id=order.location_id,
                branch_id=order.branch_id,
                department_id=order.department_id,
                updated_at=now,
                request_id=parsed_request_id,
                actor_type=locked.actor_type,
                actor_id=locked.actor_id,
            )
            loaded = Order.objects.prefetch_related("line_items").get(pk=order.pk)
            return 200, serialize_order(loaded)

        try:
            if idempotency_key is not None:
                idempotency_scope = IdempotencyScope(
                    workspace_id=workspace_id,
                    caller_type=context.actor_type,
                    caller_id=context.actor_id,
                    operation=f"orders.order.{action}",
                    method="POST",
                    route=f"/v1/orders/{order_id}/{action}",
                )
                fingerprint_payload = {
                    "order_id": str(order_id),
                    "expected_version": expected_version,
                    "reason": cancellation_reason,
                }
                outcome = self.idempotency.run_atomic(
                    idempotency_scope, idempotency_key, fingerprint_payload, _execute
                )
                return (
                    ResourceSnapshot(body=outcome.body, etag=format_etag(outcome.body["version"])),
                    outcome.replayed,
                )

            with transaction.atomic():
                _, body = _execute()
            return ResourceSnapshot(body=body, etag=format_etag(body["version"])), False
        except (
            DependencyUnavailable,
            WorkspaceUnavailable,
            OperationalError,
            InterfaceError,
        ) as error:
            self._handle_db_error(error)
