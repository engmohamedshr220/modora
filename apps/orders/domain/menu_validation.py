import re
import unicodedata
from uuid import UUID

from apps.orders.domain.errors import InvalidOrdersInput

MAX_NAME_LENGTH = 160
MAX_DESCRIPTION_LENGTH = 1000
MAX_CATEGORY_LENGTH = 80
MAX_DISPLAY_ORDER = 2147483647
MAX_PRICE_MINOR = 999_999_999_999
CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$", re.ASCII)
ETAG_PATTERN = re.compile(r'^"([1-9][0-9]*)"$', re.ASCII)

CREATE_MENU_FIELDS = frozenset(
    {
        "name_en",
        "name_ar",
        "description_en",
        "description_ar",
        "category_en",
        "category_ar",
        "display_order",
        "price_minor",
        "currency",
        "is_available",
        "location_id",
        "branch_id",
        "department_id",
    }
)
PATCH_MENU_FIELDS = CREATE_MENU_FIELDS


def format_etag(version: int) -> str:
    return f'"{int(version)}"'


def parse_etag(raw: str | None) -> int:
    if not isinstance(raw, str):
        raise InvalidOrdersInput([("if_match", "invalid")])
    match = ETAG_PATTERN.fullmatch(raw.strip())
    if not match:
        raise InvalidOrdersInput([("if_match", "invalid")])
    value = int(match.group(1))
    if value < 1:
        raise InvalidOrdersInput([("if_match", "invalid")])
    return value


def _has_forbidden_controls(value: str, *, allow_newlines: bool = False) -> bool:
    for ch in value:
        if allow_newlines and ch in ("\n", "\r", "\t"):
            continue
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs"):
            return True
    return False


def _clean_text(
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
    if _has_forbidden_controls(normalized, allow_newlines=allow_newlines):
        return None, (field, "invalid")
    if required and not normalized:
        return None, (field, "required")
    if len(normalized) > max_len:
        return None, (field, "invalid_length")
    return normalized, None


def _parse_int(
    raw: object,
    field: str,
    *,
    minimum: int,
    maximum: int,
) -> tuple[int | None, tuple[str, str] | None]:
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None, (field, "invalid")
    if raw < minimum or raw > maximum:
        return None, (field, "invalid")
    return raw, None


def _parse_uuid_or_none(raw: object, field: str) -> tuple[UUID | None, tuple[str, str] | None]:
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


def _parse_currency(raw: object) -> tuple[str | None, tuple[str, str] | None]:
    if not isinstance(raw, str):
        return None, ("currency", "invalid")
    normalized = raw.strip().upper()
    if not CURRENCY_PATTERN.fullmatch(normalized):
        return None, ("currency", "invalid")
    return normalized, None


def validate_menu_item_create(raw_payload: object) -> dict:
    if not isinstance(raw_payload, dict):
        raise InvalidOrdersInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    extra = set(raw_payload) - CREATE_MENU_FIELDS
    if extra:
        errors.append(("body", "invalid"))

    parsed: dict = {}
    for field in ("name_en", "name_ar"):
        if field not in raw_payload:
            errors.append((field, "required"))
            continue
        value, err = _clean_text(raw_payload[field], field, max_len=MAX_NAME_LENGTH, required=True)
        if err:
            errors.append(err)
        else:
            parsed[field] = value

    for field in ("description_en", "description_ar"):
        value, err = _clean_text(
            raw_payload.get(field, ""),
            field,
            max_len=MAX_DESCRIPTION_LENGTH,
            required=False,
            allow_newlines=True,
        )
        if err:
            errors.append(err)
        else:
            parsed[field] = value

    for field in ("category_en", "category_ar"):
        value, err = _clean_text(
            raw_payload.get(field, ""),
            field,
            max_len=MAX_CATEGORY_LENGTH,
            required=False,
        )
        if err:
            errors.append(err)
        else:
            parsed[field] = value

    display_order, err = _parse_int(
        raw_payload.get("display_order", 0),
        "display_order",
        minimum=0,
        maximum=MAX_DISPLAY_ORDER,
    )
    if err:
        errors.append(err)
    else:
        parsed["display_order"] = display_order

    if "price_minor" not in raw_payload:
        errors.append(("price_minor", "required"))
    else:
        price_minor, err = _parse_int(
            raw_payload["price_minor"],
            "price_minor",
            minimum=0,
            maximum=MAX_PRICE_MINOR,
        )
        if err:
            errors.append(err)
        else:
            parsed["price_minor"] = price_minor

    if "currency" not in raw_payload:
        errors.append(("currency", "required"))
    else:
        currency, err = _parse_currency(raw_payload["currency"])
        if err:
            errors.append(err)
        else:
            parsed["currency"] = currency

    is_available = raw_payload.get("is_available", True)
    if not isinstance(is_available, bool):
        errors.append(("is_available", "invalid"))
    else:
        parsed["is_available"] = is_available

    for field in ("location_id", "branch_id", "department_id"):
        value, err = _parse_uuid_or_none(raw_payload.get(field), field)
        if err:
            errors.append(err)
        else:
            parsed[field] = value

    if parsed.get("department_id") is not None and parsed.get("branch_id") is None:
        errors.append(("department_id", "invalid"))

    if errors:
        raise InvalidOrdersInput(errors)
    return parsed


def validate_menu_item_patch(raw_payload: object) -> dict:
    if not isinstance(raw_payload, dict) or not raw_payload:
        raise InvalidOrdersInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    extra = set(raw_payload) - PATCH_MENU_FIELDS
    if extra:
        errors.append(("body", "invalid"))

    parsed: dict = {}
    for field in ("name_en", "name_ar"):
        if field in raw_payload:
            value, err = _clean_text(
                raw_payload[field], field, max_len=MAX_NAME_LENGTH, required=True
            )
            if err:
                errors.append(err)
            else:
                parsed[field] = value

    for field in ("description_en", "description_ar"):
        if field in raw_payload:
            value, err = _clean_text(
                raw_payload[field],
                field,
                max_len=MAX_DESCRIPTION_LENGTH,
                required=False,
                allow_newlines=True,
            )
            if err:
                errors.append(err)
            else:
                parsed[field] = value

    for field in ("category_en", "category_ar"):
        if field in raw_payload:
            value, err = _clean_text(
                raw_payload[field],
                field,
                max_len=MAX_CATEGORY_LENGTH,
                required=False,
            )
            if err:
                errors.append(err)
            else:
                parsed[field] = value

    if "display_order" in raw_payload:
        value, err = _parse_int(
            raw_payload["display_order"],
            "display_order",
            minimum=0,
            maximum=MAX_DISPLAY_ORDER,
        )
        if err:
            errors.append(err)
        else:
            parsed["display_order"] = value

    if "price_minor" in raw_payload:
        value, err = _parse_int(
            raw_payload["price_minor"],
            "price_minor",
            minimum=0,
            maximum=MAX_PRICE_MINOR,
        )
        if err:
            errors.append(err)
        else:
            parsed["price_minor"] = value

    if "currency" in raw_payload:
        value, err = _parse_currency(raw_payload["currency"])
        if err:
            errors.append(err)
        else:
            parsed["currency"] = value

    if "is_available" in raw_payload:
        raw_avail = raw_payload["is_available"]
        if not isinstance(raw_avail, bool):
            errors.append(("is_available", "invalid"))
        else:
            parsed["is_available"] = raw_avail

    for field in ("location_id", "branch_id", "department_id"):
        if field in raw_payload:
            value, err = _parse_uuid_or_none(raw_payload[field], field)
            if err:
                errors.append(err)
            else:
                parsed[field] = value

    if errors:
        raise InvalidOrdersInput(errors)
    return parsed
