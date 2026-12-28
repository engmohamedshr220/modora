from django.db import InterfaceError, OperationalError, connection, transaction
from django.db.transaction import TransactionManagementError

from apps.workspaces.application.database import database_failure
from apps.workspaces.application.permissions import lock_workspace
from apps.workspaces.application.ports import EntitlementRequired, PlanLimitReached
from apps.workspaces.domain.entitlements import (
    APPOINTMENT_BOOKING,
    BILLING,
    CAPACITY_BOOKING,
    CRM,
    LEGAL,
    ORDERS,
    PAYMENTS,
    RESOURCE_MANAGEMENT,
    SERVICE_CATALOG,
    exceeds_unit_limit,
    has_valid_unit_limit,
    is_known_module,
    validate_requested_units,
)
from apps.workspaces.models import WorkspaceEntitlement


def _require_grant(query, workspace_id, module_code):
    try:
        grant = query.filter(workspace_id=workspace_id, module_code=module_code).first()
    except (OperationalError, InterfaceError) as error:
        raise database_failure(error) from error
    if not grant or not grant.is_enabled or not has_valid_unit_limit(module_code, grant.unit_limit):
        raise EntitlementRequired
    return grant


def require_module_access(workspace_id, module_code):
    if not is_known_module(module_code):
        raise EntitlementRequired
    _require_grant(WorkspaceEntitlement.objects, workspace_id, module_code)


def require_crm_access(workspace_id):
    """Require the Sales CRM entitlement without exposing module codes to callers."""
    require_module_access(workspace_id, CRM)


def require_billing_access(workspace_id):
    """Require the Billing entitlement without exposing module codes to callers."""
    require_module_access(workspace_id, BILLING)


def require_payments_access(workspace_id):
    """Require the Payments entitlement without exposing module codes to callers."""
    require_module_access(workspace_id, PAYMENTS)


def require_orders_access(workspace_id):
    """Require the Orders entitlement without exposing module codes to callers."""
    require_module_access(workspace_id, ORDERS)


def require_legal_access(workspace_id):
    """Require the Legal Practice entitlement without exposing module codes to callers."""
    require_module_access(workspace_id, LEGAL)


def grant_appointment_booking(workspace_id):
    """Enable appointment booking for an existing workspace through an operator entry point."""
    with transaction.atomic():
        if not lock_workspace(workspace_id):
            return False
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=workspace_id,
            module_code=APPOINTMENT_BOOKING,
            defaults={"is_enabled": True, "unit_limit": None},
        )
    return True


def grant_resource_management(workspace_id):
    """Enable resource management for an existing workspace through an operator entry point."""
    with transaction.atomic():
        if not lock_workspace(workspace_id):
            return False
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=workspace_id,
            module_code=RESOURCE_MANAGEMENT,
            defaults={"is_enabled": True, "unit_limit": None},
        )
    return True


def grant_capacity_booking(workspace_id):
    """Enable capacity booking for an existing workspace through an operator entry point."""
    with transaction.atomic():
        if not lock_workspace(workspace_id):
            return False
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=workspace_id,
            module_code=CAPACITY_BOOKING,
            defaults={"is_enabled": True, "unit_limit": None},
        )
    return True


def grant_crm(workspace_id):
    """Enable CRM for an existing workspace through an operator entry point."""
    with transaction.atomic():
        if not lock_workspace(workspace_id):
            return False
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=workspace_id,
            module_code=CRM,
            defaults={"is_enabled": True, "unit_limit": None},
        )
    return True


def grant_billing(workspace_id):
    """Enable billing for an existing workspace through an operator entry point."""
    with transaction.atomic():
        if not lock_workspace(workspace_id):
            return False
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=workspace_id,
            module_code=BILLING,
            defaults={"is_enabled": True, "unit_limit": None},
        )
    return True


def grant_payments(workspace_id):
    """Enable payments for an existing workspace through an operator entry point."""
    with transaction.atomic():
        if not lock_workspace(workspace_id):
            return False
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=workspace_id,
            module_code=PAYMENTS,
            defaults={"is_enabled": True, "unit_limit": None},
        )
    return True


def grant_orders(workspace_id):
    """Enable orders for an existing workspace through an operator entry point."""
    with transaction.atomic():
        if not lock_workspace(workspace_id):
            return False
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=workspace_id,
            module_code=ORDERS,
            defaults={"is_enabled": True, "unit_limit": None},
        )
    return True


def grant_legal(workspace_id):
    """Enable legal practice for an existing workspace through an operator entry point."""
    with transaction.atomic():
        if not lock_workspace(workspace_id):
            return False
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=workspace_id,
            module_code=LEGAL,
            defaults={"is_enabled": True, "unit_limit": None},
        )
    return True


def require_module_capacity(workspace_id, module_code, *, requested_units, count_usage):
    if not connection.in_atomic_block:
        raise TransactionManagementError("Capacity checks require an active transaction.")
    if not is_known_module(module_code):
        raise EntitlementRequired
    if module_code != SERVICE_CATALOG:
        raise ValueError("Module has no capacity policy.")
    validate_requested_units(requested_units)
    grant = _require_grant(
        WorkspaceEntitlement.objects.select_for_update(), workspace_id, module_code
    )
    try:
        usage = count_usage(workspace_id)
    except (OperationalError, InterfaceError) as error:
        raise database_failure(error) from error
    if exceeds_unit_limit(usage, requested_units, grant.unit_limit):
        raise PlanLimitReached
