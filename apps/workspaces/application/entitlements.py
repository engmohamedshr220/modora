from django.db import InterfaceError, OperationalError, connection
from django.db.transaction import TransactionManagementError

from apps.workspaces.application.database import database_failure
from apps.workspaces.application.ports import EntitlementRequired, PlanLimitReached
from apps.workspaces.domain.entitlements import (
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
