import json
import re

from apps.workspaces.domain.entitlements import (
    PROFESSIONAL_PROFILE,
    SERVICE_CATALOG,
)

ONBOARDING_STEPS = (
    "profile",
    "locations",
    "services",
    "providers",
    "customers",
    "modules",
    "review",
)
DEFAULT_MODULES = (PROFESSIONAL_PROFILE, SERVICE_CATALOG)
PATCH_FIELDS = frozenset({"current_step", "selected_modules", "draft_payload"})
CONFIRM_FIELDS = frozenset({"selected_modules"})
ETAG_PATTERN = re.compile(r'^"v(0|[1-9]\d*)"$', re.ASCII)
MAX_DRAFT_PAYLOAD_BYTES = 8192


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


def validate_selected_modules(raw, *, require_non_empty: bool) -> list[str]:
    if not isinstance(raw, list):
        raise ValueError("invalid")
    if any(not isinstance(item, str) or item not in DEFAULT_MODULES for item in raw):
        raise ValueError("invalid")
    if len(set(raw)) != len(raw):
        raise ValueError("invalid")
    if require_non_empty and not raw:
        raise ValueError("required")
    return sorted(raw)


def validate_draft_payload(raw) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("invalid")
    encoded = json.dumps(raw, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    if len(encoded) > MAX_DRAFT_PAYLOAD_BYTES:
        raise ValueError("invalid_length")
    return raw


def validate_onboarding_patch(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - PATCH_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    if "current_step" in data:
        step = data["current_step"]
        if not isinstance(step, str) or step not in ONBOARDING_STEPS:
            errors.append(("current_step", "invalid"))
        else:
            normalized["current_step"] = step

    if "selected_modules" in data:
        try:
            normalized["selected_modules"] = validate_selected_modules(
                data["selected_modules"], require_non_empty=False
            )
        except ValueError as err:
            errors.append(("selected_modules", str(err)))

    if "draft_payload" in data:
        try:
            normalized["draft_payload"] = validate_draft_payload(data["draft_payload"])
        except ValueError as err:
            errors.append(("draft_payload", str(err)))

    return normalized, errors


def validate_onboarding_confirm(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or (set(data) - CONFIRM_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    if "selected_modules" in data:
        try:
            normalized["selected_modules"] = validate_selected_modules(
                data["selected_modules"], require_non_empty=True
            )
        except ValueError as err:
            errors.append(("selected_modules", str(err)))

    return normalized, errors
