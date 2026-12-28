from dataclasses import dataclass
from uuid import UUID

from apps.catalog.application.ports import ProviderValidation
from apps.catalog.application.providers import _paginate_queryset
from apps.catalog.models import ProviderAssignment, Service
from apps.workspaces.application.permissions import scope_location_filter
from modora.api.pagination import SignedCursorCodec

_OFFERING_CURSOR = SignedCursorCodec("catalog.appointment_offerings.cursor")


@dataclass(frozen=True)
class AppointmentOffering:
    service_id: UUID
    provider_id: UUID
    location_id: UUID
    duration_minutes: int
    time_zone: str


def is_active_appointment_service(workspace_id, service_id):
    return Service.objects.filter(
        workspace_id=workspace_id, pk=service_id, is_active=True, booking_model="appointment"
    ).exists()


def _eligible_assignments(workspace_id):
    return ProviderAssignment.objects.filter(
        workspace_id=workspace_id,
        provider__workspace_id=workspace_id,
        provider__is_active=True,
        service__workspace_id=workspace_id,
        service__is_active=True,
        service__booking_model="appointment",
        location__workspace_id=workspace_id,
        location__is_active=True,
    )


def get_appointment_offering(
    workspace_id, service_id, provider_id, location_id, *, public=False, scope=None
):
    eligible = _eligible_assignments(workspace_id).filter(
        service_id=service_id, provider_id=provider_id, location_id=location_id
    )
    if public:
        eligible = eligible.filter(service__is_public=True, location__is_public=True)
    elif scope is not None:
        eligible = eligible.filter(scope_location_filter(scope, prefix="location__"))
    row = eligible.values_list("service__duration_minutes", "location__time_zone").first()
    return AppointmentOffering(service_id, provider_id, location_id, *row) if row else None


def list_appointment_offerings(workspace_id, cursor, *, scope=None):
    eligible = _eligible_assignments(workspace_id).select_related("service", "provider", "location")
    if scope is not None:
        eligible = eligible.filter(scope_location_filter(scope, prefix="location__"))
    try:
        rows, next_cursor, previous_cursor = _paginate_queryset(
            eligible, _OFFERING_CURSOR, workspace_id, 25, cursor
        )
    except ProviderValidation as error:
        raise ValueError("cursor") from error
    return (
        tuple(
            {
                "service_id": str(row.service_id),
                "provider_id": str(row.provider_id),
                "location_id": str(row.location_id),
                "service_name": row.service.name,
                "provider_name": row.provider.display_name,
                "location_name": row.location.name,
                "time_zone": row.location.time_zone,
            }
            for row in rows
        ),
        next_cursor,
        previous_cursor,
    )
