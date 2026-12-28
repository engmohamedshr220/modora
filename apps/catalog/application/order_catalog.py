"""Read-only public catalog selectors for menu and order use cases (P11)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from apps.catalog.models import Location


@dataclass(frozen=True)
class OrderLocationInfo:
    id: UUID
    workspace_id: UUID
    name: dict[str, str]
    is_active: bool
    is_public: bool
    branch_id: UUID | None
    department_id: UUID | None


def get_active_order_location(workspace_id: UUID, location_id: UUID) -> OrderLocationInfo | None:
    """Return active location info if location belongs to workspace_id and is_active=True."""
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
            "is_active",
            "is_public",
            "branch_id",
            "department_id",
        )
        .first()
    )
    if row is None:
        return None
    return OrderLocationInfo(
        id=row.id,
        workspace_id=row.workspace_id,
        name=dict(row.name or {}),
        is_active=row.is_active,
        is_public=row.is_public,
        branch_id=row.branch_id,
        department_id=row.department_id,
    )
