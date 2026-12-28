from django.db.models import F, Q

from apps.workspaces.application.permissions import scope_allows_target, validate_active_org_scope
from apps.workspaces.domain.organization import ActorScope
from apps.workspaces.models import Membership
from modora.api.pagination import SignedCursorCodec

_CURSOR = SignedCursorCodec("workspaces.crm_assignees.cursor")
_ASSIGNABLE_ROLES = ("owner", "receptionist", "provider")


class CrmAssigneeValidation(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("Invalid CRM assignee input.")


def _covers_target(member, branch_id, department_id):
    if member.role == "owner" or (member.branch_id is None and member.department_id is None):
        return True
    if branch_id is None or member.branch_id != branch_id:
        return False
    if member.department_id is None:
        return True
    return department_id == member.department_id


def _visible_to_caller(scope: ActorScope, member):
    if member.role == "owner" or (member.branch_id is None and member.department_id is None):
        return True
    if scope.is_workspace_wide:
        return True
    if scope.branch_id is None or member.branch_id != scope.branch_id:
        return False
    return scope.department_id is None or member.department_id in (
        None,
        scope.department_id,
    )


def _validate_target(workspace_id, actor_scope, branch_id, department_id):
    if department_id is not None and branch_id is None:
        raise CrmAssigneeValidation([("department_id", "invalid")])
    if not validate_active_org_scope(workspace_id, branch_id, department_id):
        field = "department_id" if department_id is not None else "branch_id"
        raise CrmAssigneeValidation([(field, "invalid")])
    if not scope_allows_target(actor_scope, branch_id=branch_id, department_id=department_id):
        field = "department_id" if actor_scope.branch_id == branch_id else "branch_id"
        raise CrmAssigneeValidation([(field, "invalid")])


def validate_crm_assignee(
    workspace_id,
    membership_id,
    *,
    actor_scope: ActorScope,
    branch_id,
    department_id,
    lock=False,
):
    if membership_id is None:
        return True
    query = Membership.objects.select_related("branch", "department").filter(
        pk=membership_id, workspace_id=workspace_id, status="active"
    )
    if lock:
        query = query.select_for_update(of=("self",))
    member = query.first()
    return (
        member is not None
        and member.role in _ASSIGNABLE_ROLES
        and (
            member.branch_id is None
            or validate_active_org_scope(workspace_id, member.branch_id, member.department_id)
        )
        and _covers_target(member, branch_id, department_id)
        and _visible_to_caller(actor_scope, member)
    )


def list_crm_assignees(
    workspace_id,
    *,
    actor_scope: ActorScope,
    branch_id,
    department_id,
    limit,
    cursor=None,
    include_all_visible=False,
    cursor_context=None,
):
    if not include_all_visible:
        _validate_target(workspace_id, actor_scope, branch_id, department_id)

    global_member = Q(branch__isnull=True, department__isnull=True)
    valid_scope = (
        global_member
        | Q(
            branch__isnull=False,
            branch__workspace_id=workspace_id,
            branch__status="active",
            department__isnull=True,
        )
        | Q(
            branch__isnull=False,
            branch__workspace_id=workspace_id,
            branch__status="active",
            department__isnull=False,
            department__workspace_id=workspace_id,
            department__branch_id=F("branch_id"),
            department__status="active",
        )
    )
    queryset = (
        Membership.objects.select_related("user", "branch", "department")
        .filter(workspace_id=workspace_id, status="active", role__in=_ASSIGNABLE_ROLES)
        .filter(valid_scope)
    )
    if include_all_visible and not actor_scope.is_workspace_wide:
        if actor_scope.branch_id is None:
            queryset = queryset.none()
        elif actor_scope.department_id is None:
            queryset = queryset.filter(global_member | Q(branch_id=actor_scope.branch_id))
        else:
            queryset = queryset.filter(
                global_member
                | Q(branch_id=actor_scope.branch_id, department__isnull=True)
                | Q(
                    branch_id=actor_scope.branch_id,
                    department_id=actor_scope.department_id,
                )
            )
    elif include_all_visible:
        pass
    elif branch_id is None:
        queryset = queryset.filter(global_member)
    else:
        target = global_member | Q(branch_id=branch_id, department__isnull=True)
        if department_id is not None:
            target |= Q(branch_id=branch_id, department_id=department_id)
        queryset = queryset.filter(target)
        if not actor_scope.is_workspace_wide:
            visible = global_member | Q(branch_id=actor_scope.branch_id)
            if actor_scope.department_id is not None:
                visible = (
                    global_member
                    | Q(
                        branch_id=actor_scope.branch_id,
                        department__isnull=True,
                    )
                    | Q(
                        branch_id=actor_scope.branch_id,
                        department_id=actor_scope.department_id,
                    )
                )
            queryset = queryset.filter(visible)
    scope_key = (
        f"{workspace_id}:{actor_scope.membership_id}:{actor_scope.branch_id}:"
        f"{actor_scope.department_id}:{branch_id}:{department_id}:{include_all_visible}"
    )
    if cursor_context is not None:
        scope_key = f"{scope_key}:{cursor_context}"
    if cursor is not None:
        try:
            direction, created_at, member_id = _CURSOR.decode(cursor, scope_key)
        except ValueError:
            raise CrmAssigneeValidation([("cursor", "invalid")]) from None
        if direction != "next":
            raise CrmAssigneeValidation([("cursor", "invalid")])
        queryset = queryset.filter(
            Q(created_at__gt=created_at) | Q(created_at=created_at, pk__gt=member_id)
        )
    queryset = queryset.order_by("created_at", "pk")
    selected = list(queryset[: limit + 1])
    more = len(selected) > limit
    rows = selected[:limit]
    next_cursor = None
    if rows and more:
        boundary = rows[-1]
        next_cursor = _CURSOR.encode(scope_key, "next", boundary.created_at, boundary.pk)
    return (
        [{"id": str(row.pk), "label": row.user.email} for row in rows],
        next_cursor,
        None,
    )


def _has_active_scope(member, workspace_id):
    branch = member.branch
    department = member.department
    if branch is None:
        return department is None
    return (
        branch.workspace_id == workspace_id
        and branch.status == "active"
        and (
            department is None
            or department.workspace_id == workspace_id
            and department.branch_id == branch.pk
            and department.status == "active"
        )
    )


def crm_assignee_is_visible(workspace_id, membership_id, *, actor_scope):
    member = (
        Membership.objects.select_related("branch", "department")
        .filter(
            pk=membership_id, workspace_id=workspace_id, status="active", role__in=_ASSIGNABLE_ROLES
        )
        .first()
    )
    return (
        member is not None
        and _has_active_scope(member, workspace_id)
        and _visible_to_caller(actor_scope, member)
    )


def crm_assignee_labels(workspace_id, targets, *, actor_scope):
    """Resolve at most one page of assignee labels without per-row queries.

    Targets are (membership_id, branch_id, department_id) tuples. Missing or
    ineligible targets are omitted so callers can return an unavailable label.
    """
    if len(targets) > 100:
        raise ValueError("Too many CRM assignees.")
    ids = {membership_id for membership_id, _, _ in targets}
    members = {
        member.pk: member
        for member in Membership.objects.select_related("user", "branch", "department").filter(
            pk__in=ids, workspace_id=workspace_id, status="active", role__in=_ASSIGNABLE_ROLES
        )
    }
    labels = {}
    for membership_id, branch_id, department_id in targets:
        member = members.get(membership_id)
        if member is None:
            continue
        if (
            _has_active_scope(member, workspace_id)
            and _covers_target(member, branch_id, department_id)
            and _visible_to_caller(actor_scope, member)
        ):
            labels[(membership_id, branch_id, department_id)] = member.user.email
    return labels


__all__ = [
    "CrmAssigneeValidation",
    "crm_assignee_is_visible",
    "crm_assignee_labels",
    "list_crm_assignees",
    "validate_crm_assignee",
]
