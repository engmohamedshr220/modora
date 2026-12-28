import re
import unicodedata
from datetime import timedelta

READ = "workspace_settings:read"
WRITE = "workspace_settings:write"
CATALOG_READ = "catalog:read"
CATALOG_WRITE = "catalog:write"
CUSTOMERS_READ = "customers:read"
CUSTOMERS_WRITE = "customers:write"
BOOKING_POLICY_READ = "booking_policy:read"
BOOKING_POLICY_WRITE = "booking_policy:write"
APPOINTMENTS_READ = "appointments:read"
APPOINTMENTS_WRITE = "appointments:write"
MEMBERSHIPS_READ = "memberships:read"
MEMBERSHIPS_WRITE = "memberships:write"
BRANCHES_READ = "branches:read"
BRANCHES_WRITE = "branches:write"
CAPACITY_READ = "capacity:read"
CAPACITY_WRITE = "capacity:write"
WORKSPACE_METRICS_READ = "workspace_metrics:read"
CRM_READ = "crm:read"
CRM_WRITE = "crm:write"
DEALS_READ = "deals:read"
DEALS_WRITE = "deals:write"
PIPELINE_WRITE = "pipeline:write"
FOLLOW_UPS_READ = "follow_ups:read"
FOLLOW_UPS_WRITE = "follow_ups:write"
FOLLOW_UPS_COMPLETE = "follow_ups:complete"
BILLING_READ = "billing:read"
BILLING_WRITE = "billing:write"
PAYMENTS_READ = "payments:read"
PAYMENTS_WRITE = "payments:write"
PAYMENTS_REFUND = "payments:refund"
MENU_READ = "menu:read"
MENU_WRITE = "menu:write"
ORDERS_READ = "orders:read"
ORDERS_WRITE = "orders:write"
LEGAL_CASES_READ = "legal_cases:read"
LEGAL_CASES_WRITE = "legal_cases:write"
LEGAL_DOCUMENTS_READ = "legal_documents:read"
LEGAL_DOCUMENTS_WRITE = "legal_documents:write"
LEGAL_TASKS_READ = "legal_tasks:read"
LEGAL_TASKS_WRITE = "legal_tasks:write"
SCOPE_BITS = {
    READ: 1,
    WRITE: 2,
    CATALOG_READ: 4,
    CATALOG_WRITE: 8,
    CUSTOMERS_READ: 16,
    CUSTOMERS_WRITE: 32,
    BOOKING_POLICY_READ: 64,
    BOOKING_POLICY_WRITE: 128,
    APPOINTMENTS_READ: 256,
    APPOINTMENTS_WRITE: 512,
    MEMBERSHIPS_READ: 1024,
    MEMBERSHIPS_WRITE: 2048,
    BRANCHES_READ: 4096,
    BRANCHES_WRITE: 8192,
    CAPACITY_READ: 16384,
    CAPACITY_WRITE: 32768,
    WORKSPACE_METRICS_READ: 65536,
    CRM_READ: 131072,
    CRM_WRITE: 262144,
    DEALS_READ: 524288,
    DEALS_WRITE: 1048576,
    PIPELINE_WRITE: 2097152,
    FOLLOW_UPS_READ: 4194304,
    FOLLOW_UPS_WRITE: 8388608,
    FOLLOW_UPS_COMPLETE: 16777216,
    BILLING_READ: 33554432,
    BILLING_WRITE: 67108864,
    PAYMENTS_READ: 134217728,
    PAYMENTS_WRITE: 268435456,
    PAYMENTS_REFUND: 536870912,
    MENU_READ: 1073741824,
    MENU_WRITE: 2147483648,
    ORDERS_READ: 4294967296,
    ORDERS_WRITE: 8589934592,
    LEGAL_CASES_READ: 17179869184,
    LEGAL_CASES_WRITE: 34359738368,
    LEGAL_DOCUMENTS_READ: 68719476736,
    LEGAL_DOCUMENTS_WRITE: 137438953472,
    LEGAL_TASKS_READ: 274877906944,
    LEGAL_TASKS_WRITE: 549755813888,
}
LIFETIME = timedelta(days=90)
TOKEN_PATTERN = re.compile(r"mdc_[A-Za-z0-9_-]{43}", re.ASCII)


def normalize_label(value):
    if not isinstance(value, str):
        raise ValueError("Invalid label.")
    normalized = unicodedata.normalize("NFC", value)
    label = normalized.strip()
    if (
        not 1 <= len(label) <= 80
        or TOKEN_PATTERN.search(label)
        or any(unicodedata.category(char) in {"Cc", "Cf", "Cs"} for char in normalized)
    ):
        raise ValueError("Invalid label.")
    return label


def scope_mask(scopes):
    if not isinstance(scopes, list) or not 1 <= len(scopes) <= len(SCOPE_BITS):
        raise ValueError("Invalid scopes.")
    if any(not isinstance(scope, str) or scope not in SCOPE_BITS for scope in scopes):
        raise ValueError("Invalid scopes.")
    if len(set(scopes)) != len(scopes):
        raise ValueError("Invalid scopes.")
    return sum(SCOPE_BITS[scope] for scope in scopes)


def mask_scopes(mask):
    max_mask = sum(SCOPE_BITS.values())
    if not isinstance(mask, int) or isinstance(mask, bool) or not 1 <= mask <= max_mask:
        raise ValueError("Invalid scope mask.")
    return tuple(sorted(scope for scope, bit in SCOPE_BITS.items() if mask & bit))


def credential_status(revoked_at, expires_at, now):
    if revoked_at is not None:
        return "revoked"
    return "expired" if now >= expires_at else "active"
