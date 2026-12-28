from contextlib import suppress
from datetime import UTC

from django.db import connection, transaction

from apps.integrations.models import Event, WebhookDelivery, WebhookEndpoint


def _default_enqueue(delivery_id: str):
    from apps.integrations.tasks import deliver_webhook_task

    with suppress(Exception):
        # The 30s outbox sweep recovers any missed broker publish.
        deliver_webhook_task.delay(delivery_id)


def record_event(
    *,
    workspace_id,
    event_type,
    occurred_at,
    request_id,
    actor_type,
    actor_id,
    data,
    version=1,
    enqueue=None,
):
    if not connection.in_atomic_block:
        raise RuntimeError("Event recording requires a transaction")
    event = Event.objects.create(
        workspace_id=workspace_id,
        type=event_type,
        version=version,
        occurred_at=occurred_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data=data,
    )
    endpoints = list(
        WebhookEndpoint.objects.filter(workspace_id=workspace_id, status="active").only(
            "id", "event_types"
        )
    )
    matching = [ep for ep in endpoints if event_type in (ep.event_types or [])]
    if matching:
        deliveries = [
            WebhookDelivery(
                workspace_id=workspace_id,
                event=event,
                endpoint_id=ep.id,
                status="pending",
                attempt_count=0,
                next_retry_at=occurred_at,
                created_at=occurred_at,
                updated_at=occurred_at,
            )
            for ep in matching
        ]
        WebhookDelivery.objects.bulk_create(deliveries)
        delivery_ids = [str(d.id) for d in deliveries]
        publisher = enqueue or _default_enqueue

        def _dispatch():
            for delivery_id in delivery_ids:
                publisher(delivery_id)

        transaction.on_commit(_dispatch)
    return event


def record_workspace_created(*, workspace_id, membership_id, updated_at, request_id):
    if not connection.in_atomic_block:
        raise RuntimeError("Event recording requires a transaction")
    timestamp = updated_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return record_event(
        workspace_id=workspace_id,
        event_type="workspace.created",
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type="member",
        actor_id=membership_id,
        data={"object": "workspace", "id": str(workspace_id), "updated_at": timestamp},
    )


def record_workspace_updated(
    *,
    workspace_id,
    membership_id=None,
    updated_at,
    request_id,
    defaults,
    actor_type="member",
    actor_id=None,
):
    if not connection.in_atomic_block:
        raise RuntimeError("Event recording requires a transaction")
    resolved_actor_id = actor_id if actor_id is not None else membership_id
    timestamp = updated_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return record_event(
        workspace_id=workspace_id,
        event_type="workspace.updated",
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=resolved_actor_id,
        data={
            "object": "workspace",
            "id": str(workspace_id),
            "default_locale": defaults["default_locale"],
            "currency": defaults["currency"],
            "time_zone": defaults["time_zone"],
            "updated_at": timestamp,
        },
    )


def _utc_iso(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def record_membership_invited(
    *,
    workspace_id,
    invitation_id,
    role,
    expires_at,
    updated_at,
    request_id,
    actor_type,
    actor_id,
    branch_id=None,
    department_id=None,
):
    return record_event(
        workspace_id=workspace_id,
        event_type="membership.invited",
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "staff_invitation",
            "id": str(invitation_id),
            "role": role,
            "status": "pending",
            "branch_id": str(branch_id) if branch_id else None,
            "department_id": str(department_id) if department_id else None,
            "expires_at": _utc_iso(expires_at),
            "updated_at": _utc_iso(updated_at),
        },
    )


def record_membership_invitation_revoked(
    *,
    workspace_id,
    invitation_id,
    role,
    revoked_at,
    updated_at,
    request_id,
    actor_type,
    actor_id,
):
    return record_event(
        workspace_id=workspace_id,
        event_type="membership.invitation_revoked",
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "staff_invitation",
            "id": str(invitation_id),
            "role": role,
            "status": "revoked",
            "previous_status": "pending",
            "revoked_at": _utc_iso(revoked_at),
            "updated_at": _utc_iso(updated_at),
        },
    )


def record_membership_accepted(
    *,
    workspace_id,
    membership_id,
    invitation_id,
    role,
    updated_at,
    request_id,
    branch_id=None,
    department_id=None,
):
    return record_event(
        workspace_id=workspace_id,
        event_type="membership.accepted",
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type="member",
        actor_id=membership_id,
        data={
            "object": "membership",
            "id": str(membership_id),
            "invitation_id": str(invitation_id),
            "role": role,
            "status": "active",
            "branch_id": str(branch_id) if branch_id else None,
            "department_id": str(department_id) if department_id else None,
            "updated_at": _utc_iso(updated_at),
        },
    )


def record_membership_revoked(
    *,
    workspace_id,
    membership_id,
    role,
    revoked_at,
    updated_at,
    request_id,
    actor_type,
    actor_id,
):
    return record_event(
        workspace_id=workspace_id,
        event_type="membership.revoked",
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "membership",
            "id": str(membership_id),
            "role": role,
            "status": "revoked",
            "previous_status": "active",
            "revoked_at": _utc_iso(revoked_at),
            "updated_at": _utc_iso(updated_at),
        },
    )


def record_membership_scope_updated(
    *,
    workspace_id,
    membership_id,
    role,
    previous_branch_id,
    previous_department_id,
    branch_id,
    department_id,
    updated_at,
    request_id,
    actor_type,
    actor_id,
):
    return record_event(
        workspace_id=workspace_id,
        event_type="membership.scope_updated",
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "membership",
            "id": str(membership_id),
            "role": role,
            "previous_branch_id": str(previous_branch_id) if previous_branch_id else None,
            "previous_department_id": (
                str(previous_department_id) if previous_department_id else None
            ),
            "branch_id": str(branch_id) if branch_id else None,
            "department_id": str(department_id) if department_id else None,
            "updated_at": _utc_iso(updated_at),
        },
    )


def record_branch_event(
    *,
    workspace_id,
    event_type,
    branch_id,
    code,
    status,
    version,
    updated_at,
    request_id,
    actor_type,
    actor_id,
):
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "branch",
            "id": str(branch_id),
            "code": code,
            "status": status,
            "version": version,
            "updated_at": _utc_iso(updated_at),
        },
    )


def record_department_event(
    *,
    workspace_id,
    event_type,
    department_id,
    branch_id,
    code,
    status,
    version,
    updated_at,
    request_id,
    actor_type,
    actor_id,
):
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "department",
            "id": str(department_id),
            "branch_id": str(branch_id),
            "code": code,
            "status": status,
            "version": version,
            "updated_at": _utc_iso(updated_at),
        },
    )


def record_resource_event(
    *,
    workspace_id,
    event_type,
    resource_id,
    location_id,
    resource_type,
    code,
    status,
    branch_id,
    department_id,
    updated_at,
    request_id,
    actor_type,
    actor_id,
    previous_status=None,
):
    data = {
        "object": "resource",
        "id": str(resource_id),
        "location_id": str(location_id),
        "resource_type": resource_type,
        "code": code,
        "status": status,
        "branch_id": str(branch_id) if branch_id else None,
        "department_id": str(department_id) if department_id else None,
        "updated_at": _utc_iso(updated_at),
    }
    if previous_status is not None:
        data["previous_status"] = previous_status
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data=data,
    )


def record_occurrence_event(
    *,
    workspace_id,
    event_type,
    occurrence_id,
    service_id,
    location_id,
    provider_id,
    code,
    time_zone,
    starts_at,
    ends_at,
    total_capacity,
    reserved_quantity,
    status,
    is_public,
    branch_id,
    department_id,
    updated_at,
    request_id,
    actor_type,
    actor_id,
    previous_status=None,
    previous_total_capacity=None,
):
    data = {
        "object": "occurrence",
        "id": str(occurrence_id),
        "service_id": str(service_id),
        "location_id": str(location_id),
        "provider_id": str(provider_id) if provider_id else None,
        "code": code,
        "time_zone": time_zone,
        "starts_at": _utc_iso(starts_at),
        "ends_at": _utc_iso(ends_at),
        "total_capacity": total_capacity,
        "reserved_quantity": reserved_quantity,
        "remaining_capacity": total_capacity - reserved_quantity,
        "status": status,
        "is_public": bool(is_public),
        "branch_id": str(branch_id) if branch_id else None,
        "department_id": str(department_id) if department_id else None,
        "updated_at": _utc_iso(updated_at),
    }
    if previous_status is not None:
        data["previous_status"] = previous_status
    if previous_total_capacity is not None:
        data["previous_total_capacity"] = previous_total_capacity
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data=data,
    )


def record_capacity_booking_event(
    *,
    workspace_id,
    event_type,
    capacity_booking_id,
    occurrence_id,
    service_id,
    location_id,
    customer_id,
    quantity,
    status,
    source,
    hold_expires_at,
    occurrence_total_capacity,
    occurrence_reserved_quantity,
    branch_id,
    department_id,
    updated_at,
    request_id,
    actor_type,
    actor_id,
    previous_status=None,
    confirmed_at=None,
    cancelled_at=None,
    expired_at=None,
):
    data = {
        "object": "capacity_booking",
        "id": str(capacity_booking_id),
        "occurrence_id": str(occurrence_id),
        "service_id": str(service_id),
        "location_id": str(location_id),
        "customer_id": str(customer_id),
        "quantity": quantity,
        "status": status,
        "source": source,
        "hold_expires_at": _utc_iso(hold_expires_at) if hold_expires_at is not None else None,
        "occurrence_total_capacity": occurrence_total_capacity,
        "occurrence_reserved_quantity": occurrence_reserved_quantity,
        "occurrence_remaining_capacity": occurrence_total_capacity - occurrence_reserved_quantity,
        "branch_id": str(branch_id) if branch_id else None,
        "department_id": str(department_id) if department_id else None,
        "updated_at": _utc_iso(updated_at),
    }
    if previous_status is not None:
        data["previous_status"] = previous_status
    if confirmed_at is not None:
        data["confirmed_at"] = _utc_iso(confirmed_at)
    if cancelled_at is not None:
        data["cancelled_at"] = _utc_iso(cancelled_at)
    if expired_at is not None:
        data["expired_at"] = _utc_iso(expired_at)
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data=data,
    )


def record_billing_record_event(
    *,
    workspace_id,
    event_type,
    billing_record_id,
    record_type,
    invoice_number,
    status,
    currency,
    total_minor,
    paid_minor,
    updated_at,
    request_id,
    actor_type,
    actor_id,
):
    if event_type not in {"billing_record.issued", "billing_record.voided"}:
        raise ValueError("Invalid billing record event type.")
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "billing_record",
            "id": str(billing_record_id),
            "record_type": record_type,
            "invoice_number": invoice_number,
            "status": status,
            "currency": currency,
            "total_minor": total_minor,
            "paid_minor": paid_minor,
            "updated_at": _utc_iso(updated_at),
        },
    )


def record_payment_event(
    *,
    workspace_id,
    event_type,
    payment_attempt_id,
    billing_record_id,
    provider,
    internal_reference,
    amount_minor,
    currency,
    status,
    updated_at,
    request_id,
    actor_type,
    actor_id,
    provider_tx_ref=None,
    reconciliation_status=None,
):
    if event_type not in {"payment.initiated", "payment.succeeded", "payment.failed"}:
        raise ValueError("Invalid payment event type.")
    data = {
        "object": "payment_attempt",
        "id": str(payment_attempt_id),
        "billing_record_id": str(billing_record_id),
        "provider": provider,
        "internal_reference": internal_reference,
        "amount_minor": amount_minor,
        "currency": currency,
        "status": status,
        "updated_at": _utc_iso(updated_at),
    }
    if provider_tx_ref is not None:
        data["provider_tx_ref"] = provider_tx_ref
    if reconciliation_status is not None:
        data["reconciliation_status"] = reconciliation_status
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data=data,
    )


def record_payment_refunded_event(
    *,
    workspace_id,
    refund_id,
    payment_attempt_id,
    billing_record_id,
    provider,
    internal_reference,
    provider_refund_ref,
    amount_minor,
    currency,
    reason_code,
    status,
    updated_at,
    request_id,
    actor_type,
    actor_id,
):
    return record_event(
        workspace_id=workspace_id,
        event_type="payment.refunded",
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "refund",
            "id": str(refund_id),
            "payment_attempt_id": str(payment_attempt_id),
            "billing_record_id": str(billing_record_id),
            "provider": provider,
            "internal_reference": internal_reference,
            "provider_refund_ref": provider_refund_ref,
            "amount_minor": amount_minor,
            "currency": currency,
            "reason_code": reason_code,
            "status": status,
            "updated_at": _utc_iso(updated_at),
        },
    )


_MENU_ITEM_EVENT_TYPES = frozenset(
    {
        "menu.item_created",
        "menu.item_updated",
        "menu.item_published",
        "menu.item_unpublished",
        "menu.item_archived",
    }
)
_ORDER_EVENT_TYPES = frozenset(
    {
        "order.submitted",
        "order.confirmed",
        "order.preparing",
        "order.ready",
        "order.completed",
        "order.cancelled",
    }
)


def record_menu_item_event(
    *,
    workspace_id,
    event_type,
    menu_item_id,
    status,
    is_available,
    price_minor,
    currency,
    version,
    updated_at,
    request_id,
    actor_type,
    actor_id,
    location_id=None,
    branch_id=None,
    department_id=None,
    previous_status=None,
):
    if event_type not in _MENU_ITEM_EVENT_TYPES:
        raise ValueError("Invalid menu item event type.")
    data = {
        "object": "menu_item",
        "id": str(menu_item_id),
        "status": status,
        "is_available": bool(is_available),
        "price_minor": price_minor,
        "currency": currency,
        "version": version,
        "location_id": str(location_id) if location_id else None,
        "branch_id": str(branch_id) if branch_id else None,
        "department_id": str(department_id) if department_id else None,
        "updated_at": _utc_iso(updated_at),
    }
    if previous_status is not None:
        data["previous_status"] = previous_status
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data=data,
    )


def record_order_event(
    *,
    workspace_id,
    event_type,
    order_id,
    order_number,
    status,
    source,
    currency,
    subtotal_minor,
    total_minor,
    item_count,
    version,
    updated_at,
    request_id,
    actor_type,
    actor_id,
    location_id=None,
    branch_id=None,
    department_id=None,
    previous_status=None,
):
    if event_type not in _ORDER_EVENT_TYPES:
        raise ValueError("Invalid order event type.")
    data = {
        "object": "order",
        "id": str(order_id),
        "order_number": order_number,
        "status": status,
        "source": source,
        "currency": currency,
        "subtotal_minor": subtotal_minor,
        "total_minor": total_minor,
        "item_count": item_count,
        "version": version,
        "location_id": str(location_id) if location_id else None,
        "branch_id": str(branch_id) if branch_id else None,
        "department_id": str(department_id) if department_id else None,
        "updated_at": _utc_iso(updated_at),
    }
    if previous_status is not None:
        data["previous_status"] = previous_status
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data=data,
    )


_LEGAL_CASE_EVENT_TYPES = frozenset(
    {
        "case.created",
        "case.updated",
        "case.status_changed",
        "case.archived",
        "case_party.added",
        "case_party.updated",
        "case_party.removed",
    }
)
_LEGAL_DOCUMENT_EVENT_TYPES = frozenset(
    {
        "case_document.uploaded",
        "case_document.updated",
        "case_document.archived",
        "case_document.access_granted",
        "case_document.access_revoked",
    }
)
_LEGAL_TASK_EVENT_TYPES = frozenset(
    {
        "case_task.created",
        "case_task.updated",
        "case_task.completed",
        "case_task.cancelled",
    }
)


def record_legal_case_event(
    *,
    workspace_id,
    event_type,
    case_id,
    status,
    version,
    updated_at,
    request_id,
    actor_type,
    actor_id,
    party_id=None,
    party_role=None,
    branch_id=None,
    department_id=None,
    lead_account_id=None,
    previous_status=None,
):
    if event_type not in _LEGAL_CASE_EVENT_TYPES:
        raise ValueError("Invalid legal case event type.")
    data = {
        "object": "case_party" if party_id is not None else "case",
        "id": str(case_id),
        "status": status,
        "version": version,
        "branch_id": str(branch_id) if branch_id else None,
        "department_id": str(department_id) if department_id else None,
        "lead_account_id": str(lead_account_id) if lead_account_id else None,
        "updated_at": _utc_iso(updated_at),
    }
    if party_id is not None:
        data["party_id"] = str(party_id)
    if party_role is not None:
        data["party_role"] = party_role
    if previous_status is not None:
        data["previous_status"] = previous_status
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data=data,
    )


def record_legal_document_event(
    *,
    workspace_id,
    event_type,
    document_id,
    case_id,
    visibility,
    status,
    version,
    updated_at,
    request_id,
    actor_type,
    actor_id,
    target_account_id=None,
    permission=None,
    branch_id=None,
    department_id=None,
    previous_status=None,
):
    if event_type not in _LEGAL_DOCUMENT_EVENT_TYPES:
        raise ValueError("Invalid legal document event type.")
    data = {
        "object": "case_document",
        "id": str(document_id),
        "case_id": str(case_id),
        "visibility": visibility,
        "status": status,
        "version": version,
        "branch_id": str(branch_id) if branch_id else None,
        "department_id": str(department_id) if department_id else None,
        "updated_at": _utc_iso(updated_at),
    }
    if target_account_id is not None:
        data["target_account_id"] = str(target_account_id)
    if permission is not None:
        data["permission"] = permission
    if previous_status is not None:
        data["previous_status"] = previous_status
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data=data,
    )


def record_legal_task_event(
    *,
    workspace_id,
    event_type,
    task_id,
    case_id,
    status,
    priority,
    version,
    updated_at,
    request_id,
    actor_type,
    actor_id,
    assignee_account_id=None,
    due_at=None,
    branch_id=None,
    department_id=None,
    previous_status=None,
):
    if event_type not in _LEGAL_TASK_EVENT_TYPES:
        raise ValueError("Invalid legal task event type.")
    data = {
        "object": "case_task",
        "id": str(task_id),
        "case_id": str(case_id),
        "status": status,
        "priority": priority,
        "version": version,
        "assignee_account_id": str(assignee_account_id) if assignee_account_id else None,
        "due_at": _utc_iso(due_at) if due_at is not None else None,
        "branch_id": str(branch_id) if branch_id else None,
        "department_id": str(department_id) if department_id else None,
        "updated_at": _utc_iso(updated_at),
    }
    if previous_status is not None:
        data["previous_status"] = previous_status
    return record_event(
        workspace_id=workspace_id,
        event_type=event_type,
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data=data,
    )
