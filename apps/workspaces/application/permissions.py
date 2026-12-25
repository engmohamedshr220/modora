from django.db import connection

from apps.workspaces.domain.permissions import MANAGE_CREDENTIALS, roles_granting
from apps.workspaces.models import Membership, Workspace


def memberships_granting(account_id, workspace_id, permission: str):
    """Select granting memberships for an account already verified by Identity."""
    return Membership.objects.filter(
        workspace_id=workspace_id,
        user_id=account_id,
        status="active",
        role__in=roles_granting(permission),
        workspace__owner_id=account_id,
    )


def owner_membership_for(account_id, workspace_id, permission: str, *, lock=False):
    if lock:
        if not connection.in_atomic_block:
            raise RuntimeError("Workspace authority locking requires a transaction.")
        if (
            not Workspace.objects.select_for_update()
            .filter(pk=workspace_id, owner_id=account_id)
            .exists()
        ):
            return None
    query = memberships_granting(account_id, workspace_id, permission)
    if lock:
        query = query.select_for_update(of=("self",))
    return query.values_list("pk", flat=True).first()


def credential_owner_membership(account_id, workspace_id, *, lock=False):
    return owner_membership_for(account_id, workspace_id, MANAGE_CREDENTIALS, lock=lock)


def lock_workspace(workspace_id) -> bool:
    if not connection.in_atomic_block:
        raise RuntimeError("Workspace locking requires a transaction.")
    return Workspace.objects.select_for_update().filter(pk=workspace_id).exists()


def active_membership_belongs_to_workspace(workspace_id, membership_id) -> bool:
    return Membership.objects.filter(
        pk=membership_id, workspace_id=workspace_id, status="active"
    ).exists()
