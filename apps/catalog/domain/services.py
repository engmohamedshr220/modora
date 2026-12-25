import re
from decimal import Decimal, InvalidOperation

from apps.catalog.domain.profile import validate_bilingual_text

BOOKING_MODELS = ("appointment", "capacity")
MIN_DURATION_MINUTES = 5
MAX_DURATION_MINUTES = 1440
MAX_NAME_LENGTH = 120
MAX_DESCRIPTION_LENGTH = 2000
CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$", re.ASCII)
MAX_PRICE = Decimal("9999999999.99")
PRICE_QUANTUM = Decimal("0.01")

CREATE_FIELDS = frozenset(
    {
        "name",
        "description",
        "booking_model",
        "duration_minutes",
        "price_amount",
        "currency",
        "is_active",
        "is_public",
    }
)
PATCH_FIELDS = CREATE_FIELDS


def validate_booking_model(raw) -> str:
    if not isinstance(raw, str) or raw not in BOOKING_MODELS:
        raise ValueError("invalid")
    return raw


def validate_duration_minutes(raw) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError("invalid")
    if not MIN_DURATION_MINUTES <= raw <= MAX_DURATION_MINUTES:
        raise ValueError("invalid")
    return raw


def validate_price_amount(raw) -> Decimal | None:
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (str, Decimal)):
        raise ValueError("invalid")
    if isinstance(raw, str) and (not raw or raw != raw.strip()):
        raise ValueError("invalid")
    try:
        value = Decimal(raw)
    except InvalidOperation as err:
        raise ValueError("invalid") from err
    if not value.is_finite() or value < Decimal("0") or value > MAX_PRICE:
        raise ValueError("invalid")
    exponent = value.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise ValueError("invalid")
    return value.quantize(PRICE_QUANTUM)


def validate_currency(raw) -> str:
    if not isinstance(raw, str) or not CURRENCY_PATTERN.fullmatch(raw):
        raise ValueError("invalid")
    return raw


def _validate_fields(data: dict, *, creating: bool) -> tuple[dict, list[tuple[str, str]]]:
    errors: list[tuple[str, str]] = []
    normalized: dict = {}

    if creating:
        for required_field in ("name", "duration_minutes", "currency"):
            if required_field not in data:
                errors.append((required_field, "required"))

    if "name" in data:
        try:
            normalized["name"] = validate_bilingual_text(
                data["name"], required=True, max_length=MAX_NAME_LENGTH
            )
        except ValueError as err:
            errors.append(("name", str(err)))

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

    if "booking_model" in data:
        try:
            normalized["booking_model"] = validate_booking_model(data["booking_model"])
        except ValueError as err:
            errors.append(("booking_model", str(err)))

    if "duration_minutes" in data:
        try:
            normalized["duration_minutes"] = validate_duration_minutes(data["duration_minutes"])
        except ValueError as err:
            errors.append(("duration_minutes", str(err)))

    if "price_amount" in data:
        try:
            normalized["price_amount"] = validate_price_amount(data["price_amount"])
        except ValueError as err:
            errors.append(("price_amount", str(err)))

    if "currency" in data:
        try:
            normalized["currency"] = validate_currency(data["currency"])
        except ValueError as err:
            errors.append(("currency", str(err)))

    for flag in ("is_active", "is_public"):
        if flag in data:
            if not isinstance(data[flag], bool):
                errors.append((flag, "invalid"))
            else:
                normalized[flag] = data[flag]

    return normalized, errors


def validate_service_create(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or (set(data) - CREATE_FIELDS):
        return {}, [("body", "invalid")]
    return _validate_fields(data, creating=True)


def validate_service_patch(data) -> tuple[dict, list[tuple[str, str]]]:
    if not isinstance(data, dict) or not data or (set(data) - PATCH_FIELDS):
        return {}, [("body", "invalid")]
    return _validate_fields(data, creating=False)
