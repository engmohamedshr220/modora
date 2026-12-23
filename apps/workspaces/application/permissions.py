from apps.workspaces.domain.permissions import roles_granting
from apps.workspaces.models import Membership


def memberships_granting(account_id, workspace_id, permission: str):
    """Select granting memberships for an account already verified by Identity."""
    return Membership.objects.filter(
        workspace_id=workspace_id,
        user_id=account_id,
        status="active",
        role__in=roles_granting(permission),
        workspace__owner_id=account_id,
    )
