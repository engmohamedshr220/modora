from uuid import UUID

from apps.catalog.domain.profile import validate_bilingual_text

MAX_DISPLAY_NAME_LENGTH = 120
PROVIDER_CREATE_FIELDS = frozenset(
    {"display_name", "membership_id", "link_current_member", "is_active"}
)
PROVIDER_PATCH_FIELDS = frozenset({"display_name", "is_active"})
ASSIGNMENT_CREATE_FIELDS = frozenset({"provider_id", "service_id", "location_id"})
DEPARTMENT_ASSIGNMENT_CREATE_FIELDS = frozenset(
    {"provider_id", "branch_id", "department_id", "is_primary"}
)
DEPARTMENT_ASSIGNMENT_PATCH_FIELDS = frozenset({"is_primary"})


def parse_canonical_uuid(raw) -> UUID:
    if not isinstance(raw, str):
        raise ValueError("invalid")
    parsed = UUID(raw)
    if str(parsed) != raw:
        raise ValueError("invalid")
    return parsed


def validate_provider_create(
    data, *, allow_link_current_member: bool
) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or (set(data) - PROVIDER_CREATE_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    if "display_name" not in data:
        errors.append(("display_name", "required"))
    else:
        try:
            normalized["display_name"] = validate_bilingual_text(
                data["display_name"], required=True, max_length=MAX_DISPLAY_NAME_LENGTH
            )
        except ValueError as err:
            errors.append(("display_name", str(err)))

    if "link_current_member" in data:
        if (
            not isinstance(data["link_current_member"], bool)
            or data["link_current_member"]
            and not allow_link_current_member
        ):
            errors.append(("link_current_member", "invalid"))
        else:
            normalized["link_current_member"] = data["link_current_member"]

    if "membership_id" in data:
        if data["membership_id"] is None:
            normalized["membership_id"] = None
        else:
            try:
                normalized["membership_id"] = parse_canonical_uuid(data["membership_id"])
            except ValueError:
                errors.append(("membership_id", "invalid"))

    if normalized.get("link_current_member") and normalized.get("membership_id") is not None:
        errors.append(("body", "invalid"))

    if "is_active" in data:
        if not isinstance(data["is_active"], bool):
            errors.append(("is_active", "invalid"))
        else:
            normalized["is_active"] = data["is_active"]

    return normalized, errors


def validate_provider_patch(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - PROVIDER_PATCH_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    if "display_name" in data:
        try:
            normalized["display_name"] = validate_bilingual_text(
                data["display_name"], required=True, max_length=MAX_DISPLAY_NAME_LENGTH
            )
        except ValueError as err:
            errors.append(("display_name", str(err)))

    if "is_active" in data:
        if not isinstance(data["is_active"], bool):
            errors.append(("is_active", "invalid"))
        else:
            normalized["is_active"] = data["is_active"]

    return normalized, errors


def validate_assignment_create(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or (set(data) - ASSIGNMENT_CREATE_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}
    for field in ("provider_id", "service_id", "location_id"):
        if field not in data:
            errors.append((field, "required"))
            continue
        try:
            normalized[field] = parse_canonical_uuid(data[field])
        except ValueError:
            errors.append((field, "invalid"))
    return normalized, errors


def validate_department_assignment_create(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or (set(data) - DEPARTMENT_ASSIGNMENT_CREATE_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}
    for field in ("provider_id", "branch_id", "department_id"):
        if field not in data:
            errors.append((field, "required"))
            continue
        try:
            normalized[field] = parse_canonical_uuid(data[field])
        except ValueError:
            errors.append((field, "invalid"))

    if "is_primary" in data:
        if not isinstance(data["is_primary"], bool):
            errors.append(("is_primary", "invalid"))
        else:
            normalized["is_primary"] = data["is_primary"]
    else:
        normalized["is_primary"] = False

    return normalized, errors


def validate_department_assignment_patch(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - DEPARTMENT_ASSIGNMENT_PATCH_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}
    if "is_primary" not in data or not isinstance(data["is_primary"], bool):
        errors.append(("is_primary", "invalid"))
    else:
        normalized["is_primary"] = data["is_primary"]
    return normalized, errors
