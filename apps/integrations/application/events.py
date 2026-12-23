from datetime import UTC

from django.db import connection

from apps.integrations.models import Event


def record_workspace_created(*, workspace_id, membership_id, updated_at, request_id):
    if not connection.in_atomic_block:
        raise RuntimeError("Event recording requires a transaction")
    timestamp = updated_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return Event.objects.create(
        workspace_id=workspace_id,
        type="workspace.created",
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type="member",
        actor_id=membership_id,
        data={"object": "workspace", "id": str(workspace_id), "updated_at": timestamp},
    )


def record_workspace_updated(*, workspace_id, membership_id, updated_at, request_id, defaults):
    if not connection.in_atomic_block:
        raise RuntimeError("Event recording requires a transaction")
    timestamp = updated_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
    return Event.objects.create(
        workspace_id=workspace_id,
        type="workspace.updated",
        version=1,
        occurred_at=updated_at,
        request_id=request_id,
        actor_type="member",
        actor_id=membership_id,
        data={
            "object": "workspace",
            "id": str(workspace_id),
            "default_locale": defaults["default_locale"],
            "currency": defaults["currency"],
            "time_zone": defaults["time_zone"],
            "updated_at": timestamp,
        },
    )
