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
