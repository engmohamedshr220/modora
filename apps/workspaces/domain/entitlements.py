PROFESSIONAL_PROFILE = "professional_profile"
SERVICE_CATALOG = "service_catalog"
APPOINTMENT_BOOKING = "appointment_booking"
RESOURCE_MANAGEMENT = "resource_management"
CAPACITY_BOOKING = "capacity_booking"
CRM = "crm"
BILLING = "billing"
PAYMENTS = "payments"
ORDERS = "orders"
LEGAL = "legal"
MAX_UNIT_LIMIT = 2_147_483_647


def is_known_module(module_code):
    return module_code in (
        PROFESSIONAL_PROFILE,
        SERVICE_CATALOG,
        APPOINTMENT_BOOKING,
        RESOURCE_MANAGEMENT,
        CAPACITY_BOOKING,
        CRM,
        BILLING,
        PAYMENTS,
        ORDERS,
        LEGAL,
    )


def has_valid_unit_limit(module_code, unit_limit):
    if module_code in (
        PROFESSIONAL_PROFILE,
        APPOINTMENT_BOOKING,
        RESOURCE_MANAGEMENT,
        CAPACITY_BOOKING,
        CRM,
        BILLING,
        PAYMENTS,
        ORDERS,
        LEGAL,
    ):
        return unit_limit is None
    if module_code == SERVICE_CATALOG:
        return type(unit_limit) is int and 0 <= unit_limit <= MAX_UNIT_LIMIT
    return False


def validate_requested_units(requested_units):
    if type(requested_units) is not int or requested_units <= 0:
        raise ValueError("Requested units must be a positive integer.")


def exceeds_unit_limit(current_usage, requested_units, unit_limit):
    if type(current_usage) is not int or current_usage < 0:
        raise ValueError("Usage must be a nonnegative integer.")
    validate_requested_units(requested_units)
    return current_usage + requested_units > unit_limit
