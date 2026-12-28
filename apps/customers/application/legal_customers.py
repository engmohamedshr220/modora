"""Read-only public customer selectors for legal practice use cases (P12)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from apps.customers.models import Customer


@dataclass(frozen=True)
class LegalCustomerInfo:
    id: UUID
    workspace_id: UUID
    full_name: str
    is_active: bool


def get_active_legal_customer(workspace_id: UUID, customer_id: UUID) -> LegalCustomerInfo | None:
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
    if row is None:
        return None
    return LegalCustomerInfo(
        id=row.id,
        workspace_id=row.workspace_id,
        full_name=row.full_name,
        is_active=row.is_active,
    )


__all__ = [
    "LegalCustomerInfo",
    "get_active_legal_customer",
]
