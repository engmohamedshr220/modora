"""Pure domain rules for audited support access and audit-log redaction."""

from __future__ import annotations

import base64
import json
import re
from datetime import datetime
from typing import Any
from uuid import UUID

from apps.workspaces.domain.audit import (
    BRANCH_ARCHIVED,
    BRANCH_CREATED,
    BRANCH_UPDATED,
    CAPACITY_BOOKING_CANCELLED,
    CAPACITY_BOOKING_CONFIRMED,
    CAPACITY_BOOKING_EXPIRED,
    CAPACITY_BOOKING_HELD,
    DEPARTMENT_ARCHIVED,
    DEPARTMENT_CREATED,
    DEPARTMENT_UPDATED,
    MEMBERSHIP_ACCEPTED,
    MEMBERSHIP_INVITATION_REVOKED,
    MEMBERSHIP_INVITED,
    MEMBERSHIP_REVOKED,
    MEMBERSHIP_SCOPE_UPDATED,
    OCCURRENCE_CANCELLED,
    OCCURRENCE_CAPACITY_CHANGED,
    OCCURRENCE_CLOSED,
    OCCURRENCE_CREATED,
    OCCURRENCE_REOPENED,
    OCCURRENCE_UPDATED,
    RESOURCE_ACTIVATED,
    RESOURCE_ARCHIVED,
    RESOURCE_CREATED,
    RESOURCE_DEACTIVATED,
    RESOURCE_UPDATED,
    WORKSPACE_CREATED,
    WORKSPACE_SETTINGS_UPDATED,
)

SUPPORT_ACCESS_INSPECTED = "workspace.support_inspected"

ALLOWED_AUDIT_ACTIONS = frozenset(
    {
        WORKSPACE_CREATED,
        WORKSPACE_SETTINGS_UPDATED,
        SUPPORT_ACCESS_INSPECTED,
        MEMBERSHIP_INVITED,
        MEMBERSHIP_INVITATION_REVOKED,
        MEMBERSHIP_ACCEPTED,
        MEMBERSHIP_REVOKED,
        MEMBERSHIP_SCOPE_UPDATED,
        BRANCH_CREATED,
        BRANCH_UPDATED,
        BRANCH_ARCHIVED,
        DEPARTMENT_CREATED,
        DEPARTMENT_UPDATED,
        DEPARTMENT_ARCHIVED,
        RESOURCE_CREATED,
        RESOURCE_UPDATED,
        RESOURCE_ACTIVATED,
        RESOURCE_DEACTIVATED,
        RESOURCE_ARCHIVED,
        OCCURRENCE_CREATED,
        OCCURRENCE_UPDATED,
        OCCURRENCE_CAPACITY_CHANGED,
        OCCURRENCE_CLOSED,
        OCCURRENCE_REOPENED,
        OCCURRENCE_CANCELLED,
        CAPACITY_BOOKING_HELD,
        CAPACITY_BOOKING_CONFIRMED,
        CAPACITY_BOOKING_CANCELLED,
        CAPACITY_BOOKING_EXPIRED,
    }
)

ALLOWED_INSPECTION_SCOPES = frozenset(
    {
        "workspace_settings",
        "entitlements",
        "audit_history",
        "onboarding_status",
    }
)

DEFAULT_PAGE_LIMIT = 25
MIN_PAGE_LIMIT = 1
MAX_PAGE_LIMIT = 100

MIN_REASON_LENGTH = 8
MAX_REASON_LENGTH = 500
MAX_CURSOR_LENGTH = 256
MAX_REDACT_DEPTH = 6

REDACTED = "[REDACTED]"

_SENSITIVE_KEY_TOKENS = (
    "token",
    "secret",
    "password",
    "passwd",
    "hash",
    "digest",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "session",
    "csrf",
    "signature",
    "private_key",
    "email",
    "phone",
    "mobile",
    "address",
    "card",
    "cvv",
    "pan",
    "iban",
    "ssn",
    "national_id",
)

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b")
_HEX_HASH_RE = re.compile(r"\b[0-9a-fA-F]{32,128}\b")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s\-()]{6,}\d)(?!\w)")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def _is_sensitive_key(key: str) -> bool:
    normalized = key.strip().lower().replace("-", "_")
    return any(token in normalized for token in _SENSITIVE_KEY_TOKENS)


def validate_audit_action(action: str | None) -> str | None:
    if action is None or action == "":
        return None
    if not isinstance(action, str) or action not in ALLOWED_AUDIT_ACTIONS:
        raise ValueError("Invalid audit action filter.")
    return action


def validate_inspection_scope(scope: Any) -> str:
    if not isinstance(scope, str) or scope not in ALLOWED_INSPECTION_SCOPES:
        raise ValueError("Invalid support inspection scope.")
    return scope


def validate_inspection_reason(reason: Any) -> str:
    if not isinstance(reason, str):
        raise ValueError("Inspection reason must be a string.")
    if _CONTROL_CHARS_RE.search(reason):
        raise ValueError("Inspection reason must not contain control characters.")
    cleaned = " ".join(reason.split())
    if len(cleaned) < MIN_REASON_LENGTH or len(cleaned) > MAX_REASON_LENGTH:
        raise ValueError(
            f"Inspection reason must be between {MIN_REASON_LENGTH} and {MAX_REASON_LENGTH} characters."
        )
    return cleaned


def normalize_page_limit(raw_limit: Any) -> int:
    if raw_limit is None or raw_limit == "":
        return DEFAULT_PAGE_LIMIT
    if isinstance(raw_limit, bool):
        raise ValueError("Page limit must be an integer.")
    try:
        value = int(raw_limit)
    except (TypeError, ValueError) as error:
        raise ValueError("Page limit must be an integer.") from error
    if value < MIN_PAGE_LIMIT or value > MAX_PAGE_LIMIT:
        raise ValueError(f"Page limit must be between {MIN_PAGE_LIMIT} and {MAX_PAGE_LIMIT}.")
    return value


def encode_audit_cursor(occurred_at: datetime, entry_id: UUID | str) -> str:
    payload = json.dumps(
        {"t": occurred_at.isoformat(), "id": str(entry_id)},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")


def decode_audit_cursor(cursor: str | None) -> tuple[datetime, UUID] | None:
    if cursor is None or cursor == "":
        return None
    if not isinstance(cursor, str) or len(cursor) > MAX_CURSOR_LENGTH:
        raise ValueError("Invalid pagination cursor.")
    padded = cursor + "=" * (-len(cursor) % 4)
    try:
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict) or set(data) != {"t", "id"}:
            raise ValueError
        ts = datetime.fromisoformat(data["t"])
        if ts.tzinfo is None:
            raise ValueError
        entry_id = UUID(data["id"])
        if str(entry_id) != data["id"]:
            raise ValueError
        return ts, entry_id
    except (ValueError, UnicodeError, TypeError) as error:
        raise ValueError("Invalid pagination cursor.") from error


def redact_text(value: str) -> str:
    cleaned = _BEARER_RE.sub(REDACTED, value)
    cleaned = _JWT_RE.sub(REDACTED, cleaned)
    cleaned = _EMAIL_RE.sub(REDACTED, cleaned)
    cleaned = _HEX_HASH_RE.sub(REDACTED, cleaned)
    return _PHONE_RE.sub(REDACTED, cleaned)


def redact_value(value: Any, *, _depth: int = 0) -> Any:
    if _depth >= MAX_REDACT_DEPTH:
        return REDACTED
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, list):
        return [redact_value(item, _depth=_depth + 1) for item in value]
    if isinstance(value, dict):
        return redact_mapping(value, _depth=_depth + 1)
    return redact_text(str(value))


def redact_mapping(mapping: dict[Any, Any], *, _depth: int = 0) -> dict[str, Any]:
    if _depth >= MAX_REDACT_DEPTH:
        return {"redacted": REDACTED}
    sanitized: dict[str, Any] = {}
    for key, val in mapping.items():
        key_str = str(key)
        if _is_sensitive_key(key_str):
            sanitized[key_str] = REDACTED
        else:
            sanitized[key_str] = redact_value(val, _depth=_depth + 1)
    return sanitized


def redact_audit_entry(
    *,
    entry_id: UUID | str,
    action: str,
    actor_membership_id: UUID | str,
    occurred_at: datetime,
    request_id: UUID | str | None,
    changed_fields: Any,
) -> dict[str, Any]:
    return {
        "id": str(entry_id),
        "action": action,
        "actor_membership_id": str(actor_membership_id),
        "occurred_at": occurred_at.isoformat(),
        "request_id": str(request_id) if request_id is not None else None,
        "changed_fields": redact_value(changed_fields),
    }


def build_support_summary(scope: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Return strictly allow-listed, non-PII summary fields for the given scope."""
    if scope == "workspace_settings":
        allowed = ("default_locale", "currency", "time_zone", "updated_at")
        summary = {k: redact_value(payload[k]) for k in allowed if k in payload}
        if "workspace_id" in payload:
            try:
                summary["workspace_id"] = str(UUID(str(payload["workspace_id"])))
            except ValueError:
                summary["workspace_id"] = REDACTED
        return summary
    if scope == "entitlements":
        modules = payload.get("modules", [])
        safe_modules = [
            {
                "module_code": str(item["module_code"]),
                "is_enabled": bool(item["is_enabled"]),
                "unit_limit": item.get("unit_limit"),
            }
            for item in modules
            if isinstance(item, dict) and "module_code" in item and "is_enabled" in item
        ]
        return {"workspace_id": str(payload["workspace_id"]), "modules": safe_modules}
    if scope == "audit_history":
        return {
            "workspace_id": str(payload["workspace_id"]),
            "entry_count": int(payload.get("entry_count", 0)),
            "latest_occurred_at": redact_value(payload.get("latest_occurred_at")),
        }
    if scope == "onboarding_status":
        return {
            "workspace_id": str(payload["workspace_id"]),
            "status": redact_value(payload.get("status")),
            "current_step": redact_value(payload.get("current_step")),
            "version": int(payload.get("version", 0)),
        }
    raise ValueError("Invalid support inspection scope.")
