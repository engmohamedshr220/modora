from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.application.availability import (
    available_slot_for_start,
    validate_booking_resources,
)
from apps.booking.application.notifications import enqueue_appointment_notification
from apps.booking.domain.availability import slot_on_local_grid
from apps.booking.models import Appointment, AppointmentResource
from apps.catalog.application.appointment_offerings import get_appointment_offering
from apps.catalog.application.providers import shared_provider_context
from apps.customers.application.appointment_customers import is_active_appointment_customer
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import IdempotencyScope
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import scope_allows_target
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING, RESOURCE_MANAGEMENT
from apps.workspaces.domain.permissions import READ_APPOINTMENTS, WRITE_APPOINTMENTS


@dataclass(frozen=True)
class ReservationCommand:
    service_id: UUID
    provider_id: UUID
    location_id: UUID
    customer_id: UUID
    starts_at: datetime
    resource_ids: tuple[UUID, ...] = ()


class BookingConflict(Exception):
    pass


class InvalidReservationStart(Exception):
    pass


def normalized_reservation_start(starts_at):
    if starts_at.utcoffset() is None:
        raise InvalidReservationStart
    try:
        return starts_at.astimezone(UTC)
    except OverflowError as error:
        raise InvalidReservationStart from error


def _utc_timestamp(instant):
    return instant.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _appointment_resource_ids(appointment, resource_ids=None) -> list[str]:
    if resource_ids is not None:
        return sorted(str(uid) for uid in resource_ids)
    prefetched = getattr(appointment, "_prefetched_objects_cache", None)
    if prefetched is not None and "resource_links" in prefetched:
        return sorted(str(link.resource_id) for link in prefetched["resource_links"])
    return sorted(
        str(uid) for uid in appointment.resource_links.values_list("resource_id", flat=True)
    )


def appointment_snapshot(appointment, *, resource_ids=None):
    return {
        "id": str(appointment.pk),
        "service_id": str(appointment.service_id),
        "provider_id": str(appointment.provider_id),
        "location_id": str(appointment.location_id),
        "customer_id": str(appointment.customer_id) if appointment.customer_id else None,
        "resource_ids": _appointment_resource_ids(appointment, resource_ids),
        "starts_at": _utc_timestamp(appointment.starts_at),
        "ends_at": _utc_timestamp(appointment.ends_at),
        "time_zone": appointment.time_zone,
        "status": appointment.status,
        "approval_expires_at": (
            _utc_timestamp(appointment.approval_expires_at)
            if appointment.approval_expires_at
            else None
        ),
        "source": appointment.source,
        "version": appointment.version,
        "created_at": _utc_timestamp(appointment.created_at),
        "updated_at": _utc_timestamp(appointment.updated_at),
    }


def reservation_slot(
    workspace_id, offering, starts_at, now, *, exclude_appointment_id=None, resource_ids=()
):
    zone = ZoneInfo(offering.time_zone)
    try:
        year = starts_at.astimezone(zone).year
        valid_grid = slot_on_local_grid(starts_at, zone)
    except OverflowError as error:
        raise InvalidReservationStart from error
    if starts_at <= now or not 2 <= year <= 9998 or not valid_grid:
        raise InvalidReservationStart
    slot = available_slot_for_start(
        workspace_id,
        offering,
        starts_at,
        zone,
        now,
        exclude_appointment_id=exclude_appointment_id,
        resource_ids=resource_ids,
    )
    if slot is None:
        raise BookingConflict

    return slot


def _reserve_confirmed(
    workspace_id,
    command,
    starts_at,
    request_id,
    actor_type,
    actor_id,
    *,
    scope=None,
    locks=None,
):
    offering = get_appointment_offering(
        workspace_id,
        command.service_id,
        command.provider_id,
        command.location_id,
        scope=scope,
    )
    if offering is None or not is_active_appointment_customer(workspace_id, command.customer_id):
        raise BookingNotFound
    if command.resource_ids:
        validate_booking_resources(
            workspace_id,
            offering.location_id,
            command.resource_ids,
            auth_scope=scope,
        )
    if locks is not None:
        linked_account_id, _ = shared_provider_context(workspace_id, offering.provider_id)
        if linked_account_id is not None:
            locks.lock_shared_provider(linked_account_id)
    now = timezone.now()
    slot = reservation_slot(
        workspace_id, offering, starts_at, now, resource_ids=command.resource_ids
    )
    appointment = Appointment.objects.create(
        workspace_id=workspace_id,
        service_id=offering.service_id,
        provider_id=offering.provider_id,
        location_id=offering.location_id,
        customer_id=command.customer_id,
        starts_at=slot.start,
        ends_at=slot.end,
        occupied_start=slot.occupied_start,
        occupied_end=slot.occupied_end,
        status=Appointment.Status.CONFIRMED,
        time_zone=offering.time_zone,
        source=Appointment.Source.DASHBOARD if actor_type == "member" else Appointment.Source.API,
        created_at=now,
        updated_at=now,
    )
    if command.resource_ids:
        AppointmentResource.objects.bulk_create(
            [
                AppointmentResource(
                    workspace_id=workspace_id,
                    appointment=appointment,
                    resource_id=rid,
                )
                for rid in command.resource_ids
            ]
        )
    record_appointment_created(
        appointment, request_id, actor_type, actor_id, resource_ids=command.resource_ids
    )
    enqueue_appointment_notification(appointment, "created_confirmed")
    return 201, appointment_snapshot(appointment, resource_ids=command.resource_ids)


def record_appointment_created(appointment, request_id, actor_type, actor_id, *, resource_ids=None):
    snapshot = appointment_snapshot(appointment, resource_ids=resource_ids)
    record_event(
        workspace_id=appointment.workspace_id,
        event_type="appointment.created",
        occurred_at=appointment.created_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "appointment",
            **{
                key: snapshot[key]
                for key in (
                    "id",
                    "service_id",
                    "provider_id",
                    "location_id",
                    "resource_ids",
                    "starts_at",
                    "ends_at",
                    "status",
                    "version",
                )
            },
        },
    )


class ReservationService:
    def __init__(self, authority, locks, idempotency):
        self.authority = authority
        self.locks = locks
        self.idempotency = idempotency

    @map_booking_dependencies()
    def create(self, actor, workspace_id, command, request_id, key):
        self.authority.authorize(actor, workspace_id, WRITE_APPOINTMENTS, write=True)
        starts_at = normalized_reservation_start(command.starts_at)
        payload = {
            "service_id": str(command.service_id),
            "provider_id": str(command.provider_id),
            "location_id": str(command.location_id),
            "customer_id": str(command.customer_id),
            "starts_at": _utc_timestamp(starts_at),
        }
        if command.resource_ids:
            payload["resource_ids"] = [str(uid) for uid in command.resource_ids]
        with transaction.atomic():
            self.locks.set_timeout()
            actor_type, actor_id, auth_scope = self.authority.authorize_scoped(
                actor, workspace_id, WRITE_APPOINTMENTS, write=True, lock=True
            )
            require_module_access(workspace_id, APPOINTMENT_BOOKING)
            if command.resource_ids:
                require_module_access(workspace_id, RESOURCE_MANAGEMENT)
            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=actor_type,
                caller_id=actor_id,
                operation="appointment.reserve",
                method="POST",
                route="/v1/appointments",
            )
            return self.idempotency.run_atomic(
                scope,
                key,
                payload,
                lambda: _reserve_confirmed(
                    workspace_id,
                    command,
                    starts_at,
                    request_id,
                    actor_type,
                    actor_id,
                    scope=auth_scope,
                    locks=self.locks,
                ),
            )

    @map_booking_dependencies()
    def detail(self, actor, workspace_id, appointment_id):
        _, _, auth_scope = self.authority.authorize_scoped(actor, workspace_id, READ_APPOINTMENTS)
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        appointment = (
            Appointment.objects.select_related("location")
            .prefetch_related("resource_links")
            .filter(workspace_id=workspace_id, pk=appointment_id)
            .first()
        )
        if appointment is None or not scope_allows_target(
            auth_scope,
            branch_id=appointment.location.branch_id,
            department_id=appointment.location.department_id,
        ):
            raise BookingNotFound
        return appointment_snapshot(appointment)
