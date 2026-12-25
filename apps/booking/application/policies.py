import re

from django.db import transaction
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.domain.policies import (
    BUFFER_FIELDS,
    POLICY_DEFAULTS,
    validate_buffer_override,
    validate_policy,
)
from apps.booking.models import AppointmentBuffer, BookingPolicy
from apps.catalog.application.appointment_offerings import is_active_appointment_service
from apps.integrations.application.events import record_event
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING
from apps.workspaces.domain.permissions import READ_BOOKING_POLICY, WRITE_BOOKING_POLICY


class PolicyPreconditionRequired(Exception):
    pass


class StalePolicy(Exception):
    pass


class PolicyValidation(Exception):
    pass


def _require_version(header, version):
    if header is None:
        raise PolicyPreconditionRequired
    if not re.fullmatch(r'"v(?:0|[1-9][0-9]*)"', header):
        raise PolicyValidation("if_match")
    if header != f'"v{version}"':
        raise StalePolicy


def workspace_booking_policy(workspace_id):
    """Read policy values for an already authorized booking operation."""
    row = (
        BookingPolicy.objects.filter(workspace_id=workspace_id)
        .values(*POLICY_DEFAULTS, "version")
        .first()
    )
    return row or {**POLICY_DEFAULTS, "version": 0}


def _service_buffer(workspace_id, service_id, policy):
    if not is_active_appointment_service(workspace_id, service_id):
        raise BookingNotFound
    row = (
        AppointmentBuffer.objects.filter(workspace_id=workspace_id, service_id=service_id)
        .values(*BUFFER_FIELDS, "version")
        .first()
    )
    override = row or {**dict.fromkeys(BUFFER_FIELDS), "version": 0}
    return {
        "service_id": str(service_id),
        **override,
        **{
            f"effective_{field}": override[field] if override[field] is not None else policy[field]
            for field in BUFFER_FIELDS
        },
    }


def appointment_buffer(workspace_id, service_id):
    """Return service overrides resolved against the current workspace defaults."""
    return _service_buffer(workspace_id, service_id, workspace_booking_policy(workspace_id))


def _snapshot(workspace_id, service_id):
    return (
        workspace_booking_policy(workspace_id)
        if service_id is None
        else appointment_buffer(workspace_id, service_id)
    )


class PolicyService:
    def __init__(self, authority, locks):
        self.authority = authority
        self.locks = locks

    @map_booking_dependencies()
    def read(self, actor, workspace_id, service_id=None):
        self.authority.authorize(actor, workspace_id, READ_BOOKING_POLICY)
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        return _snapshot(workspace_id, service_id)

    @map_booking_dependencies()
    def replace(self, actor, workspace_id, service_id, payload, etag, request_id):
        self.authority.authorize(actor, workspace_id, WRITE_BOOKING_POLICY, write=True)
        with transaction.atomic(durable=True):
            self.locks.set_timeout()
            actor_type, actor_id = self.authority.authorize(
                actor, workspace_id, WRITE_BOOKING_POLICY, write=True, lock=True
            )
            require_module_access(workspace_id, APPOINTMENT_BOOKING)
            previous = _snapshot(workspace_id, service_id)
            _require_version(etag, previous["version"])
            try:
                if service_id is None:
                    validate_policy(payload)
                else:
                    validate_buffer_override(payload)
            except ValueError as error:
                raise PolicyValidation(str(error)) from error
            if all(previous[key] == value for key, value in payload.items()):
                return previous
            now = timezone.now()
            defaults = {**payload, "updated_at": now, "version": previous["version"] + 1}
            if service_id is None:
                resource = "booking_policy"
                row, _ = BookingPolicy.objects.update_or_create(
                    workspace_id=workspace_id, defaults=defaults
                )
                data = {}
            else:
                resource = "appointment_buffer"
                row, _ = AppointmentBuffer.objects.update_or_create(
                    workspace_id=workspace_id, service_id=service_id, defaults=defaults
                )
                data = {"service_id": str(service_id)}
            record_event(
                workspace_id=workspace_id,
                event_type=f"{resource}.updated",
                occurred_at=now,
                request_id=request_id,
                actor_type=actor_type,
                actor_id=actor_id,
                data={
                    "object": resource,
                    "id": str(row.id),
                    "version": row.version,
                    "updated_at": now.isoformat().replace("+00:00", "Z"),
                    **data,
                },
            )
            return _snapshot(workspace_id, service_id)
