from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import Q
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.application.policies import appointment_buffer
from apps.booking.domain.availability import (
    MAX_OCCUPIED_SPAN,
    available_slots,
    candidate_slot,
    candidate_slots,
)
from apps.booking.domain.resources import (
    merge_occupied_intervals,
    parse_resource_ids_query,
    validate_resource_id_list,
)
from apps.booking.models import Appointment
from apps.catalog.application.appointment_offerings import (
    get_appointment_offering,
    list_appointment_offerings,
)
from apps.catalog.application.providers import shared_provider_context
from apps.catalog.application.resources import get_active_resources_for_booking
from apps.catalog.application.schedule_exceptions import effective_provider_schedule_days
from apps.catalog.application.schedules import ScheduleNotFound
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import WORKSPACE_WIDE_SCOPE, scope_allows_target
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING, RESOURCE_MANAGEMENT
from apps.workspaces.domain.permissions import READ_APPOINTMENTS

__all__ = [
    "AvailabilityQuery",
    "AvailabilityService",
    "InvalidOfferingCursor",
    "appointment_slots",
    "availability_snapshot",
    "available_slot_for_start",
    "occupied_appointment_intervals",
    "occupied_resource_intervals",
    "parse_resource_ids_query",
    "validate_booking_resources",
    "validate_resource_id_list",
]


@dataclass(frozen=True)
class AvailabilityQuery:
    service_id: UUID
    provider_id: UUID
    location_id: UUID
    local_date: date
    resource_ids: tuple[UUID, ...] = ()


def validate_booking_resources(
    workspace_id,
    location_id,
    resource_ids,
    *,
    auth_scope=WORKSPACE_WIDE_SCOPE,
    missing_error=BookingNotFound,
):
    if not resource_ids:
        return ()
    resources = get_active_resources_for_booking(workspace_id, location_id, resource_ids)
    if len(resources) != len(resource_ids):
        raise missing_error
    for res in resources:
        if not scope_allows_target(
            auth_scope, branch_id=res.branch_id, department_id=res.department_id
        ):
            raise missing_error
    return resources


def occupied_resource_intervals(
    workspace_id, resource_ids, start, end, now, *, exclude_appointment_id=None
):
    """Stream intersecting occupied intervals for any requested exclusive resource."""
    if not resource_ids:
        return iter(())
    base_filter = Q(
        Q(status__in=(Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN))
        | Q(status=Appointment.Status.REQUESTED, approval_expires_at__gt=now),
        occupied_start__gt=start - MAX_OCCUPIED_SPAN,
        occupied_start__lt=end,
        occupied_end__gt=start,
    )
    queryset = Appointment.objects.filter(
        base_filter,
        workspace_id=workspace_id,
        resource_links__resource_id__in=resource_ids,
    ).distinct()
    if exclude_appointment_id is not None:
        queryset = queryset.exclude(pk=exclude_appointment_id)
    return (
        queryset.order_by("occupied_start", "occupied_end")
        .values_list("occupied_start", "occupied_end")
        .iterator(chunk_size=128)
    )


class InvalidOfferingCursor(Exception):
    pass


def occupied_appointment_intervals(
    workspace_id, provider_id, start, end, now, *, exclude_appointment_id=None
):
    """Stream intersecting occupied intervals in start order across shared provider links."""
    _, shared_ids = shared_provider_context(workspace_id, provider_id)
    base_filter = Q(
        Q(status__in=(Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN))
        | Q(status=Appointment.Status.REQUESTED, approval_expires_at__gt=now),
        occupied_start__gt=start - MAX_OCCUPIED_SPAN,
        occupied_start__lt=end,
        occupied_end__gt=start,
    )
    if len(shared_ids) > 1:
        queryset = Appointment.objects.filter(base_filter, provider_id__in=shared_ids)
    else:
        queryset = Appointment.objects.filter(
            base_filter, workspace_id=workspace_id, provider_id=provider_id
        )
    if exclude_appointment_id is not None:
        queryset = queryset.exclude(pk=exclude_appointment_id)
    return (
        queryset.order_by("occupied_start")
        .values_list("occupied_start", "occupied_end")
        .iterator(chunk_size=128)
    )


def appointment_slots(workspace_id, offering, local_date, now, *, resource_ids=()):
    """Read advisory slots for an already-authorized appointment assignment."""
    zone = ZoneInfo(offering.time_zone)
    if local_date < now.astimezone(zone).date():
        return ()
    buffer = appointment_buffer(workspace_id, offering.service_id)
    candidates = candidate_slots(
        local_date,
        zone,
        offering.duration_minutes,
        buffer["effective_buffer_before_minutes"],
        buffer["effective_buffer_after_minutes"],
        now,
    )
    return tuple(
        _available_candidates(
            workspace_id,
            offering,
            local_date,
            zone,
            candidates,
            now,
            resource_ids=resource_ids,
        )
    )


def available_slot_for_start(
    workspace_id,
    offering,
    starts_at,
    zone,
    now,
    *,
    exclude_appointment_id=None,
    resource_ids=(),
):
    """Check one grid instant for a caller already holding the workspace lock."""
    buffer = appointment_buffer(workspace_id, offering.service_id)
    candidate = candidate_slot(
        starts_at,
        offering.duration_minutes,
        buffer["effective_buffer_before_minutes"],
        buffer["effective_buffer_after_minutes"],
    )
    candidates = _available_candidates(
        workspace_id,
        offering,
        starts_at.astimezone(zone).date(),
        zone,
        (candidate,),
        now,
        exclude_appointment_id=exclude_appointment_id,
        resource_ids=resource_ids,
    )
    try:
        return next(candidates, None)
    finally:
        candidates.close()


def _available_candidates(
    workspace_id,
    offering,
    local_date,
    zone,
    candidates,
    now,
    *,
    exclude_appointment_id=None,
    resource_ids=(),
):
    if not candidates:
        return
    start, end = candidates[0].occupied_start, candidates[-1].occupied_end
    try:
        working_days = effective_provider_schedule_days(
            workspace_id,
            offering.provider_id,
            offering.location_id,
            local_date - timedelta(days=2),
            local_date + timedelta(days=3),
        )
    except ScheduleNotFound as error:
        raise BookingNotFound from error
    provider_occupied = occupied_appointment_intervals(
        workspace_id,
        offering.provider_id,
        start,
        end,
        now,
        exclude_appointment_id=exclude_appointment_id,
    )
    resource_occupied = (
        occupied_resource_intervals(
            workspace_id,
            resource_ids,
            start,
            end,
            now,
            exclude_appointment_id=exclude_appointment_id,
        )
        if resource_ids
        else None
    )
    try:
        occupied = (
            merge_occupied_intervals(provider_occupied, resource_occupied)
            if resource_occupied is not None
            else provider_occupied
        )
        yield from available_slots(candidates, zone, working_days, occupied)
    finally:
        provider_occupied.close()
        if resource_occupied is not None:
            resource_occupied.close()


def _slot_payload(slot, zone):
    return {
        "starts_at": slot.start.isoformat().replace("+00:00", "Z"),
        "ends_at": slot.end.isoformat().replace("+00:00", "Z"),
        "local_starts_at": slot.start.astimezone(zone).isoformat(),
        "local_ends_at": slot.end.astimezone(zone).isoformat(),
    }


def availability_snapshot(workspace_id, offering, local_date, *, resource_ids=()):
    slots = appointment_slots(
        workspace_id, offering, local_date, timezone.now(), resource_ids=resource_ids
    )
    zone = ZoneInfo(offering.time_zone)
    return {
        "service_id": str(offering.service_id),
        "provider_id": str(offering.provider_id),
        "location_id": str(offering.location_id),
        "resource_ids": [str(uid) for uid in resource_ids],
        "date": local_date.isoformat(),
        "time_zone": offering.time_zone,
        "duration_minutes": offering.duration_minutes,
        "slots": [_slot_payload(slot, zone) for slot in slots],
    }


class AvailabilityService:
    def __init__(self, authority):
        self.authority = authority

    def _authorize(self, actor, workspace_id):
        _, _, scope = self.authority.authorize_scoped(actor, workspace_id, READ_APPOINTMENTS)
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        return scope

    @map_booking_dependencies()
    def offerings(self, actor, workspace_id, cursor=None):
        scope = self._authorize(actor, workspace_id)
        try:
            return list_appointment_offerings(workspace_id, cursor, scope=scope)
        except ValueError as error:
            raise InvalidOfferingCursor from error

    @map_booking_dependencies()
    def availability(self, actor, workspace_id, query):
        scope = self._authorize(actor, workspace_id)
        if query.resource_ids:
            require_module_access(workspace_id, RESOURCE_MANAGEMENT)
        offering = get_appointment_offering(
            workspace_id, query.service_id, query.provider_id, query.location_id, scope=scope
        )
        if offering is None:
            raise BookingNotFound
        if query.resource_ids:
            validate_booking_resources(
                workspace_id, offering.location_id, query.resource_ids, auth_scope=scope
            )
        return availability_snapshot(
            workspace_id, offering, query.local_date, resource_ids=query.resource_ids
        )
