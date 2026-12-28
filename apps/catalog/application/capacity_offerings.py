"""Read-only public catalog selectors for capacity occurrence use cases (P8.01)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from apps.catalog.models import Location, Provider, Service


@dataclass(frozen=True)
class CapacityServiceInfo:
    id: UUID
    workspace_id: UUID
    name: dict[str, str]
    booking_model: str
    duration_minutes: int
    is_active: bool
    is_public: bool


@dataclass(frozen=True)
class CapacityLocationInfo:
    id: UUID
    workspace_id: UUID
    name: dict[str, str]
    time_zone: str
    is_active: bool
    is_public: bool
    branch_id: UUID | None
    department_id: UUID | None


@dataclass(frozen=True)
class CapacityProviderInfo:
    id: UUID
    workspace_id: UUID
    display_name: dict[str, str]
    is_active: bool


def _to_service_info(row: Service) -> CapacityServiceInfo:
    return CapacityServiceInfo(
        id=row.id,
        workspace_id=row.workspace_id,
        name=dict(row.name or {}),
        booking_model=row.booking_model,
        duration_minutes=row.duration_minutes,
        is_active=row.is_active,
        is_public=row.is_public,
    )


def _to_location_info(row: Location) -> CapacityLocationInfo:
    return CapacityLocationInfo(
        id=row.id,
        workspace_id=row.workspace_id,
        name=dict(row.name or {}),
        time_zone=row.time_zone,
        is_active=row.is_active,
        is_public=row.is_public,
        branch_id=row.branch_id,
        department_id=row.department_id,
    )


def _to_provider_info(row: Provider) -> CapacityProviderInfo:
    return CapacityProviderInfo(
        id=row.id,
        workspace_id=row.workspace_id,
        display_name=dict(row.display_name or {}),
        is_active=row.is_active,
    )


def get_active_capacity_service(workspace_id: UUID, service_id: UUID) -> CapacityServiceInfo | None:
    row = (
        Service.objects.filter(
            pk=service_id,
            workspace_id=workspace_id,
            is_active=True,
            booking_model="capacity",
        )
        .only(
            "id",
            "workspace_id",
            "name",
            "booking_model",
            "duration_minutes",
            "is_active",
            "is_public",
        )
        .first()
    )
    return _to_service_info(row) if row is not None else None


def get_active_capacity_location(
    workspace_id: UUID, location_id: UUID
) -> CapacityLocationInfo | None:
    row = (
        Location.objects.filter(
            pk=location_id,
            workspace_id=workspace_id,
            is_active=True,
        )
        .only(
            "id",
            "workspace_id",
            "name",
            "time_zone",
            "is_active",
            "is_public",
            "branch_id",
            "department_id",
        )
        .first()
    )
    return _to_location_info(row) if row is not None else None


def get_active_capacity_provider(
    workspace_id: UUID, provider_id: UUID
) -> CapacityProviderInfo | None:
    row = (
        Provider.objects.filter(
            pk=provider_id,
            workspace_id=workspace_id,
            is_active=True,
        )
        .only("id", "workspace_id", "display_name", "is_active")
        .first()
    )
    return _to_provider_info(row) if row is not None else None


def get_capacity_display_maps(
    workspace_id: UUID,
    *,
    service_ids: Sequence[UUID],
    location_ids: Sequence[UUID],
    provider_ids: Sequence[UUID],
) -> tuple[
    dict[UUID, CapacityServiceInfo],
    dict[UUID, CapacityLocationInfo],
    dict[UUID, CapacityProviderInfo],
]:
    """O(1) batched lookup (at most 3 queries) for display names across a page of occurrences."""
    unique_service_ids = list({sid for sid in service_ids if sid is not None})
    unique_location_ids = list({lid for lid in location_ids if lid is not None})
    unique_provider_ids = list({pid for pid in provider_ids if pid is not None})

    service_map: dict[UUID, CapacityServiceInfo] = {}
    if unique_service_ids:
        for row in Service.objects.filter(
            workspace_id=workspace_id, id__in=unique_service_ids
        ).only(
            "id",
            "workspace_id",
            "name",
            "booking_model",
            "duration_minutes",
            "is_active",
            "is_public",
        ):
            service_map[row.id] = _to_service_info(row)

    location_map: dict[UUID, CapacityLocationInfo] = {}
    if unique_location_ids:
        for row in Location.objects.filter(
            workspace_id=workspace_id, id__in=unique_location_ids
        ).only(
            "id",
            "workspace_id",
            "name",
            "time_zone",
            "is_active",
            "is_public",
            "branch_id",
            "department_id",
        ):
            location_map[row.id] = _to_location_info(row)

    provider_map: dict[UUID, CapacityProviderInfo] = {}
    if unique_provider_ids:
        for row in Provider.objects.filter(
            workspace_id=workspace_id, id__in=unique_provider_ids
        ).only("id", "workspace_id", "display_name", "is_active"):
            provider_map[row.id] = _to_provider_info(row)

    return service_map, location_map, provider_map
