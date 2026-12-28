"""Read-only public customer selectors for capacity booking use cases (P8.02)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from apps.customers.models import Customer


@dataclass(frozen=True)
class CapacityCustomerInfo:
    id: UUID
    workspace_id: UUID
    full_name: str
    is_active: bool


def _to_customer_info(row: Customer) -> CapacityCustomerInfo:
    return CapacityCustomerInfo(
        id=row.id,
        workspace_id=row.workspace_id,
        full_name=row.full_name,
        is_active=row.is_active,
    )


def get_active_capacity_customer(
    workspace_id: UUID, customer_id: UUID
) -> CapacityCustomerInfo | None:
    """Return active customer info if customer belongs to workspace_id and is_active=True."""
    row = (
        Customer.objects.filter(
            pk=customer_id,
            workspace_id=workspace_id,
            is_active=True,
        )
        .only("id", "workspace_id", "full_name", "is_active")
        .first()
    )
    return _to_customer_info(row) if row is not None else None


def get_capacity_customer_map(
    workspace_id: UUID, customer_ids: Sequence[UUID]
) -> dict[UUID, CapacityCustomerInfo]:
    """O(1) single-query batched lookup for customer display names across a page of bookings."""
    unique_ids = list({cid for cid in customer_ids if cid is not None})
    if not unique_ids:
        return {}
    return {
        row.id: _to_customer_info(row)
        for row in Customer.objects.filter(workspace_id=workspace_id, id__in=unique_ids).only(
            "id", "workspace_id", "full_name", "is_active"
        )
    }
