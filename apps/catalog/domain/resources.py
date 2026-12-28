"""Pure domain rules for BookableResource (P7.01)."""

from __future__ import annotations

import re
from uuid import UUID

from apps.catalog.domain.profile import validate_bilingual_text

RESOURCE_TYPES = ("room", "court", "equipment", "chair", "bay", "table", "other")
RESOURCE_STATUSES = ("active", "inactive", "archived")
RESOURCE_ACTIONS = ("activate", "deactivate", "archive")

CODE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$", re.ASCII)
MAX_NAME_LENGTH = 120
MAX_DESCRIPTION_LENGTH = 500

CREATE_FIELDS = frozenset(
    {
        "location_id",
        "name",
        "code",
        "resource_type",
        "description",
        "branch_id",
        "department_id",
    }
)
PATCH_FIELDS = CREATE_FIELDS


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


def validate_resource_code(raw) -> str:
    if not isinstance(raw, str):
        raise ValueError("invalid")
    normalized = raw.strip().lower()
    if not CODE_PATTERN.fullmatch(normalized):
        raise ValueError("invalid")
    return normalized


def validate_resource_type(raw) -> str:
    if not isinstance(raw, str) or raw not in RESOURCE_TYPES:
        raise ValueError("invalid")
    return raw


def validate_resource_status_filter(raw) -> str:
    if not isinstance(raw, str) or raw not in RESOURCE_STATUSES:
        raise ValueError("invalid")
    return raw


def validate_resource_create(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - CREATE_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    for required_field in ("location_id", "name", "code", "resource_type"):
        if required_field not in data:
            errors.append((required_field, "required"))

    if "location_id" in data:
        try:
            normalized["location_id"] = _parse_canonical_uuid(data["location_id"], nullable=False)
        except ValueError as err:
            errors.append(("location_id", str(err)))

    if "name" in data:
        try:
            normalized["name"] = validate_bilingual_text(
                data["name"],
                required=True,
                max_length=MAX_NAME_LENGTH,
                allow_newlines=False,
            )
        except ValueError as err:
            errors.append(("name", str(err)))

    if "code" in data:
        try:
            normalized["code"] = validate_resource_code(data["code"])
        except ValueError as err:
            errors.append(("code", str(err)))

    if "resource_type" in data:
        try:
            normalized["resource_type"] = validate_resource_type(data["resource_type"])
        except ValueError as err:
            errors.append(("resource_type", str(err)))

    if "description" in data:
        try:
            normalized["description"] = validate_bilingual_text(
                data["description"],
                required=False,
                max_length=MAX_DESCRIPTION_LENGTH,
                allow_newlines=True,
            )
        except ValueError as err:
            errors.append(("description", str(err)))
    else:
        normalized["description"] = {}

    for scope_field in ("branch_id", "department_id"):
        if scope_field in data:
            try:
                normalized[scope_field] = _parse_canonical_uuid(data[scope_field], nullable=True)
            except ValueError as err:
                errors.append((scope_field, str(err)))

    if errors:
        return {}, errors
    return normalized, []


def validate_resource_patch(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - PATCH_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    if "location_id" in data:
        try:
            normalized["location_id"] = _parse_canonical_uuid(data["location_id"], nullable=False)
        except ValueError as err:
            errors.append(("location_id", str(err)))

    if "name" in data:
        try:
            normalized["name"] = validate_bilingual_text(
                data["name"],
                required=True,
                max_length=MAX_NAME_LENGTH,
                allow_newlines=False,
            )
        except ValueError as err:
            errors.append(("name", str(err)))

    if "code" in data:
        try:
            normalized["code"] = validate_resource_code(data["code"])
        except ValueError as err:
            errors.append(("code", str(err)))

    if "resource_type" in data:
        try:
            normalized["resource_type"] = validate_resource_type(data["resource_type"])
        except ValueError as err:
            errors.append(("resource_type", str(err)))

    if "description" in data:
        try:
            normalized["description"] = validate_bilingual_text(
                data["description"],
                required=False,
                max_length=MAX_DESCRIPTION_LENGTH,
                allow_newlines=True,
            )
        except ValueError as err:
            errors.append(("description", str(err)))

    for scope_field in ("branch_id", "department_id"):
        if scope_field in data:
            try:
                normalized[scope_field] = _parse_canonical_uuid(data[scope_field], nullable=True)
            except ValueError as err:
                errors.append((scope_field, str(err)))

    if errors:
        return {}, errors
    return normalized, []


def resolve_resource_scope(
    *,
    location_branch_id: UUID | None,
    location_department_id: UUID | None,
    explicit_branch_present: bool,
    explicit_branch_id: UUID | None,
    explicit_department_present: bool,
    explicit_department_id: UUID | None,
) -> tuple[UUID | None, UUID | None]:
    """Resolve and validate resource (branch_id, department_id) against its Location's scope.

    Raises ValueError("branch_id") or ValueError("department_id") on hierarchy or coherence mismatch.
    """
    res_branch = explicit_branch_id if explicit_branch_present else location_branch_id

    if explicit_department_present:
        res_dept = explicit_department_id
    elif explicit_branch_present and explicit_branch_id != location_branch_id:
        res_dept = None
    else:
        res_dept = location_department_id

    if res_dept is not None and res_branch is None:
        raise ValueError("department_id")

    if location_department_id is not None:
        if res_branch != location_branch_id:
            raise ValueError("branch_id")
        if res_dept != location_department_id:
            raise ValueError("department_id")
    elif location_branch_id is not None and res_branch != location_branch_id:
        raise ValueError("branch_id")

    return res_branch, res_dept


def next_resource_status(current_status: str, action: str) -> str:
    """Pure BookableResource lifecycle state machine."""
    if current_status not in RESOURCE_STATUSES or action not in RESOURCE_ACTIONS:
        raise ValueError("invalid_state_transition")
    if action == "deactivate":
        if current_status == "active":
            return "inactive"
        raise ValueError("invalid_state_transition")
    if action == "activate":
        if current_status == "inactive":
            return "active"
        raise ValueError("invalid_state_transition")
    if action == "archive":
        if current_status in ("active", "inactive"):
            return "archived"
        raise ValueError("invalid_state_transition")
    raise ValueError("invalid_state_transition")
