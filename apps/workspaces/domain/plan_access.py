from apps.workspaces.domain.entitlements import (
    APPOINTMENT_BOOKING,
    CAPACITY_BOOKING,
    CRM,
    PROFESSIONAL_PROFILE,
    RESOURCE_MANAGEMENT,
    SERVICE_CATALOG,
    has_valid_unit_limit,
    is_known_module,
)

PLAN_TIER_STANDARD = "standard"
COMMERCIAL_STATUS_PENDING = "pending_p10"

KNOWN_MODULES = (
    PROFESSIONAL_PROFILE,
    SERVICE_CATALOG,
    APPOINTMENT_BOOKING,
    RESOURCE_MANAGEMENT,
    CAPACITY_BOOKING,
    CRM,
)

MODULE_LABELS = {
    PROFESSIONAL_PROFILE: {"en": "Professional Profile", "ar": "الملف المهني"},
    SERVICE_CATALOG: {"en": "Service Catalog", "ar": "كتالوج الخدمات"},
    APPOINTMENT_BOOKING: {"en": "Appointment Booking", "ar": "حجز المواعيد"},
    RESOURCE_MANAGEMENT: {"en": "Resource Management", "ar": "إدارة الموارد"},
    CAPACITY_BOOKING: {"en": "Capacity Booking", "ar": "حجز السعة والرحلات"},
    CRM: {"en": "Sales & CRM", "ar": "المبيعات وإدارة العملاء"},
}

NEAR_LIMIT_RATIO = 0.8


def evaluate_usage_status(
    *,
    is_enabled: bool,
    unit_limit: int | None,
    current_usage: int | None,
) -> str:
    if not is_enabled:
        return "disabled"
    if unit_limit is None:
        return "unlimited"
    usage = current_usage if current_usage is not None else 0
    if usage > unit_limit:
        return "over_limit"
    if usage == unit_limit:
        return "at_limit"
    if unit_limit > 0 and usage / unit_limit >= NEAR_LIMIT_RATIO:
        return "near_limit"
    return "ok"


def compute_remaining_units(*, is_enabled: bool, unit_limit: int | None, current_usage: int | None):
    if not is_enabled or unit_limit is None:
        return None
    usage = current_usage if current_usage is not None else 0
    return max(unit_limit - usage, 0)


def build_module_access_item(
    module_code: str,
    *,
    is_enabled: bool,
    unit_limit: int | None,
    current_usage: int | None = None,
) -> dict:
    if not is_known_module(module_code):
        raise ValueError(f"Unknown module code: {module_code}")
    if current_usage is not None and (type(current_usage) is not int or current_usage < 0):
        raise ValueError("Current usage must be a nonnegative integer.")
    if is_enabled and not has_valid_unit_limit(module_code, unit_limit):
        raise ValueError(f"Invalid unit limit for module {module_code}.")

    status = evaluate_usage_status(
        is_enabled=is_enabled,
        unit_limit=unit_limit,
        current_usage=current_usage,
    )
    remaining = compute_remaining_units(
        is_enabled=is_enabled,
        unit_limit=unit_limit,
        current_usage=current_usage,
    )
    limit_reached = status in ("at_limit", "over_limit")
    upgrade_needed = limit_reached or not is_enabled

    return {
        "module_code": module_code,
        "label": dict(MODULE_LABELS[module_code]),
        "is_enabled": bool(is_enabled),
        "unit_limit": unit_limit,
        "current_usage": current_usage if module_code == SERVICE_CATALOG else None,
        "remaining_units": remaining,
        "usage_status": status,
        "limit_reached": limit_reached,
        "upgrade_needed": upgrade_needed,
    }


def build_plan_access_snapshot(
    workspace_id: str,
    module_items: list[dict],
    *,
    plan_tier: str = PLAN_TIER_STANDARD,
    commercial_status: str = COMMERCIAL_STATUS_PENDING,
    version: str = "1",
) -> dict:
    ordered_by_code = {item["module_code"]: item for item in module_items}
    modules = [ordered_by_code[code] for code in KNOWN_MODULES if code in ordered_by_code]
    limit_reached = any(item["limit_reached"] for item in modules)
    upgrade_needed = any(item["upgrade_needed"] for item in modules)

    return {
        "workspace_id": str(workspace_id),
        "plan_tier": plan_tier,
        "commercial_status": commercial_status,
        "commercial_notice": {
            "en": "Commercial pricing, plans, and trial terms are pending P10.",
            "ar": "الأسعار والباقات وشروط الفترة التجريبية قيد التحديد في المرحلة P10.",
        },
        "version": str(version),
        "limit_reached": limit_reached,
        "upgrade_needed": upgrade_needed,
        "modules": modules,
    }
