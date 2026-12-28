"""Bounded room occupancy read, including optional opaque partner commitments."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from itertools import islice
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.application.coordination import CoordinationValidation
from apps.booking.domain.availability import MAX_OCCUPIED_SPAN
from apps.booking.domain.coordination import validate_coordination_range
from apps.booking.domain.free_busy import is_grant_effective
from apps.booking.domain.resources import MAX_APPOINTMENT_RESOURCES, merge_occupied_intervals
from apps.booking.models import Appointment, AppointmentResource, FreeBusyGrant
from apps.catalog.application.locations import (
    authorized_active_location_ids,
    get_active_location_info,
)
from apps.catalog.application.resources import (
    authorized_active_resource_ids,
    list_active_resources_for_location,
)
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import scope_allows_target
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING, RESOURCE_MANAGEMENT
from apps.workspaces.domain.permissions import READ_APPOINTMENTS

MAX_ROOMS = 100
MAX_APPOINTMENTS = 1000
MAX_PARTNER_INTERVALS = 1000


@dataclass(frozen=True)
class RoomCoordinationQuery:
    location_id: UUID
    start_date: date
    end_date: date
    resource_id: UUID | None = None
    grant_id: UUID | None = None


def _utc(value):
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class RoomCoordinationService:
    def __init__(self, authority, clock=None):
        self.authority = authority
        self.clock = clock or timezone.now

    @map_booking_dependencies()
    def read(self, actor, workspace_id, query: RoomCoordinationQuery):
        try:
            validate_coordination_range(query.start_date, query.end_date)
        except ValueError as error:
            raise CoordinationValidation("date_range") from error
        actor_type, actor_id, scope = self.authority.authorize_scoped(
            actor, workspace_id, READ_APPOINTMENTS
        )

        def require_current_scope():
            current = self.authority.reauthorize_scoped(actor, workspace_id, READ_APPOINTMENTS)
            if current != (actor_type, actor_id, scope):
                raise BookingNotFound
            require_module_access(workspace_id, APPOINTMENT_BOOKING)
            require_module_access(workspace_id, RESOURCE_MANAGEMENT)

        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        require_module_access(workspace_id, RESOURCE_MANAGEMENT)
        location = get_active_location_info(workspace_id, query.location_id)
        if location is None or not scope_allows_target(
            scope, branch_id=location.branch_id, department_id=location.department_id
        ):
            raise BookingNotFound
        rooms = list_active_resources_for_location(
            workspace_id, location.id, resource_id=query.resource_id, scope=scope, limit=MAX_ROOMS
        )
        if query.resource_id and not rooms:
            raise BookingNotFound
        if len(rooms) > MAX_ROOMS:
            require_current_scope()
            raise CoordinationValidation("resource_id")

        zone = ZoneInfo(location.time_zone)
        start = datetime.combine(query.start_date, time.min, tzinfo=zone).astimezone(UTC)
        end = datetime.combine(
            query.end_date + timedelta(days=1), time.min, tzinfo=zone
        ).astimezone(UTC)
        now = self.clock()
        active = Q(status__in=(Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN)) | Q(
            status=Appointment.Status.REQUESTED, approval_expires_at__gt=now
        )
        ids = [room.id for room in rooms]
        active_links = Q(
            appointment__status__in=(Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN)
        ) | Q(
            appointment__status=Appointment.Status.REQUESTED,
            appointment__approval_expires_at__gt=now,
        )
        links = list(
            AppointmentResource.objects.filter(
                active_links,
                Q(resource_id__in=ids),
                workspace_id=workspace_id,
                appointment__workspace_id=workspace_id,
                appointment__location_id=location.id,
                appointment__location_id__in=authorized_active_location_ids(workspace_id, scope),
                resource_id__in=authorized_active_resource_ids(workspace_id, location.id, scope),
                appointment__occupied_start__gt=start - MAX_OCCUPIED_SPAN,
                appointment__occupied_start__lt=end,
                appointment__occupied_end__gt=start,
            )
            .order_by("appointment__starts_at", "appointment_id", "resource_id")
            .values_list(
                "resource_id",
                "appointment_id",
                "appointment__provider_id",
                "appointment__service_id",
                "appointment__status",
                "appointment__starts_at",
                "appointment__ends_at",
                "appointment__occupied_start",
                "appointment__occupied_end",
            )[: MAX_APPOINTMENTS * MAX_APPOINTMENT_RESOURCES + 1]
        )
        if (
            len(links) > MAX_APPOINTMENTS * MAX_APPOINTMENT_RESOURCES
            or len({row[1] for row in links}) > MAX_APPOINTMENTS
        ):
            require_current_scope()
            raise CoordinationValidation("date_range")
        by_room = {room.id: [] for room in rooms}
        for (
            resource_id,
            appointment_id,
            provider_id,
            service_id,
            status,
            starts_at,
            ends_at,
            occupied_start,
            occupied_end,
        ) in links:
            payload = {
                "id": str(appointment_id),
                "provider_id": str(provider_id),
                "service_id": str(service_id),
                "status": status,
                "starts_at": _utc(starts_at),
                "ends_at": _utc(ends_at),
                "occupied_start": _utc(occupied_start),
                "occupied_end": _utc(occupied_end),
                "local_starts_at": starts_at.astimezone(zone).isoformat(),
                "local_ends_at": ends_at.astimezone(zone).isoformat(),
            }
            by_room[resource_id].append(payload)

        partner = []
        if query.grant_id:
            with transaction.atomic():
                grant = (
                    FreeBusyGrant.objects.select_for_update()
                    .filter(
                        pk=query.grant_id,
                        target_workspace_id=workspace_id,
                        resource_id__isnull=False,
                    )
                    .first()
                )
                if grant is None or not is_grant_effective(
                    grant.status, grant.expires_at, self.clock()
                ):
                    raise BookingNotFound
                source = (
                    Appointment.objects.filter(
                        active,
                        workspace_id=grant.source_workspace_id,
                        resource_links__resource_id=grant.resource_id,
                        occupied_start__gt=start - MAX_OCCUPIED_SPAN,
                        occupied_start__lt=end,
                        occupied_end__gt=start,
                    )
                    .order_by("occupied_start", "id")
                    .values_list("occupied_start", "occupied_end")
                    .iterator(chunk_size=128)
                )
                intervals = list(
                    islice(merge_occupied_intervals(source), MAX_PARTNER_INTERVALS + 1)
                )
                if not is_grant_effective(grant.status, grant.expires_at, self.clock()):
                    raise BookingNotFound
            if len(intervals) > MAX_PARTNER_INTERVALS:
                require_current_scope()
                raise CoordinationValidation("date_range")
            partner = [
                {"occupied_start": _utc(s), "occupied_end": _utc(e), "reason": "unavailable"}
                for s, e in intervals
            ]
        require_current_scope()
        return {
            "location_id": str(location.id),
            "location_name": location.name,
            "time_zone": location.time_zone,
            "start_date": query.start_date.isoformat(),
            "end_date": query.end_date.isoformat(),
            "rooms": [
                {
                    "resource_id": str(room.id),
                    "code": room.code,
                    "resource_type": room.resource_type,
                    "name": room.name,
                    "appointments": by_room[room.id],
                }
                for room in rooms
            ],
            "opaque_partner_busy_intervals": partner,
        }
