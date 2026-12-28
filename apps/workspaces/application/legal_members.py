"""Read-only active workspace member selectors for legal practice use cases (P12)."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from apps.workspaces.models import Membership


@dataclass(frozen=True)
class LegalMemberInfo:
    account_id: UUID
    membership_id: UUID
    role: str
    branch_id: UUID | None
    department_id: UUID | None


def get_active_legal_member(workspace_id: UUID, account_id: UUID) -> LegalMemberInfo | None:
    """Return active membership info for (workspace_id, account_id) if its org scope is active."""
    row = (
        Membership.objects.select_related("branch", "department")
        .filter(
            workspace_id=workspace_id,
            user_id=account_id,
            status="active",
        )
        .only(
            "id",
            "user_id",
            "role",
            "branch_id",
            "department_id",
            "branch__id",
            "branch__workspace_id",
            "branch__status",
            "department__id",
            "department__workspace_id",
            "department__branch_id",
            "department__status",
        )
        .first()
    )
    if row is None:
        return None
    branch = row.branch
    department = row.department
    if branch is None:
        if department is not None:
            return None
    else:
        if branch.workspace_id != workspace_id or branch.status != "active":
            return None
        if department is not None and (
            department.workspace_id != workspace_id
            or department.branch_id != branch.pk
            or department.status != "active"
        ):
            return None
    return LegalMemberInfo(
        account_id=row.user_id,
        membership_id=row.id,
        role=row.role,
        branch_id=row.branch_id,
        department_id=row.department_id,
    )


def legal_member_covers_scope(
    member: LegalMemberInfo,
    branch_id: UUID | None,
    department_id: UUID | None,
) -> bool:
    """Return True iff member's org scope covers (branch_id, department_id)."""
    if member.role == "owner" or (member.branch_id is None and member.department_id is None):
        return True
    if branch_id is None or member.branch_id != branch_id:
        return False
    if member.department_id is None:
        return True
    return department_id == member.department_id


__all__ = [
    "LegalMemberInfo",
    "get_active_legal_member",
    "legal_member_covers_scope",
]
