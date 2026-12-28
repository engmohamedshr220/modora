"""Pure domain rules for capacity Occurrence scheduling and lifecycle (P8.01)."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime, timedelta
from uuid import UUID

LOCALES = ("ar", "en")
OCCURRENCE_STATUSES = ("scheduled", "closed", "cancelled")
OCCURRENCE_ACTIONS = ("close", "reopen", "cancel")

MIN_CAPACITY = 1
MAX_CAPACITY = 100_000
MIN_OCCURRENCE_DURATION = timedelta(minutes=1)
MAX_OCCURRENCE_DURATION = timedelta(days=30)
MAX_OCCURRENCE_RANGE = timedelta(days=93)

CODE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$", re.ASCII)
ETAG_PATTERN = re.compile(r'^"v([1-9]\d*)"$', re.ASCII)
TIMESTAMP_PATTERN = re.compile(
    r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.0+)?(Z|[+-]\d{2}:\d{2})$",
    re.ASCII,
)
MAX_TITLE_LENGTH = 120

CREATE_FIELDS = frozenset(
    {
        "service_id",
        "location_id",
        "provider_id",
        "title",
        "code",
        "starts_at",
        "ends_at",
        "total_capacity",
        "is_public",
        "branch_id",
        "department_id",
    }
)
PATCH_FIELDS = frozenset(
    {
        "location_id",
        "provider_id",
        "title",
        "code",
        "starts_at",
        "ends_at",
        "total_capacity",
        "is_public",
        "branch_id",
        "department_id",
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


def _has_disallowed_control_chars(value: str) -> bool:
    for ch in value:
        cat = unicodedata.category(ch)
        if cat in {"Cc", "Cf", "Cs"} and ch != "\t":
            return True
    return False


def _parse_canonical_uuid(raw, *, nullable: bool) -> UUID | None:
    if raw is None:
        if nullable:
            return None
        raise ValueError("required")
    if not isinstance(raw, str):
        raise ValueError("invalid")
    try:
        parsed = UUID(raw)
    except ValueError as error:
        raise ValueError("invalid") from error
    if str(parsed) != raw:
        raise ValueError("invalid")
    return parsed


def validate_occurrence_code(raw, *, nullable: bool = True) -> str | None:
    if raw is None:
        if nullable:
            return None
        raise ValueError("invalid")
    if not isinstance(raw, str):
        raise ValueError("invalid")
    normalized = raw.strip().lower()
    if not CODE_PATTERN.fullmatch(normalized):
        raise ValueError("invalid")
    return normalized


def validate_occurrence_title(raw) -> dict[str, str]:
    if not isinstance(raw, dict):
        raise ValueError("invalid")
    if set(raw) - set(LOCALES):
        raise ValueError("invalid")
    cleaned: dict[str, str] = {}
    for locale in LOCALES:
        if locale not in raw:
            continue
        val = raw[locale]
        if not isinstance(val, str):
            raise ValueError("invalid")
        normalized = unicodedata.normalize("NFC", val).strip()
        if any(ch in normalized for ch in ("\n", "\r")):
            raise ValueError("invalid")
        if _has_disallowed_control_chars(normalized):
            raise ValueError("invalid")
        if len(normalized) > MAX_TITLE_LENGTH:
            raise ValueError("invalid_length")
        if normalized:
            cleaned[locale] = normalized
    return cleaned


def validate_occurrence_capacity(raw) -> int:
    if type(raw) is not int:
        raise ValueError("invalid")
    if raw < MIN_CAPACITY or raw > MAX_CAPACITY:
        raise ValueError("invalid")
    return raw


def validate_occurrence_timestamp(raw, field: str = "starts_at") -> datetime:
    if not isinstance(raw, str):
        raise ValueError(field)
    match = TIMESTAMP_PATTERN.fullmatch(raw)
    if not match:
        raise ValueError(field)
    base, tz = match.group(1), match.group(2)
    iso = f"{base}+00:00" if tz == "Z" else f"{base}{tz}"
    try:
        parsed = datetime.fromisoformat(iso)
    except ValueError as error:
        raise ValueError(field) from error
    if parsed.tzinfo is None:
        raise ValueError(field)
    return parsed.astimezone(UTC)


def validate_occurrence_window(
    starts_at: datetime,
    ends_at: datetime,
    *,
    now: datetime | None = None,
    require_future_start: bool = False,
) -> None:
    if require_future_start and now is not None and starts_at <= now.astimezone(UTC):
        raise ValueError("starts_at")
    duration = ends_at - starts_at
    if duration < MIN_OCCURRENCE_DURATION or duration > MAX_OCCURRENCE_DURATION:
        raise ValueError("ends_at")


def validate_occurrence_range(
    starts_from: str | None, starts_to: str | None
) -> tuple[datetime | None, datetime | None]:
    if starts_from is None and starts_to is None:
        return None, None
    if starts_from is None or starts_to is None:
        raise ValueError("starts_range")
    parsed_from = validate_occurrence_timestamp(starts_from, "starts_from")
    parsed_to = validate_occurrence_timestamp(starts_to, "starts_to")
    if parsed_to <= parsed_from or (parsed_to - parsed_from) > MAX_OCCURRENCE_RANGE:
        raise ValueError("starts_range")
    return parsed_from, parsed_to


def validate_occurrence_status_filter(raw) -> str:
    if not isinstance(raw, str) or raw not in OCCURRENCE_STATUSES:
        raise ValueError("invalid")
    return raw


def _validate_common_fields(data: dict, *, normalized: dict, errors: list[tuple[str, str]]) -> None:
    if "location_id" in data:
        try:
            normalized["location_id"] = _parse_canonical_uuid(data["location_id"], nullable=False)
        except ValueError as err:
            errors.append(("location_id", str(err)))

    if "provider_id" in data:
        try:
            normalized["provider_id"] = _parse_canonical_uuid(data["provider_id"], nullable=True)
        except ValueError as err:
            errors.append(("provider_id", str(err)))

    if "title" in data:
        try:
            normalized["title"] = validate_occurrence_title(data["title"])
        except ValueError as err:
            errors.append(("title", str(err)))

    if "code" in data:
        try:
            normalized["code"] = validate_occurrence_code(data["code"], nullable=True)
        except ValueError as err:
            errors.append(("code", str(err)))

    if "starts_at" in data:
        try:
            normalized["starts_at"] = validate_occurrence_timestamp(data["starts_at"], "starts_at")
        except ValueError:
            errors.append(("starts_at", "invalid"))

    if "ends_at" in data:
        if data["ends_at"] is None:
            normalized["ends_at"] = None
        else:
            try:
                normalized["ends_at"] = validate_occurrence_timestamp(data["ends_at"], "ends_at")
            except ValueError:
                errors.append(("ends_at", "invalid"))

    if "total_capacity" in data:
        try:
            normalized["total_capacity"] = validate_occurrence_capacity(data["total_capacity"])
        except ValueError as err:
            errors.append(("total_capacity", str(err)))

    if "is_public" in data:
        if type(data["is_public"]) is not bool:
            errors.append(("is_public", "invalid"))
        else:
            normalized["is_public"] = data["is_public"]

    for scope_field in ("branch_id", "department_id"):
        if scope_field in data:
            try:
                normalized[scope_field] = _parse_canonical_uuid(data[scope_field], nullable=True)
            except ValueError as err:
                errors.append((scope_field, str(err)))


def validate_occurrence_create(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - CREATE_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    for required_field in ("service_id", "location_id", "starts_at", "total_capacity"):
        if required_field not in data:
            errors.append((required_field, "required"))

    if "service_id" in data:
        try:
            normalized["service_id"] = _parse_canonical_uuid(data["service_id"], nullable=False)
        except ValueError as err:
            errors.append(("service_id", str(err)))

    _validate_common_fields(data, normalized=normalized, errors=errors)

    if "provider_id" not in data:
        normalized["provider_id"] = None
    if "title" not in data:
        normalized["title"] = {}
    if "code" not in data:
        normalized["code"] = None
    if "ends_at" not in data:
        normalized["ends_at"] = None
    if "is_public" not in data:
        normalized["is_public"] = True

    if errors:
        return {}, errors
    return normalized, []


def validate_occurrence_patch(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - PATCH_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    _validate_common_fields(data, normalized=normalized, errors=errors)

    if "ends_at" in normalized and normalized["ends_at"] is None:
        errors.append(("ends_at", "invalid"))

    if errors:
        return {}, errors
    return normalized, []


def resolve_occurrence_scope(
    *,
    location_branch_id: UUID | None,
    location_department_id: UUID | None,
    explicit_branch_present: bool,
    explicit_branch_id: UUID | None,
    explicit_department_present: bool,
    explicit_department_id: UUID | None,
) -> tuple[UUID | None, UUID | None]:
    """Resolve and validate occurrence (branch_id, department_id) against its Location's scope.

    Raises ValueError("branch_id") or ValueError("department_id") on hierarchy or coherence mismatch.
    """
    occ_branch = explicit_branch_id if explicit_branch_present else location_branch_id

    if explicit_department_present:
        occ_dept = explicit_department_id
    elif explicit_branch_present and explicit_branch_id != location_branch_id:
        occ_dept = None
    else:
        occ_dept = location_department_id

    if occ_dept is not None and occ_branch is None:
        raise ValueError("department_id")

    if location_department_id is not None:
        if occ_branch != location_branch_id:
            raise ValueError("branch_id")
        if occ_dept != location_department_id:
            raise ValueError("department_id")
    elif location_branch_id is not None and occ_branch != location_branch_id:
        raise ValueError("branch_id")

    return occ_branch, occ_dept


def next_occurrence_status(current_status: str, action: str) -> str:
    """Pure Occurrence lifecycle state machine."""
    if current_status not in OCCURRENCE_STATUSES or action not in OCCURRENCE_ACTIONS:
        raise ValueError("invalid_state_transition")
    if action == "close":
        if current_status == "scheduled":
            return "closed"
        raise ValueError("invalid_state_transition")
    if action == "reopen":
        if current_status == "closed":
            return "scheduled"
        raise ValueError("invalid_state_transition")
    if action == "cancel":
        if current_status in ("scheduled", "closed"):
            return "cancelled"
        raise ValueError("invalid_state_transition")
    raise ValueError("invalid_state_transition")
