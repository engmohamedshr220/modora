import re
import unicodedata

POLICY_MODES = ("reuse_existing", "allow_distinct")
MATCH_FIELD_CHOICES = ("email", "phone")
LOCALES = ("ar", "en")
ETAG_PATTERN = re.compile(r'^"v(0|[1-9]\d*)"$', re.ASCII)
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", re.ASCII)
E164_PATTERN = re.compile(r"^\+[1-9]\d{6,14}$", re.ASCII)

MAX_FULL_NAME_LENGTH = 160
MAX_EMAIL_LENGTH = 254
MAX_PHONE_LENGTH = 32
MAX_NOTES_LENGTH = 2000

POLICY_PATCH_FIELDS = frozenset({"mode", "match_fields", "allow_guest_booking"})
CUSTOMER_CREATE_FIELDS = frozenset(
    {"full_name", "email", "phone", "preferred_locale", "notes", "is_active"}
)
CUSTOMER_PATCH_FIELDS = CUSTOMER_CREATE_FIELDS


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


def _has_control_chars(value: str, *, allow_newlines: bool = False) -> bool:
    for ch in value:
        cat = unicodedata.category(ch)
        if cat in {"Cc", "Cf", "Cs"} and not (allow_newlines and ch in ("\n", "\r", "\t")):
            return True
    return False


def normalize_full_name(raw) -> str:
    if not isinstance(raw, str):
        raise ValueError("invalid")
    normalized = unicodedata.normalize("NFC", raw).strip()
    if _has_control_chars(normalized):
        raise ValueError("invalid")
    if not normalized:
        raise ValueError("required")
    if len(normalized) > MAX_FULL_NAME_LENGTH:
        raise ValueError("invalid_length")
    return normalized


def normalize_email(raw) -> tuple[str | None, str | None]:
    if raw is None:
        return None, None
    if not isinstance(raw, str):
        raise ValueError("invalid")
    cleaned = unicodedata.normalize("NFC", raw).strip()
    if not cleaned:
        return None, None
    if len(cleaned) > MAX_EMAIL_LENGTH or _has_control_chars(cleaned):
        raise ValueError("invalid")
    lowered = cleaned.lower()
    if not EMAIL_PATTERN.fullmatch(lowered):
        raise ValueError("invalid")
    return cleaned, lowered


def normalize_phone(raw) -> tuple[str | None, str | None]:
    if raw is None:
        return None, None
    if not isinstance(raw, str):
        raise ValueError("invalid")
    cleaned = unicodedata.normalize("NFC", raw).strip()
    if not cleaned:
        return None, None
    if len(cleaned) > MAX_PHONE_LENGTH or _has_control_chars(cleaned):
        raise ValueError("invalid")
    compact = re.sub(r"[\s().-]+", "", cleaned)
    if not E164_PATTERN.fullmatch(compact):
        raise ValueError("invalid")
    return cleaned, compact


def validate_preferred_locale(raw) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or raw not in LOCALES:
        raise ValueError("invalid")
    return raw


def validate_notes(raw) -> str:
    if raw is None:
        return ""
    if not isinstance(raw, str):
        raise ValueError("invalid")
    normalized = unicodedata.normalize("NFC", raw).strip()
    if _has_control_chars(normalized, allow_newlines=True):
        raise ValueError("invalid")
    if len(normalized) > MAX_NOTES_LENGTH:
        raise ValueError("invalid_length")
    return normalized


def validate_policy_patch(data, *, current_mode: str, current_match_fields: list[str]):
    if not isinstance(data, dict) or not data or (set(data) - POLICY_PATCH_FIELDS):
        return {}, [("body", "invalid")]

    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    next_mode = current_mode
    if "mode" in data:
        if not isinstance(data["mode"], str) or data["mode"] not in POLICY_MODES:
            errors.append(("mode", "invalid"))
        else:
            next_mode = data["mode"]
            normalized["mode"] = next_mode

    next_match_fields = list(current_match_fields)
    if "match_fields" in data:
        raw_fields = data["match_fields"]
        if (
            not isinstance(raw_fields, list)
            or any(
                not isinstance(item, str) or item not in MATCH_FIELD_CHOICES for item in raw_fields
            )
            or len(set(raw_fields)) != len(raw_fields)
        ):
            errors.append(("match_fields", "invalid"))
        else:
            next_match_fields = sorted(raw_fields)
            normalized["match_fields"] = next_match_fields

    if (
        next_mode == "reuse_existing"
        and not next_match_fields
        and not any(f in ("mode", "match_fields") for f, _ in errors)
    ):
        errors.append(("match_fields", "required"))

    if "allow_guest_booking" in data:
        if not isinstance(data["allow_guest_booking"], bool):
            errors.append(("allow_guest_booking", "invalid"))
        else:
            normalized["allow_guest_booking"] = data["allow_guest_booking"]

    return normalized, errors


def _validate_customer_fields(data: dict, *, creating: bool) -> tuple[dict, list[tuple[str, str]]]:
    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    if creating and "full_name" not in data:
        errors.append(("full_name", "required"))

    if "full_name" in data:
        try:
            normalized["full_name"] = normalize_full_name(data["full_name"])
        except ValueError as err:
            errors.append(("full_name", str(err)))

    if "email" in data:
        try:
            raw_email, norm_email = normalize_email(data["email"])
            normalized["email"] = raw_email
            normalized["normalized_email"] = norm_email
        except ValueError as err:
            errors.append(("email", str(err)))

    if "phone" in data:
        try:
            raw_phone, norm_phone = normalize_phone(data["phone"])
            normalized["phone"] = raw_phone
            normalized["normalized_phone"] = norm_phone
        except ValueError as err:
            errors.append(("phone", str(err)))

    if "preferred_locale" in data:
        try:
            normalized["preferred_locale"] = validate_preferred_locale(data["preferred_locale"])
        except ValueError as err:
            errors.append(("preferred_locale", str(err)))

    if "notes" in data:
        try:
            normalized["notes"] = validate_notes(data["notes"])
        except ValueError as err:
            errors.append(("notes", str(err)))

    if "is_active" in data:
        if not isinstance(data["is_active"], bool):
            errors.append(("is_active", "invalid"))
        else:
            normalized["is_active"] = data["is_active"]

    return normalized, errors


def validate_customer_create(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or (set(data) - CUSTOMER_CREATE_FIELDS):
        return {}, [("body", "invalid")]
    return _validate_customer_fields(data, creating=True)


def validate_customer_patch(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - CUSTOMER_PATCH_FIELDS):
        return {}, [("body", "invalid")]
    return _validate_customer_fields(data, creating=False)
