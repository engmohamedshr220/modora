from django.db import connection
from django.db.models import Q

from apps.workspaces.domain.organization import (
    WORKSPACE_WIDE_SCOPE,
    ActorScope,
    scope_allows_branch,
    scope_allows_department,
    scope_allows_target,
)
from apps.workspaces.domain.permissions import (
    COMPLETE_FOLLOW_UPS,
    MANAGE_CREDENTIALS,
    READ_DEALS,
    READ_FOLLOW_UPS,
    READ_LEADS,
    WRITE_DEALS,
    WRITE_FOLLOW_UPS,
    WRITE_LEADS,
    WRITE_PIPELINE,
    roles_granting,
)
from apps.workspaces.models import Branch, Department, Membership, Workspace

__all__ = [
    "ActorScope",
    "WORKSPACE_WIDE_SCOPE",
    "active_membership_belongs_to_workspace",
    "active_membership_for",
    "credential_owner_membership",
    "lock_workspace",
    "membership_account_id",
    "memberships_granting",
    "owner_membership_for",
    "resolve_membership_scope",
    "resolve_crm_lead_scope",
    "resolve_crm_deal_scope",
    "resolve_crm_follow_up_scope",
    "scope_allows_branch",
    "scope_allows_department",
    "scope_allows_target",
    "scope_location_filter",
    "validate_active_org_scope",
    "workspace_exists",
]


def memberships_granting(account_id, workspace_id, permission: str):
    """Select granting memberships for an account already verified by Identity."""
    allowed_roles = roles_granting(permission)
    if not allowed_roles:
        return Membership.objects.none()
    role_filter = Q()
    if "owner" in allowed_roles:
        role_filter |= Q(role="owner", workspace__owner_id=account_id)
    non_owner_roles = allowed_roles - {"owner"}
    if non_owner_roles:
        role_filter |= Q(role__in=non_owner_roles)
    return Membership.objects.filter(
        role_filter,
        workspace_id=workspace_id,
        user_id=account_id,
        status="active",
    )


def owner_membership_for(account_id, workspace_id, permission: str, *, lock=False):
    allowed_roles = roles_granting(permission)
    if not allowed_roles:
        return None
    if lock:
        if not connection.in_atomic_block:
            raise RuntimeError("Workspace authority locking requires a transaction.")
        ws_query = Workspace.objects.select_for_update().filter(pk=workspace_id)
        if allowed_roles == {"owner"}:
            ws_query = ws_query.filter(owner_id=account_id)
        if not ws_query.exists():
            return None
    query = memberships_granting(account_id, workspace_id, permission)
    if lock:
        query = query.select_for_update(of=("self",))
    return query.values_list("pk", flat=True).first()


active_membership_for = owner_membership_for


def credential_owner_membership(account_id, workspace_id, *, lock=False):
    return owner_membership_for(account_id, workspace_id, MANAGE_CREDENTIALS, lock=lock)


def lock_workspace(workspace_id) -> bool:
    if not connection.in_atomic_block:
        raise RuntimeError("Workspace locking requires a transaction.")
    return Workspace.objects.select_for_update().filter(pk=workspace_id).exists()


def workspace_exists(workspace_id) -> bool:
    return Workspace.objects.filter(pk=workspace_id).exists()


def active_membership_belongs_to_workspace(workspace_id, membership_id) -> bool:
    return Membership.objects.filter(
        pk=membership_id, workspace_id=workspace_id, status="active"
    ).exists()


def membership_account_id(workspace_id, membership_id):
    return (
        Membership.objects.filter(pk=membership_id, workspace_id=workspace_id, status="active")
        .values_list("user_id", flat=True)
        .first()
    )


def validate_active_org_scope(workspace_id, branch_id, department_id) -> bool:
    """Return True iff (branch_id, department_id) is a valid active scope in workspace_id."""
    if branch_id is None and department_id is None:
        return True
    if branch_id is None:
        return False
    if department_id is None:
        return Branch.objects.filter(
            pk=branch_id, workspace_id=workspace_id, status="active"
        ).exists()
    return Department.objects.filter(
        pk=department_id,
        branch_id=branch_id,
        workspace_id=workspace_id,
        status="active",
        branch__status="active",
    ).exists()


def resolve_membership_scope(
    account_id, workspace_id, permission: str, *, lock: bool = False
) -> ActorScope | None:
    """Resolve active authority and fail-closed organizational scope for an account."""
    allowed_roles = roles_granting(permission)
    if not allowed_roles:
        return None
    if lock:
        if not connection.in_atomic_block:
            raise RuntimeError("Workspace authority locking requires a transaction.")
        ws_query = Workspace.objects.select_for_update().filter(pk=workspace_id)
        if allowed_roles == {"owner"}:
            ws_query = ws_query.filter(owner_id=account_id)
        if not ws_query.exists():
            return None
    query = memberships_granting(account_id, workspace_id, permission).select_related(
        "branch", "department"
    )
    if lock:
        query = query.select_for_update(of=("self",))
    member = query.first()
    if member is None:
        return None
    if member.role == "owner":
        return ActorScope(
            membership_id=member.pk,
            role=member.role,
            branch_id=None,
            department_id=None,
            is_workspace_wide=True,
        )
    if member.branch_id is None and member.department_id is None:
        return ActorScope(
            membership_id=member.pk,
            role=member.role,
            branch_id=None,
            department_id=None,
            is_workspace_wide=True,
        )
    if member.branch_id is None:
        return None
    if (
        member.branch is None
        or member.branch.workspace_id != workspace_id
        or member.branch.status != "active"
    ):
        return None
    if member.department_id is not None and (
        member.department is None
        or member.department.workspace_id != workspace_id
        or member.department.branch_id != member.branch_id
        or member.department.status != "active"
    ):
        return None
    return ActorScope(
        membership_id=member.pk,
        role=member.role,
        branch_id=member.branch_id,
        department_id=member.department_id,
        is_workspace_wide=False,
    )


def resolve_crm_lead_scope(account_id, workspace_id, *, write=False, lock=False):
    """Resolve current CRM lead scope while keeping role grants inside Workspaces."""
    permission = WRITE_LEADS if write else READ_LEADS
    return resolve_membership_scope(account_id, workspace_id, permission, lock=lock)


def scope_location_filter(scope: ActorScope, *, prefix: str = "") -> Q:
    """Return a Django Q filter restricting a queryset to locations within scope."""
    if scope.is_workspace_wide:
        return Q()
    if scope.branch_id is None:
        return Q(pk__in=[])
    branch_key = f"{prefix}branch_id"
    if scope.department_id is not None:
        dept_key = f"{prefix}department_id"
        return Q(**{branch_key: scope.branch_id, dept_key: scope.department_id})
    return Q(**{branch_key: scope.branch_id})


def resolve_crm_deal_scope(
    account_id, workspace_id, *, write=False, pipeline_write=False, lock=False
):
    """Resolve current deal or pipeline authority and organizational scope."""
    permission = WRITE_PIPELINE if pipeline_write else WRITE_DEALS if write else READ_DEALS
    return resolve_membership_scope(account_id, workspace_id, permission, lock=lock)


def resolve_crm_follow_up_scope(account_id, workspace_id, *, action="read", lock=False):
    """Resolve current follow-up authority and organization scope."""
    permissions = {
        "read": READ_FOLLOW_UPS,
        "write": WRITE_FOLLOW_UPS,
        "complete": COMPLETE_FOLLOW_UPS,
    }
    permission = permissions.get(action)
    if permission is None:
        raise ValueError("action")
    return resolve_membership_scope(account_id, workspace_id, permission, lock=lock)
