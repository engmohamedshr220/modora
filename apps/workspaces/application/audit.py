from uuid import UUID

from django.db import DatabaseError, InterfaceError, connection

from apps.workspaces.application.database import database_failure
from apps.workspaces.domain.audit import (
    BILLING_AUDIT_ACTIONS,
    CAPACITY_BOOKING_AUDIT_ACTIONS,
    FREE_BUSY_AUDIT_ACTIONS,
    LEAD_AUDIT_ACTIONS,
    LEGAL_AUDIT_ACTIONS,
    MENU_AUDIT_ACTIONS,
    OCCURRENCE_AUDIT_ACTIONS,
    ORDER_AUDIT_ACTIONS,
    ORG_ASSIGNMENT_AUDIT_ACTIONS,
    ORG_AUDIT_ACTIONS,
    ORG_COORDINATION_AUDIT_ACTIONS,
    PAYMENT_AUDIT_ACTIONS,
    RESOURCE_AUDIT_ACTIONS,
    STAFF_AUDIT_ACTIONS,
    WORKSPACE_CREATED,
    WORKSPACE_SETTINGS_UPDATED,
    normalize_changed_fields,
)
from apps.workspaces.domain.audit import (
    LEAD_CREATED as LEAD_CREATED,
)
from apps.workspaces.domain.audit import (
    LEAD_UPDATED as LEAD_UPDATED,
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


def record_staff_audit(
    workspace_id,
    actor_membership_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in (STAFF_AUDIT_ACTIONS | ORG_AUDIT_ACTIONS):
        raise ValueError("Invalid staff audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Staff audit metadata must be a mapping.")
    for forbidden in ("email", "canonical_email", "token", "token_digest", "encrypted_token"):
        if forbidden in metadata:
            raise ValueError(f"Forbidden audit metadata key: {forbidden}")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_membership_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


record_org_audit = record_staff_audit


def record_resource_audit(
    workspace_id,
    actor_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in RESOURCE_AUDIT_ACTIONS:
        raise ValueError("Invalid resource audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Resource audit metadata must be a mapping.")
    for forbidden in ("name", "description", "email", "phone", "token"):
        if forbidden in metadata:
            raise ValueError(f"Forbidden audit metadata key: {forbidden}")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


def record_occurrence_audit(
    workspace_id,
    actor_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in OCCURRENCE_AUDIT_ACTIONS:
        raise ValueError("Invalid occurrence audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Occurrence audit metadata must be a mapping.")
    for forbidden in ("title", "name", "description", "email", "phone", "token"):
        if forbidden in metadata:
            raise ValueError(f"Forbidden audit metadata key: {forbidden}")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


def record_capacity_booking_audit(
    workspace_id,
    actor_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in CAPACITY_BOOKING_AUDIT_ACTIONS:
        raise ValueError("Invalid capacity booking audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Capacity booking audit metadata must be a mapping.")
    for forbidden in (
        "full_name",
        "customer_name",
        "title",
        "name",
        "email",
        "phone",
        "notes",
        "token",
    ):
        if forbidden in metadata:
            raise ValueError(f"Forbidden audit metadata key: {forbidden}")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


def record_lead_audit(
    workspace_id,
    actor_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in LEAD_AUDIT_ACTIONS:
        raise ValueError("Invalid lead audit action.")
    if not isinstance(metadata, dict) or set(metadata) != {
        "lead_id",
        "actor_type",
        "version",
        "changed_fields",
    }:
        raise ValueError("Invalid lead audit metadata.")
    if not isinstance(actor_id, UUID):
        raise ValueError("Invalid lead audit actor ID.")
    lead_id = metadata["lead_id"]
    try:
        parsed_lead_id = UUID(lead_id)
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError("Invalid lead audit ID.") from error
    if str(parsed_lead_id) != lead_id:
        raise ValueError("Invalid lead audit ID.")
    if (
        isinstance(metadata["version"], bool)
        or not isinstance(metadata["version"], int)
        or metadata["version"] < 1
    ):
        raise ValueError("Invalid lead audit version.")
    changed = metadata["changed_fields"]
    if not isinstance(changed, list) or any(not isinstance(field, str) for field in changed):
        raise ValueError("Invalid lead changed fields.")
    if changed != sorted(set(changed)):
        raise ValueError("Invalid lead changed fields.")
    allowed = {"full_name", "email", "phone", "source", "notes", "assignee_membership_id"}
    if any(field not in allowed for field in changed):
        raise ValueError("Invalid lead changed fields.")
    if metadata["actor_type"] not in {"member", "api_credential"}:
        raise ValueError("Invalid lead actor.")
    if (action == "lead.created" and changed) or (action == "lead.updated" and not changed):
        raise ValueError("Invalid lead changed fields.")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


def record_deal_pipeline_audit(
    workspace_id, actor_id, *, action, occurred_at, metadata, request_id
):
    """Record strictly technical deal/pipeline metadata within the caller transaction."""
    import re

    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    shapes = {
        "deal.created": {"id", "lead_id", "version", "stage_code", "actor_type"},
        "deal.stage_changed": {"id", "version", "from_stage_code", "to_stage_code", "actor_type"},
        "pipeline.updated": {"version", "changed_fields", "actor_type"},
    }
    if action not in shapes or not isinstance(metadata, dict) or set(metadata) != shapes[action]:
        raise ValueError("Invalid deal audit metadata.")
    if not isinstance(actor_id, UUID) or metadata["actor_type"] not in {"member", "api_credential"}:
        raise ValueError("Invalid deal audit actor.")
    for key in ("id", "lead_id"):
        if key in metadata:
            try:
                value = metadata[key]
                if str(UUID(value)) != value:
                    raise ValueError
            except (ValueError, TypeError, AttributeError) as error:
                raise ValueError("Invalid deal audit ID.") from error
    version = metadata["version"]
    if type(version) is not int or version < 1:
        raise ValueError("Invalid deal audit version.")
    for key in ("stage_code", "from_stage_code", "to_stage_code"):
        if key in metadata and (
            not isinstance(metadata[key], str)
            or len(metadata[key]) > 48
            or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", metadata[key], flags=re.ASCII)
        ):
            raise ValueError("Invalid deal audit stage.")
    if action == "deal.stage_changed" and metadata["from_stage_code"] == metadata["to_stage_code"]:
        raise ValueError("Invalid deal audit movement.")
    if action == "pipeline.updated":
        fields = metadata["changed_fields"]
        if (
            not isinstance(fields, list)
            or not fields
            or any(not isinstance(x, str) for x in fields)
            or fields != sorted(set(fields))
            or not set(fields) <= {"stages", "labels", "order", "state"}
        ):
            raise ValueError("Invalid pipeline audit changes.")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


def record_follow_up_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id):
    """Record only technical follow-up identifiers and revision in the caller transaction."""
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in {
        "follow_up.created",
        "follow_up.updated",
        "follow_up.completed",
        "follow_up.cancelled",
    }:
        raise ValueError("Invalid follow-up audit action.")
    if not isinstance(metadata, dict) or set(metadata) != {
        "id",
        "deal_id",
        "version",
        "actor_type",
    }:
        raise ValueError("Invalid follow-up audit metadata.")
    if not isinstance(actor_id, UUID) or metadata["actor_type"] not in {"member", "api_credential"}:
        raise ValueError("Invalid follow-up audit actor.")
    for key in ("id", "deal_id"):
        try:
            if str(UUID(metadata[key])) != metadata[key]:
                raise ValueError
        except (ValueError, TypeError, AttributeError) as error:
            raise ValueError("Invalid follow-up audit ID.") from error
    if type(metadata["version"]) is not int or metadata["version"] < 1:
        raise ValueError("Invalid follow-up audit version.")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


_FORBIDDEN_FINANCE_AUDIT_KEYS = frozenset(
    {
        "credentials",
        "encrypted_credentials",
        "webhook_secret",
        "encrypted_webhook_secret",
        "secret",
        "api_key",
        "token",
        "card_number",
        "cvv",
        "pan",
        "email",
        "phone",
        "full_name",
        "customer_name",
        "description",
    }
)


def record_billing_audit(
    workspace_id,
    actor_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    """Record strictly technical billing metadata within the caller transaction."""
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in BILLING_AUDIT_ACTIONS:
        raise ValueError("Invalid billing audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Billing audit metadata must be a mapping.")
    for forbidden in _FORBIDDEN_FINANCE_AUDIT_KEYS:
        if forbidden in metadata:
            raise ValueError(f"Forbidden audit metadata key: {forbidden}")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


def record_payment_audit(
    workspace_id,
    actor_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    """Record strictly technical payment metadata within the caller transaction."""
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in PAYMENT_AUDIT_ACTIONS:
        raise ValueError("Invalid payment audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Payment audit metadata must be a mapping.")
    for forbidden in _FORBIDDEN_FINANCE_AUDIT_KEYS:
        if forbidden in metadata:
            raise ValueError(f"Forbidden audit metadata key: {forbidden}")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


_FORBIDDEN_ORDER_AUDIT_KEYS = frozenset(
    {
        "guest_name",
        "guest_email",
        "guest_phone",
        "notes",
        "customer_name",
        "email",
        "phone",
        "public_status_token",
        "token",
    }
)


def record_menu_audit(
    workspace_id,
    actor_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    """Record strictly technical menu item metadata within the caller transaction."""
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in MENU_AUDIT_ACTIONS:
        raise ValueError("Invalid menu audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Menu audit metadata must be a mapping.")
    for forbidden in _FORBIDDEN_ORDER_AUDIT_KEYS:
        if forbidden in metadata:
            raise ValueError(f"Forbidden audit metadata key: {forbidden}")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


def record_order_audit(
    workspace_id,
    actor_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    """Record strictly technical order metadata within the caller transaction."""
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in ORDER_AUDIT_ACTIONS:
        raise ValueError("Invalid order audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Order audit metadata must be a mapping.")
    for forbidden in _FORBIDDEN_ORDER_AUDIT_KEYS:
        if forbidden in metadata:
            raise ValueError(f"Forbidden audit metadata key: {forbidden}")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


_FORBIDDEN_LEGAL_AUDIT_KEYS = frozenset(
    {
        "title",
        "summary",
        "description",
        "display_name",
        "contact_email",
        "contact_phone",
        "email",
        "phone",
        "filename",
        "storage_key",
        "content_type",
        "sha256_digest",
        "content",
        "bytes",
        "token",
    }
)


def record_legal_audit(
    workspace_id,
    actor_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    """Record strictly technical legal practice metadata within the caller transaction."""
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in LEGAL_AUDIT_ACTIONS:
        raise ValueError("Invalid legal audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Legal audit metadata must be a mapping.")
    for forbidden in _FORBIDDEN_LEGAL_AUDIT_KEYS:
        if forbidden in metadata:
            raise ValueError(f"Forbidden audit metadata key: {forbidden}")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


_FORBIDDEN_ORG_ASSIGNMENT_AUDIT_KEYS = frozenset(
    {
        "name",
        "display_name",
        "description",
        "email",
        "phone",
        "token",
    }
)


def record_org_assignment_audit(
    workspace_id,
    actor_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    """Record strictly PII-free organization assignment metadata within the caller transaction."""
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in ORG_ASSIGNMENT_AUDIT_ACTIONS:
        raise ValueError("Invalid organization assignment audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Organization assignment audit metadata must be a mapping.")
    for forbidden in _FORBIDDEN_ORG_ASSIGNMENT_AUDIT_KEYS:
        if forbidden in metadata:
            raise ValueError(f"Forbidden audit metadata key: {forbidden}")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


_FORBIDDEN_FREE_BUSY_AUDIT_KEYS = frozenset(
    {
        "name",
        "display_name",
        "description",
        "email",
        "phone",
        "token",
        "customer_id",
        "appointment_id",
    }
)


def record_free_busy_audit(
    workspace_id,
    actor_id,
    *,
    action,
    occurred_at,
    metadata,
    request_id,
):
    """Record strictly PII-free free/busy grant metadata within the caller transaction."""
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in FREE_BUSY_AUDIT_ACTIONS:
        raise ValueError("Invalid free/busy audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Free/busy audit metadata must be a mapping.")
    for forbidden in _FORBIDDEN_FREE_BUSY_AUDIT_KEYS:
        if forbidden in metadata:
            raise ValueError(f"Forbidden audit metadata key: {forbidden}")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error


def record_org_coordination_audit(
    workspace_id, actor_id, *, action, occurred_at, metadata, request_id
):
    """Record coordination metadata in the caller's transaction."""
    if not connection.in_atomic_block:
        raise RuntimeError("Audit recording requires a transaction.")
    if action not in ORG_COORDINATION_AUDIT_ACTIONS:
        raise ValueError("Invalid organization coordination audit action.")
    if not isinstance(metadata, dict):
        raise ValueError("Organization coordination audit metadata must be a mapping.")
    forbidden_keys = {
        "name",
        "display_name",
        "description",
        "email",
        "phone",
        "token",
        "notes",
        "customer_name",
    }
    if forbidden_keys.intersection(metadata):
        raise ValueError("Forbidden organization coordination audit metadata key.")
    try:
        WorkspaceAuditEntry.objects.create(
            workspace_id=workspace_id,
            action=action,
            actor_membership_id=actor_id,
            occurred_at=occurred_at,
            request_id=request_id,
            changed_fields=metadata,
        )
    except (DatabaseError, InterfaceError) as error:
        raise database_failure(error) from error
