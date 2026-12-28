"""Pure validation and state rules for organization scheduling."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from apps.booking.domain.resources import validate_resource_id_list


def _uuid(value):
    if not isinstance(value, str):
        raise ValueError("invalid")
    try:
        parsed = UUID(value)
    except ValueError as error:
        raise ValueError("invalid") from error
    if str(parsed) != value:
        raise ValueError("invalid")
    return parsed


def _instant(value):
    if not isinstance(value, str):
        raise ValueError("invalid")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.utcoffset() != timedelta(0):
            raise ValueError("invalid")
        return result.astimezone(UTC)
    except (ValueError, OverflowError) as error:
        raise ValueError("invalid") from error


def _validate(data, required, optional, uuid_fields, datetime_fields):
    if not isinstance(data, dict) or set(data) - set(required) - set(optional):
        return {}, [("body", "invalid")]
    result, errors = {}, []
    for field in required:
        if field not in data:
            errors.append((field, "required"))
    for field in uuid_fields:
        if field in data:
            try:
                result[field] = _uuid(data[field])
            except ValueError:
                errors.append((field, "invalid"))
    for field in datetime_fields:
        if field in data:
            try:
                result[field] = _instant(data[field])
            except ValueError:
                errors.append((field, "invalid"))
    if "resource_ids" in optional:
        try:
            result["resource_ids"] = validate_resource_id_list(data.get("resource_ids", []))
        except ValueError:
            errors.append(("resource_ids", "invalid"))
    return result, errors


def validate_transfer_body(data):
    result, errors = _validate(
        data,
        ("provider_id", "location_id", "starts_at"),
        ("resource_ids",),
        ("provider_id", "location_id"),
        ("starts_at",),
    )
    return ({}, errors) if errors else (result, [])


def validate_waitlist_create(data):
    result, errors = _validate(
        data,
        ("customer_id", "service_id", "location_id", "preferred_start", "preferred_end"),
        ("provider_id", "priority"),
        ("customer_id", "service_id", "location_id", "provider_id"),
        ("preferred_start", "preferred_end"),
    )
    if not isinstance(data, dict):
        return {}, errors
    priority = data.get("priority", "normal")
    if priority not in ("normal", "urgent"):
        errors.append(("priority", "invalid"))
    else:
        result["priority"] = priority
    if "preferred_start" in result and "preferred_end" in result:
        span = result["preferred_end"] - result["preferred_start"]
        if not timedelta(0) < span <= timedelta(days=30):
            errors.append(("preferred_end", "invalid"))
    return ({}, errors) if errors else (result, [])


def validate_waitlist_promote(data):
    result, errors = _validate(
        data, ("provider_id", "starts_at"), ("resource_ids",), ("provider_id",), ("starts_at",)
    )
    return ({}, errors) if errors else (result, [])


def can_transfer_status(status, approval_expires_at, now):
    return status == "confirmed" or (
        status == "requested" and approval_expires_at is not None and approval_expires_at > now
    )


def can_promote_waitlist(status):
    return status == "waiting"


def can_cancel_waitlist(status):
    return status == "waiting"
