import re
import unicodedata
from uuid import UUID

from apps.legal.domain.errors import InvalidLegalInput
from apps.legal.domain.transitions import PARTY_ROLES

MAX_CASE_TITLE_LENGTH = 200
MAX_CASE_TYPE_LENGTH = 48
MAX_CASE_SUMMARY_LENGTH = 4000
MAX_PARTY_NAME_LENGTH = 160
MAX_EMAIL_LENGTH = 254
MAX_PHONE_LENGTH = 32

ETAG_PATTERN = re.compile(r'^"([1-9][0-9]*)"$', re.ASCII)
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_PATTERN = re.compile(r"^[0-9+().\-\s]{3,32}$", re.ASCII)

CREATE_CASE_FIELDS = frozenset(
    {"title", "case_type", "summary", "branch_id", "department_id", "lead_account_id"}
)
PATCH_CASE_FIELDS = CREATE_CASE_FIELDS

CREATE_PARTY_FIELDS = frozenset(
    {"party_role", "display_name", "customer_id", "contact_email", "contact_phone"}
)
PATCH_PARTY_FIELDS = CREATE_PARTY_FIELDS


def format_etag(version: int) -> str:
    return f'"{int(version)}"'


def parse_etag(raw: str | None) -> int:
    if not isinstance(raw, str):
        raise InvalidLegalInput([("if_match", "invalid")])
    match = ETAG_PATTERN.fullmatch(raw.strip())
    if not match:
        raise InvalidLegalInput([("if_match", "invalid")])
    value = int(match.group(1))
    if value < 1:
        raise InvalidLegalInput([("if_match", "invalid")])
    return value


def format_case_number(year: int, sequence_number: int) -> str:
    return f"CASE-{int(year):04d}-{int(sequence_number):06d}"


def has_forbidden_controls(value: str, *, allow_newlines: bool = False) -> bool:
    for ch in value:
        if allow_newlines and ch in ("\n", "\r", "\t"):
            continue
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs"):
            return True
    return False


def clean_text(
    raw: object,
    field: str,
    *,
    max_len: int,
    required: bool,
    allow_newlines: bool = False,
) -> tuple[str | None, tuple[str, str] | None]:
    if raw is None:
        if required:
            return None, (field, "required")
        return "", None
    if not isinstance(raw, str):
        return None, (field, "invalid")
    normalized = unicodedata.normalize("NFC", raw).strip()
    if has_forbidden_controls(normalized, allow_newlines=allow_newlines):
        return None, (field, "invalid")
    if required and not normalized:
        return None, (field, "required")
    if len(normalized) > max_len:
        return None, (field, "invalid_length")
    return normalized, None


def parse_uuid_or_none(raw: object, field: str) -> tuple[UUID | None, tuple[str, str] | None]:
    if raw is None:
        return None, None
    if not isinstance(raw, str):
        return None, (field, "invalid")
    try:
        parsed = UUID(raw)
        if str(parsed) != raw:
            raise ValueError
    except ValueError:
        return None, (field, "invalid")
    return parsed, None


def _clean_email(raw: object) -> tuple[str | None, tuple[str, str] | None]:
    value, err = clean_text(raw, "contact_email", max_len=MAX_EMAIL_LENGTH, required=False)
    if err:
        return None, err
    if value and not EMAIL_PATTERN.fullmatch(value):
        return None, ("contact_email", "invalid")
    return value, None


def _clean_phone(raw: object) -> tuple[str | None, tuple[str, str] | None]:
    value, err = clean_text(raw, "contact_phone", max_len=MAX_PHONE_LENGTH, required=False)
    if err:
        return None, err
    if value and not PHONE_PATTERN.fullmatch(value):
        return None, ("contact_phone", "invalid")
    return value, None


def validate_case_create(raw_payload: object) -> dict:
    if not isinstance(raw_payload, dict):
        raise InvalidLegalInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    if set(raw_payload) - CREATE_CASE_FIELDS:
        errors.append(("body", "invalid"))

    parsed: dict = {}
    if "title" not in raw_payload:
        errors.append(("title", "required"))
    else:
        val, err = clean_text(
            raw_payload["title"], "title", max_len=MAX_CASE_TITLE_LENGTH, required=True
        )
        if err:
            errors.append(err)
        else:
            parsed["title"] = val

    if "case_type" not in raw_payload:
        errors.append(("case_type", "required"))
    else:
        val, err = clean_text(
            raw_payload["case_type"], "case_type", max_len=MAX_CASE_TYPE_LENGTH, required=True
        )
        if err:
            errors.append(err)
        else:
            parsed["case_type"] = val.lower()

    summary, err = clean_text(
        raw_payload.get("summary", ""),
        "summary",
        max_len=MAX_CASE_SUMMARY_LENGTH,
        required=False,
        allow_newlines=True,
    )
    if err:
        errors.append(err)
    else:
        parsed["summary"] = summary

    for field in ("branch_id", "department_id", "lead_account_id"):
        val, err = parse_uuid_or_none(raw_payload.get(field), field)
        if err:
            errors.append(err)
        else:
            parsed[field] = val

    if parsed.get("department_id") is not None and parsed.get("branch_id") is None:
        errors.append(("department_id", "invalid"))

    if errors:
        raise InvalidLegalInput(errors)
    return parsed


def validate_case_patch(raw_payload: object) -> dict:
    if not isinstance(raw_payload, dict) or not raw_payload:
        raise InvalidLegalInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    if set(raw_payload) - PATCH_CASE_FIELDS:
        errors.append(("body", "invalid"))

    parsed: dict = {}
    if "title" in raw_payload:
        val, err = clean_text(
            raw_payload["title"], "title", max_len=MAX_CASE_TITLE_LENGTH, required=True
        )
        if err:
            errors.append(err)
        else:
            parsed["title"] = val

    if "case_type" in raw_payload:
        val, err = clean_text(
            raw_payload["case_type"], "case_type", max_len=MAX_CASE_TYPE_LENGTH, required=True
        )
        if err:
            errors.append(err)
        else:
            parsed["case_type"] = val.lower()

    if "summary" in raw_payload:
        val, err = clean_text(
            raw_payload["summary"],
            "summary",
            max_len=MAX_CASE_SUMMARY_LENGTH,
            required=False,
            allow_newlines=True,
        )
        if err:
            errors.append(err)
        else:
            parsed["summary"] = val

    for field in ("branch_id", "department_id", "lead_account_id"):
        if field in raw_payload:
            val, err = parse_uuid_or_none(raw_payload[field], field)
            if err:
                errors.append(err)
            else:
                parsed[field] = val

    if errors:
        raise InvalidLegalInput(errors)
    return parsed


def validate_party_create(raw_payload: object) -> dict:
    if not isinstance(raw_payload, dict):
        raise InvalidLegalInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    if set(raw_payload) - CREATE_PARTY_FIELDS:
        errors.append(("body", "invalid"))

    parsed: dict = {}
    party_role = raw_payload.get("party_role")
    if party_role is None:
        errors.append(("party_role", "required"))
    elif not isinstance(party_role, str) or party_role not in PARTY_ROLES:
        errors.append(("party_role", "invalid"))
    else:
        parsed["party_role"] = party_role

    if "display_name" not in raw_payload:
        errors.append(("display_name", "required"))
    else:
        val, err = clean_text(
            raw_payload["display_name"],
            "display_name",
            max_len=MAX_PARTY_NAME_LENGTH,
            required=True,
        )
        if err:
            errors.append(err)
        else:
            parsed["display_name"] = val

    customer_id, err = parse_uuid_or_none(raw_payload.get("customer_id"), "customer_id")
    if err:
        errors.append(err)
    else:
        parsed["customer_id"] = customer_id

    email, err = _clean_email(raw_payload.get("contact_email", ""))
    if err:
        errors.append(err)
    else:
        parsed["contact_email"] = email

    phone, err = _clean_phone(raw_payload.get("contact_phone", ""))
    if err:
        errors.append(err)
    else:
        parsed["contact_phone"] = phone

    if errors:
        raise InvalidLegalInput(errors)
    return parsed


def validate_party_patch(raw_payload: object) -> dict:
    if not isinstance(raw_payload, dict) or not raw_payload:
        raise InvalidLegalInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    if set(raw_payload) - PATCH_PARTY_FIELDS:
        errors.append(("body", "invalid"))

    parsed: dict = {}
    if "party_role" in raw_payload:
        party_role = raw_payload["party_role"]
        if not isinstance(party_role, str) or party_role not in PARTY_ROLES:
            errors.append(("party_role", "invalid"))
        else:
            parsed["party_role"] = party_role

    if "display_name" in raw_payload:
        val, err = clean_text(
            raw_payload["display_name"],
            "display_name",
            max_len=MAX_PARTY_NAME_LENGTH,
            required=True,
        )
        if err:
            errors.append(err)
        else:
            parsed["display_name"] = val

    if "customer_id" in raw_payload:
        val, err = parse_uuid_or_none(raw_payload["customer_id"], "customer_id")
        if err:
            errors.append(err)
        else:
            parsed["customer_id"] = val

    if "contact_email" in raw_payload:
        val, err = _clean_email(raw_payload["contact_email"])
        if err:
            errors.append(err)
        else:
            parsed["contact_email"] = val

    if "contact_phone" in raw_payload:
        val, err = _clean_phone(raw_payload["contact_phone"])
        if err:
            errors.append(err)
        else:
            parsed["contact_phone"] = val

    if errors:
        raise InvalidLegalInput(errors)
    return parsed
