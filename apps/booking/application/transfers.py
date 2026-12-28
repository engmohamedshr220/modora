"""Atomic, scoped transfers of appointment occupancy."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.application.availability import validate_booking_resources
from apps.booking.application.decisions import InvalidAppointmentTransition
from apps.booking.application.notifications import enqueue_appointment_notification
from apps.booking.application.reservations import (
    _utc_timestamp,
    appointment_snapshot,
    reservation_slot,
)
from apps.booking.domain.org_coordination import can_transfer_status, validate_transfer_body
from apps.booking.domain.rescheduling import rescheduled_approval_deadline
from apps.booking.models import Appointment, AppointmentResource
from apps.catalog.application.appointment_offerings import get_appointment_offering
from apps.catalog.application.locations import get_active_location_info
from apps.catalog.application.providers import shared_provider_context
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import IdempotencyOutcome, IdempotencyScope
from apps.workspaces.application.audit import record_org_coordination_audit
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import scope_allows_target
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING, RESOURCE_MANAGEMENT
from apps.workspaces.domain.permissions import WRITE_APPOINTMENTS


class TransferValidation(Exception):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("validation_error")


class TransferService:
    def __init__(self, authority, locks, idempotency):
        self.authority = authority
        self.locks = locks
        self.idempotency = idempotency

    @map_booking_dependencies()
    def transfer(
        self, actor, workspace_id, appointment_id, values, request_id, *, idempotency_key=None
    ):
        values, errors = validate_transfer_body(values)
        if errors:
            raise TransferValidation(errors)
        self.authority.authorize(actor, workspace_id, WRITE_APPOINTMENTS, write=True)
        with transaction.atomic():
            self.locks.set_timeout()
            actor_type, actor_id, auth_scope = self.authority.authorize_scoped(
                actor, workspace_id, WRITE_APPOINTMENTS, write=True, lock=True
            )
            require_module_access(workspace_id, APPOINTMENT_BOOKING)
            resources = values["resource_ids"]
            if resources:
                require_module_access(workspace_id, RESOURCE_MANAGEMENT)

            def apply():
                appointment = (
                    Appointment.objects.select_related("location")
                    .select_for_update(of=("self",))
                    .filter(workspace_id=workspace_id, pk=appointment_id)
                    .first()
                )
                if appointment is None or not scope_allows_target(
                    auth_scope,
                    branch_id=appointment.location.branch_id,
                    department_id=appointment.location.department_id,
                ):
                    raise BookingNotFound
                now = timezone.now()
                if not can_transfer_status(
                    appointment.status, appointment.approval_expires_at, now
                ):
                    raise InvalidAppointmentTransition
                offering = get_appointment_offering(
                    workspace_id,
                    appointment.service_id,
                    values["provider_id"],
                    values["location_id"],
                    scope=auth_scope,
                )
                if offering is None:
                    raise BookingNotFound
                validate_booking_resources(
                    workspace_id, offering.location_id, resources, auth_scope=auth_scope
                )
                accounts = set()
                for provider_id in (appointment.provider_id, offering.provider_id):
                    linked, _ = shared_provider_context(workspace_id, provider_id)
                    if linked:
                        accounts.add(linked)
                for linked in sorted(accounts, key=str):
                    self.locks.lock_shared_provider(linked)
                now = timezone.now()
                if not can_transfer_status(
                    appointment.status, appointment.approval_expires_at, now
                ):
                    raise InvalidAppointmentTransition
                slot = reservation_slot(
                    workspace_id,
                    offering,
                    values["starts_at"],
                    now,
                    exclude_appointment_id=appointment.pk,
                    resource_ids=resources,
                )
                previous_provider = appointment.provider_id
                previous_location = appointment.location_id
                previous_resources = list(
                    appointment.resource_links.values_list("resource_id", flat=True)
                )
                appointment.provider_id = offering.provider_id
                appointment.location_id = offering.location_id
                appointment.starts_at, appointment.ends_at = slot.start, slot.end
                appointment.occupied_start, appointment.occupied_end = (
                    slot.occupied_start,
                    slot.occupied_end,
                )
                appointment.time_zone = offering.time_zone
                appointment.approval_expires_at = rescheduled_approval_deadline(
                    appointment.status, appointment.approval_expires_at, slot.start
                )
                appointment.version += 1
                appointment.updated_at = max(
                    now, appointment.updated_at + timedelta(microseconds=1)
                )
                appointment.save(
                    update_fields=[
                        "provider",
                        "location",
                        "starts_at",
                        "ends_at",
                        "occupied_start",
                        "occupied_end",
                        "time_zone",
                        "approval_expires_at",
                        "version",
                        "updated_at",
                    ]
                )
                AppointmentResource.objects.filter(
                    workspace_id=workspace_id, appointment=appointment
                ).delete()
                AppointmentResource.objects.bulk_create(
                    [
                        AppointmentResource(
                            workspace_id=workspace_id, appointment=appointment, resource_id=rid
                        )
                        for rid in resources
                    ]
                )
                snapshot = appointment_snapshot(appointment, resource_ids=resources)
                snapshot["occupied_start"] = _utc_timestamp(appointment.occupied_start)
                snapshot["occupied_end"] = _utc_timestamp(appointment.occupied_end)
                event = {
                    "object": "appointment",
                    "id": str(appointment.pk),
                    "provider_id": str(appointment.provider_id),
                    "previous_provider_id": str(previous_provider),
                    "location_id": str(appointment.location_id),
                    "previous_location_id": str(previous_location),
                    "service_id": str(appointment.service_id),
                    "starts_at": snapshot["starts_at"],
                    "ends_at": snapshot["ends_at"],
                    "resource_ids": snapshot["resource_ids"],
                    "previous_resource_ids": sorted(str(v) for v in previous_resources),
                    "status": appointment.status,
                    "updated_at": snapshot["updated_at"],
                }
                record_event(
                    workspace_id=workspace_id,
                    event_type="appointment.transferred",
                    occurred_at=appointment.updated_at,
                    request_id=request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    data=event,
                )
                record_org_coordination_audit(
                    workspace_id,
                    actor_id,
                    action="appointment.transferred",
                    occurred_at=appointment.updated_at,
                    request_id=request_id,
                    metadata=event,
                )
                enqueue_appointment_notification(appointment, "rescheduled")
                return 200, snapshot

            if idempotency_key is None:
                status, body = apply()
                return IdempotencyOutcome(status=status, body=body, replayed=False)
            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=actor_type,
                caller_id=actor_id,
                operation="appointment.transfer",
                method="POST",
                route=f"/v1/appointments/{appointment_id}/transfer",
            )
            payload = {
                "provider_id": str(values["provider_id"]),
                "location_id": str(values["location_id"]),
                "starts_at": _utc_timestamp(values["starts_at"]),
                "resource_ids": [str(rid) for rid in resources],
            }
            outcome = self.idempotency.run_atomic(scope, idempotency_key, payload, apply)
            if outcome.replayed:
                current = (
                    Appointment.objects.select_related("location")
                    .filter(workspace_id=workspace_id, pk=appointment_id)
                    .first()
                )
                historical = get_active_location_info(workspace_id, outcome.body["location_id"])
                if (
                    current is None
                    or historical is None
                    or not scope_allows_target(
                        auth_scope,
                        branch_id=current.location.branch_id,
                        department_id=current.location.department_id,
                    )
                    or not scope_allows_target(
                        auth_scope,
                        branch_id=historical.branch_id,
                        department_id=historical.department_id,
                    )
                ):
                    raise BookingNotFound
                validate_booking_resources(
                    workspace_id, historical.id, resources, auth_scope=auth_scope
                )
            return outcome
