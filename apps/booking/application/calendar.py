from django.db.models import Q

from apps.booking.application.authority import map_booking_dependencies
from apps.booking.application.reservations import appointment_snapshot
from apps.booking.domain.calendar import format_local_instant, validate_calendar_range
from apps.booking.domain.decisions import validate_list_status
from apps.booking.models import Appointment
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING
from apps.workspaces.domain.permissions import READ_APPOINTMENTS
from modora.api.pagination import SignedCursorCodec

_CALENDAR_CURSOR = SignedCursorCodec("booking.appointment_calendar.cursor")


class InvalidCalendarQuery(Exception):
    pass


class InvalidCalendarCursor(Exception):
    pass


def apply_appointment_filters(
    queryset,
    *,
    status=None,
    provider_id=None,
    location_id=None,
    service_id=None,
    customer_id=None,
    starts_from=None,
    starts_to=None,
):
    validated_status = validate_list_status(status)
    start_utc, end_utc = validate_calendar_range(starts_from, starts_to)
    if validated_status is not None:
        queryset = queryset.filter(status=validated_status)
    if provider_id is not None:
        queryset = queryset.filter(provider_id=provider_id)
    if location_id is not None:
        queryset = queryset.filter(location_id=location_id)
    if service_id is not None:
        queryset = queryset.filter(service_id=service_id)
    if customer_id is not None:
        queryset = queryset.filter(customer_id=customer_id)
    if start_utc is not None and end_utc is not None:
        queryset = queryset.filter(starts_at__gte=start_utc, starts_at__lt=end_utc)
    return queryset


def _calendar_item(appointment):
    base = appointment_snapshot(appointment)
    return {
        **base,
        "service_name": dict(appointment.service.name or {}),
        "provider_name": dict(appointment.provider.display_name or {}),
        "location_name": dict(appointment.location.name or {}),
        "customer_name": appointment.customer.full_name
        if appointment.customer is not None
        else None,
        "local_starts_at": format_local_instant(appointment.starts_at, appointment.time_zone),
        "local_ends_at": format_local_instant(appointment.ends_at, appointment.time_zone),
    }


def _paginate_by_start(queryset, workspace_id, limit, cursor):
    direction = None
    if cursor:
        try:
            direction, anchor_ts, anchor_id = _CALENDAR_CURSOR.decode(cursor, workspace_id)
        except ValueError as error:
            raise InvalidCalendarCursor from error
        if direction == "next":
            queryset = queryset.filter(
                Q(starts_at__gt=anchor_ts) | Q(starts_at=anchor_ts, pk__gt=anchor_id)
            ).order_by("starts_at", "id")
        else:
            queryset = queryset.filter(
                Q(starts_at__lt=anchor_ts) | Q(starts_at=anchor_ts, pk__lt=anchor_id)
            ).order_by("-starts_at", "-id")
    else:
        queryset = queryset.order_by("starts_at", "id")

    rows = list(queryset[: limit + 1])
    has_more = len(rows) > limit
    rows = rows[:limit]
    if direction == "previous":
        rows.reverse()
        has_previous = has_more
        has_next = bool(rows)
    elif direction == "next":
        has_next = has_more
        has_previous = bool(rows)
    else:
        has_next = has_more
        has_previous = False

    next_cursor = (
        _CALENDAR_CURSOR.encode(workspace_id, "next", rows[-1].starts_at, rows[-1].pk)
        if has_next and rows
        else None
    )
    previous_cursor = (
        _CALENDAR_CURSOR.encode(workspace_id, "previous", rows[0].starts_at, rows[0].pk)
        if has_previous and rows
        else None
    )
    return rows, next_cursor, previous_cursor


class CalendarService:
    def __init__(self, authority):
        self.authority = authority

    @map_booking_dependencies()
    def calendar(
        self,
        actor,
        workspace_id,
        *,
        starts_from,
        starts_to,
        status=None,
        provider_id=None,
        location_id=None,
        service_id=None,
        customer_id=None,
        limit=25,
        cursor=None,
    ):
        self.authority.authorize(actor, workspace_id, READ_APPOINTMENTS)
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        if starts_from is None or starts_to is None:
            raise InvalidCalendarQuery("starts_range")
        queryset = Appointment.objects.filter(workspace_id=workspace_id).select_related(
            "service", "provider", "location", "customer"
        )
        try:
            queryset = apply_appointment_filters(
                queryset,
                status=status,
                provider_id=provider_id,
                location_id=location_id,
                service_id=service_id,
                customer_id=customer_id,
                starts_from=starts_from,
                starts_to=starts_to,
            )
        except ValueError as error:
            raise InvalidCalendarQuery(str(error)) from error
        rows, next_cursor, previous_cursor = _paginate_by_start(
            queryset, workspace_id, limit, cursor
        )
        return [_calendar_item(row) for row in rows], next_cursor, previous_cursor
