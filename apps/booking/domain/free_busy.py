"""Pure domain rules for cross-workspace free/busy sharing grants (P13.02)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

GRANT_STATUSES = ("pending", "active", "revoked")
SUBJECT_TYPES = ("provider", "resource")
MAX_GRANT_LIFETIME_DAYS = 365
GRANT_CREATE_FIELDS = frozenset({"target_workspace_id", "subject_type", "subject_id", "expires_at"})


def _parse_canonical_uuid(raw) -> UUID:
    if not isinstance(raw, str):
        raise ValueError("invalid")
    parsed = UUID(raw)
    if str(parsed) != raw:
        raise ValueError("invalid")
    return parsed


def _parse_utc_timestamp(raw: str) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("invalid")
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("invalid")
    return parsed.astimezone(UTC)


def validate_grant_create(
    data,
    *,
    source_workspace_id: UUID,
    now: datetime,
) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or (set(data) - GRANT_CREATE_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    if "target_workspace_id" not in data:
        errors.append(("target_workspace_id", "required"))
    else:
        try:
            target_id = _parse_canonical_uuid(data["target_workspace_id"])
        except ValueError:
            errors.append(("target_workspace_id", "invalid"))
        else:
            if target_id == source_workspace_id:
                errors.append(("target_workspace_id", "invalid"))
            else:
                normalized["target_workspace_id"] = target_id

    if "subject_type" not in data:
        errors.append(("subject_type", "required"))
    elif not isinstance(data["subject_type"], str) or data["subject_type"] not in SUBJECT_TYPES:
        errors.append(("subject_type", "invalid"))
    else:
        normalized["subject_type"] = data["subject_type"]

    if "subject_id" not in data:
        errors.append(("subject_id", "required"))
    else:
        try:
            normalized["subject_id"] = _parse_canonical_uuid(data["subject_id"])
        except ValueError:
            errors.append(("subject_id", "invalid"))

    if "expires_at" not in data or data["expires_at"] is None:
        normalized["expires_at"] = None
    else:
        try:
            expires_at = _parse_utc_timestamp(data["expires_at"])
        except ValueError:
            errors.append(("expires_at", "invalid"))
        else:
            now_utc = now.astimezone(UTC)
            max_expiry = now_utc + timedelta(days=MAX_GRANT_LIFETIME_DAYS)
            if not (now_utc < expires_at <= max_expiry):
                errors.append(("expires_at", "invalid"))
            else:
                normalized["expires_at"] = expires_at

    return normalized, errors


def is_grant_effective(status: str, expires_at: datetime | None, now: datetime) -> bool:
    if status != "active":
        return False
    return expires_at is None or expires_at > now


def can_accept_grant(status: str, expires_at: datetime | None, now: datetime) -> bool:
    if status != "pending":
        return False
    return expires_at is None or expires_at > now


def can_revoke_grant(status: str) -> bool:
    return status in ("pending", "active")
