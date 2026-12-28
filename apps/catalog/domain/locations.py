from uuid import UUID
from zoneinfo import available_timezones

from apps.catalog.domain.profile import validate_bilingual_text

LOCATION_KINDS = ("physical", "virtual")
CREATE_FIELDS = frozenset(
    {
        "name",
        "kind",
        "time_zone",
        "address",
        "meeting_instructions",
        "is_active",
        "is_public",
        "branch_id",
        "department_id",
    }
)
PATCH_FIELDS = CREATE_FIELDS

MAX_NAME_LENGTH = 120
MAX_ADDRESS_LENGTH = 500
MAX_INSTRUCTIONS_LENGTH = 2000

_VALID_TIME_ZONES = frozenset(tz for tz in available_timezones() if tz != "localtime")


def validate_kind(raw) -> str:
    if not isinstance(raw, str) or raw not in LOCATION_KINDS:
        raise ValueError("invalid")
    return raw


def validate_time_zone(raw) -> str:
    if not isinstance(raw, str) or not raw or len(raw) > 64 or raw not in _VALID_TIME_ZONES:
        raise ValueError("invalid")
    return raw


def validate_optional_bilingual(
    raw, *, max_length: int, allow_newlines: bool = False
) -> dict[str, str] | None:
    if raw is None:
        return None
    cleaned = validate_bilingual_text(
        raw,
        required=False,
        max_length=max_length,
        allow_newlines=allow_newlines,
    )
    return cleaned or None


def _validate_fields(data: dict, *, creating: bool) -> tuple[dict, list[tuple[str, str]]]:
    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    if creating:
        for required_field in ("name", "kind", "time_zone"):
            if required_field not in data:
                errors.append((required_field, "required"))

    if "name" in data:
        try:
            normalized["name"] = validate_bilingual_text(
                data["name"], required=True, max_length=MAX_NAME_LENGTH
            )
        except ValueError as err:
            errors.append(("name", str(err)))

    if "kind" in data:
        try:
            normalized["kind"] = validate_kind(data["kind"])
        except ValueError as err:
            errors.append(("kind", str(err)))

    if "time_zone" in data:
        try:
            normalized["time_zone"] = validate_time_zone(data["time_zone"])
        except ValueError as err:
            errors.append(("time_zone", str(err)))

    if "address" in data:
        try:
            normalized["address"] = validate_optional_bilingual(
                data["address"], max_length=MAX_ADDRESS_LENGTH, allow_newlines=True
            )
        except ValueError as err:
            errors.append(("address", str(err)))

    if "meeting_instructions" in data:
        try:
            normalized["meeting_instructions"] = validate_optional_bilingual(
                data["meeting_instructions"],
                max_length=MAX_INSTRUCTIONS_LENGTH,
                allow_newlines=True,
            )
        except ValueError as err:
            errors.append(("meeting_instructions", str(err)))

    for flag in ("is_active", "is_public"):
        if flag in data:
            if not isinstance(data[flag], bool):
                errors.append((flag, "invalid"))
            else:
                normalized[flag] = data[flag]

    for scope_field in ("branch_id", "department_id"):
        if scope_field in data:
            raw_val = data[scope_field]
            if raw_val is None:
                normalized[scope_field] = None
            elif not isinstance(raw_val, str):
                errors.append((scope_field, "invalid"))
            else:
                try:
                    parsed = UUID(raw_val)
                    if str(parsed) != raw_val:
                        raise ValueError
                    normalized[scope_field] = parsed
                except ValueError:
                    errors.append((scope_field, "invalid"))

    if (
        creating
        and normalized.get("department_id") is not None
        and normalized.get("branch_id") is None
    ):
        errors.append(("department_id", "invalid"))

    return normalized, errors


def validate_location_create(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or (set(data) - CREATE_FIELDS):
        return {}, [("body", "invalid")]
    return _validate_fields(data, creating=True)


def validate_location_patch(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - PATCH_FIELDS):
        return {}, [("body", "invalid")]
    return _validate_fields(data, creating=False)
