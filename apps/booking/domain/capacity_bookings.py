"""Pure domain rules for capacity holds and reservations (P8.02)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

CAPACITY_BOOKING_STATUSES = ("held", "confirmed", "expired", "cancelled")
CAPACITY_BOOKING_SOURCES = ("dashboard", "api", "public")
CAPACITY_BOOKING_ACTIONS = ("confirm", "cancel")
SYSTEM_ACTOR_ID = UUID(int=0)
ETAG_PATTERN = re.compile(r'^"v([1-9]\d*)"$', re.ASCII)

MIN_HOLD_QUANTITY = 1
MAX_HOLD_QUANTITY = 100_000
DEFAULT_HOLD_TTL_MINUTES = 15
MIN_HOLD_TTL_MINUTES = 1
MAX_HOLD_TTL_MINUTES = 1440

HOLD_CREATE_FIELDS = frozenset(
    {
        "occurrence_id",
        "customer_id",
        "quantity",
        "hold_ttl_minutes",
    }
)


def format_etag(version: int) -> str:
    return f'"v{version}"'


def parse_etag(raw: str):
    if not isinstance(raw, str):
        raise ValueError("if_match")
    if raw == "*":
        return "*"
    match = ETAG_PATTERN.fullmatch(raw)
    if not match:
        raise ValueError("if_match")
    return int(match.group(1))


def is_hold_expired(status: str, hold_expires_at: datetime | None, now: datetime) -> bool:
    if status != "held" or hold_expires_at is None:
        return False
    return hold_expires_at.astimezone(UTC) <= now.astimezone(UTC)


def can_confirm_hold(status: str, hold_expires_at: datetime | None, now: datetime) -> bool:
    return (
        status == "held"
        and hold_expires_at is not None
        and (hold_expires_at.astimezone(UTC) > now.astimezone(UTC))
    )


def can_cancel_booking(status: str, hold_expires_at: datetime | None, now: datetime) -> bool:
    if status == "confirmed":
        return True
    if status == "held":
        return hold_expires_at is not None and (
            hold_expires_at.astimezone(UTC) > now.astimezone(UTC)
        )
    return False


def _parse_canonical_uuid(raw) -> UUID:
    if not isinstance(raw, str):
        raise ValueError("invalid")
    try:
        parsed = UUID(raw)
    except ValueError as error:
        raise ValueError("invalid") from error
    if str(parsed) != raw:
        raise ValueError("invalid")
    return parsed


def validate_capacity_booking_status_filter(raw) -> str:
    if not isinstance(raw, str) or raw not in CAPACITY_BOOKING_STATUSES:
        raise ValueError("invalid")
    return raw


def validate_hold_create(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - HOLD_CREATE_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    for required_field in ("occurrence_id", "customer_id", "quantity"):
        if required_field not in data:
            errors.append((required_field, "required"))

    for uuid_field in ("occurrence_id", "customer_id"):
        if uuid_field in data:
            try:
                normalized[uuid_field] = _parse_canonical_uuid(data[uuid_field])
            except ValueError as err:
                errors.append((uuid_field, str(err)))

    if "quantity" in data:
        qty = data["quantity"]
        if type(qty) is not int or qty < MIN_HOLD_QUANTITY or qty > MAX_HOLD_QUANTITY:
            errors.append(("quantity", "invalid"))
        else:
            normalized["quantity"] = qty

    if "hold_ttl_minutes" in data:
        ttl = data["hold_ttl_minutes"]
        if type(ttl) is not int or ttl < MIN_HOLD_TTL_MINUTES or ttl > MAX_HOLD_TTL_MINUTES:
            errors.append(("hold_ttl_minutes", "invalid"))
        else:
            normalized["hold_ttl_minutes"] = ttl
    else:
        normalized["hold_ttl_minutes"] = DEFAULT_HOLD_TTL_MINUTES

    if errors:
        return {}, errors
    return normalized, []


def compute_hold_expiry(
    now: datetime,
    hold_ttl_minutes: int,
    occurrence_starts_at: datetime,
) -> datetime:
    now_utc = now.astimezone(UTC)
    starts_utc = occurrence_starts_at.astimezone(UTC)
    if starts_utc <= now_utc:
        raise ValueError("invalid_state_transition")
    if (
        type(hold_ttl_minutes) is not int
        or hold_ttl_minutes < MIN_HOLD_TTL_MINUTES
        or hold_ttl_minutes > MAX_HOLD_TTL_MINUTES
    ):
        raise ValueError("hold_ttl_minutes")
    candidate = now_utc + timedelta(minutes=hold_ttl_minutes)
    return min(candidate, starts_utc)
