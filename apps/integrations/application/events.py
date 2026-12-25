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
