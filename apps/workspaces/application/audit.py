from django.db import DatabaseError, InterfaceError, connection

from apps.workspaces.application.database import database_failure
from apps.workspaces.domain.audit import (
    WORKSPACE_CREATED,
    WORKSPACE_SETTINGS_UPDATED,
    normalize_changed_fields,
)
from apps.workspaces.models import WorkspaceAuditEntry


def _record(workspace, member, *, action, occurred_at, changed_fields, request_id):
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if (
        workspace.pk is None
        or workspace._state.adding
        or member.pk is None
        or member._state.adding
        or member.workspace_id != workspace.pk
    ):
        raise ValueError("Audit recording requires saved, matching workspace and membership.")
    if action == WORKSPACE_SETTINGS_UPDATED:
        changed_fields = normalize_changed_fields(changed_fields)
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace.pk,
            action=action,
            actor_membership_id=member.pk,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=changed_fields,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


def record_workspace_creation(workspace, member, *, request_id):
    _record(
        workspace,
        member,
        action=WORKSPACE_CREATED,
        occurred_at=workspace.created_at,
        changed_fields=[],
        request_id=request_id,
    )


def record_workspace_settings_change(workspace, member, *, changed_fields, request_id):
    _record(
        workspace,
        member,
        action=WORKSPACE_SETTINGS_UPDATED,
        occurred_at=workspace.updated_at,
        changed_fields=changed_fields,
        request_id=request_id,
    )
