import re
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from apps.billing.domain.errors import InvalidBillingInput
from apps.billing.domain.models import ComputedLineItem, LineItemInput, RecordTotals
from apps.billing.domain.transitions import (
    PAYABLE_REF_TYPES,
    RECORD_TYPE_PREFIXES,
    RECORD_TYPES,
)

MAX_MINOR_AMOUNT = 9_000_000_000_000_000  # well within signed 64-bit BigIntegerField
MAX_LINE_ITEMS = 100
MAX_DESCRIPTION_LENGTH = 200
MAX_TITLE_LENGTH = 160
ETAG_PATTERN = re.compile(r'^"([1-9][0-9]*)"$', re.ASCII)
CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$", re.ASCII)

ISO_4217_CURRENCIES = frozenset(
    {
        "AED",
        "AFN",
        "ALL",
        "AMD",
        "ANG",
        "AOA",
        "ARS",
        "AUD",
        "AWG",
        "AZN",
        "BAM",
        "BBD",
        "BDT",
        "BGN",
        "BHD",
        "BIF",
        "BMD",
        "BND",
        "BOB",
        "BRL",
        "BSD",
        "BTN",
        "BWP",
        "BYN",
        "BZD",
        "CAD",
        "CDF",
        "CHF",
        "CLP",
        "CNY",
        "COP",
        "CRC",
        "CUP",
        "CVE",
        "CZK",
        "DJF",
        "DKK",
        "DOP",
        "DZD",
        "EGP",
        "ERN",
        "ETB",
        "EUR",
        "FJD",
        "FKP",
        "GBP",
        "GEL",
        "GHS",
        "GIP",
        "GMD",
        "GNF",
        "GTQ",
        "GYD",
        "HKD",
        "HNL",
        "HTG",
        "HUF",
        "IDR",
        "ILS",
        "INR",
        "IQD",
        "IRR",
        "ISK",
        "JMD",
        "JOD",
        "JPY",
        "KES",
        "KGS",
        "KHR",
        "KMF",
        "KPW",
        "KRW",
        "KWD",
        "KYD",
        "KZT",
        "LAK",
        "LBP",
        "LKR",
        "LRD",
        "LSL",
        "LYD",
        "MAD",
        "MDL",
        "MGA",
        "MKD",
        "MMK",
        "MNT",
        "MOP",
        "MRU",
        "MUR",
        "MVR",
        "MWK",
        "MXN",
        "MYR",
        "MZN",
        "NAD",
        "NGN",
        "NIO",
        "NOK",
        "NPR",
        "NZD",
        "OMR",
        "PAB",
        "PEN",
        "PGK",
        "PHP",
        "PKR",
        "PLN",
        "PYG",
        "QAR",
        "RON",
        "RSD",
        "RUB",
        "RWF",
        "SAR",
        "SBD",
        "SCR",
        "SDG",
        "SEK",
        "SGD",
        "SHP",
        "SLE",
        "SOS",
        "SRD",
        "SSP",
        "STN",
        "SVC",
        "SYP",
        "SZL",
        "THB",
        "TJS",
        "TMT",
        "TND",
        "TOP",
        "TRY",
        "TTD",
        "TWD",
        "TZS",
        "UAH",
        "UGX",
        "USD",
        "UYU",
        "UZS",
        "VES",
        "VND",
        "VUV",
        "WST",
        "XAF",
        "XCD",
        "XOF",
        "XPF",
        "YER",
        "ZAR",
        "ZMW",
        "ZWL",
    }
)

CREATE_FIELDS = frozenset(
    {
        "record_type",
        "currency",
        "title_en",
        "title_ar",
        "tax_minor",
        "discount_minor",
        "customer_id",
        "branch_id",
        "department_id",
        "payable_ref_type",
        "payable_ref_id",
        "reference_record_id",
        "due_at",
        "line_items",
    }
)

PATCH_FIELDS = frozenset(
    {
        "title_en",
        "title_ar",
        "tax_minor",
        "discount_minor",
        "customer_id",
        "payable_ref_type",
        "payable_ref_id",
        "reference_record_id",
        "due_at",
        "line_items",
    }
)


def _require_int(value, field: str, *, minimum: int = 0, maximum: int = MAX_MINOR_AMOUNT) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidBillingInput([(field, "invalid")])
    if value < minimum or value > maximum:
        raise InvalidBillingInput([(field, "invalid")])
    return value


def validate_currency(currency: object) -> str:
    if not isinstance(currency, str):
        raise InvalidBillingInput([("currency", "invalid")])
    if not CURRENCY_PATTERN.fullmatch(currency) or currency not in ISO_4217_CURRENCIES:
        raise InvalidBillingInput([("currency", "invalid")])
    return currency


def validate_text(
    field: str,
    value: object,
    *,
    required: bool,
    maximum: int,
) -> str | None:
    if value is None:
        if required:
            raise InvalidBillingInput([(field, "required")])
        return None
    if not isinstance(value, str):
        raise InvalidBillingInput([(field, "invalid")])
    normalized = unicodedata.normalize("NFC", value).strip()
    if not normalized:
        if required:
            raise InvalidBillingInput([(field, "required")])
        return None
    if len(normalized) > maximum:
        raise InvalidBillingInput([(field, "invalid_length")])
    if any(
        char in "\r\n" or unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"}
        for char in normalized
    ):
        raise InvalidBillingInput([(field, "invalid")])
    return normalized


def validate_uuid(field: str, value: object, *, required: bool = False) -> UUID | None:
    if value is None:
        if required:
            raise InvalidBillingInput([(field, "required")])
        return None
    if isinstance(value, UUID):
        return value
    if not isinstance(value, str):
        raise InvalidBillingInput([(field, "invalid")])
    try:
        parsed = UUID(value)
    except (ValueError, TypeError, AttributeError) as error:
        raise InvalidBillingInput([(field, "invalid")]) from error
    if str(parsed) != value:
        raise InvalidBillingInput([(field, "invalid")])
    return parsed


def validate_due_at(value: object) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidBillingInput([("due_at", "invalid")])
    candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as error:
        raise InvalidBillingInput([("due_at", "invalid")]) from error
    if parsed.tzinfo is None:
        raise InvalidBillingInput([("due_at", "invalid")])
    return parsed.astimezone(UTC)


def calculate_line_total(quantity: int, unit_amount_minor: int) -> int:
    qty = _require_int(quantity, "quantity", minimum=1, maximum=1_000_000)
    unit = _require_int(unit_amount_minor, "unit_amount_minor", minimum=0)
    total = int(Decimal(qty) * Decimal(unit))
    if total > MAX_MINOR_AMOUNT:
        raise InvalidBillingInput([("line_items", "invalid")])
    return total


def calculate_record_totals(
    line_items: Sequence[LineItemInput],
    *,
    tax_minor: int = 0,
    discount_minor: int = 0,
) -> RecordTotals:
    if not line_items or len(line_items) > MAX_LINE_ITEMS:
        raise InvalidBillingInput([("line_items", "invalid")])
    tax = _require_int(tax_minor, "tax_minor", minimum=0)
    discount = _require_int(discount_minor, "discount_minor", minimum=0)
    computed: list[ComputedLineItem] = []
    subtotal_dec = Decimal(0)
    for index, item in enumerate(line_items):
        line_total = calculate_line_total(item.quantity, item.unit_amount_minor)
        subtotal_dec += Decimal(line_total)
        if subtotal_dec > MAX_MINOR_AMOUNT:
            raise InvalidBillingInput([("line_items", "invalid")])
        computed.append(
            ComputedLineItem(
                description=item.description,
                quantity=item.quantity,
                unit_amount_minor=item.unit_amount_minor,
                line_total_minor=line_total,
                sort_order=index,
                description_ar=item.description_ar,
            )
        )
    subtotal = int(subtotal_dec)
    total_dec = subtotal_dec + Decimal(tax) - Decimal(discount)
    if total_dec < 0:
        raise InvalidBillingInput([("discount_minor", "invalid")])
    if total_dec > MAX_MINOR_AMOUNT:
        raise InvalidBillingInput([("tax_minor", "invalid")])
    return RecordTotals(
        subtotal_minor=subtotal,
        tax_minor=tax,
        discount_minor=discount,
        total_minor=int(total_dec),
        line_items=tuple(computed),
    )


def compute_balance_due(total_minor: int, paid_minor: int) -> int:
    total = _require_int(total_minor, "total_minor", minimum=0)
    paid = _require_int(paid_minor, "paid_minor", minimum=0)
    return max(0, total - paid)


def format_invoice_number(record_type: str, year: int, sequence_number: int) -> str:
    prefix = RECORD_TYPE_PREFIXES.get(record_type)
    if prefix is None:
        raise InvalidBillingInput([("record_type", "invalid")])
    if isinstance(year, bool) or not isinstance(year, int) or year < 2000 or year > 9999:
        raise InvalidBillingInput([("year", "invalid")])
    if (
        isinstance(sequence_number, bool)
        or not isinstance(sequence_number, int)
        or sequence_number < 1
    ):
        raise InvalidBillingInput([("sequence_number", "invalid")])
    return f"{prefix}-{year:04d}-{sequence_number:06d}"


def validate_line_items(raw_items: object) -> list[LineItemInput]:
    if not isinstance(raw_items, list) or not raw_items or len(raw_items) > MAX_LINE_ITEMS:
        raise InvalidBillingInput([("line_items", "invalid")])
    allowed_keys = {"description", "description_ar", "quantity", "unit_amount_minor"}
    result: list[LineItemInput] = []
    for index, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            raise InvalidBillingInput([(f"line_items[{index}]", "invalid")])
        unknown = set(raw) - allowed_keys
        if unknown:
            raise InvalidBillingInput([(f"line_items[{index}]", "invalid")])
        description = validate_text(
            f"line_items[{index}].description",
            raw.get("description"),
            required=True,
            maximum=MAX_DESCRIPTION_LENGTH,
        )
        description_ar = validate_text(
            f"line_items[{index}].description_ar",
            raw.get("description_ar"),
            required=False,
            maximum=MAX_DESCRIPTION_LENGTH,
        )
        quantity = _require_int(
            raw.get("quantity"),
            f"line_items[{index}].quantity",
            minimum=1,
            maximum=1_000_000,
        )
        unit_amount_minor = _require_int(
            raw.get("unit_amount_minor"),
            f"line_items[{index}].unit_amount_minor",
            minimum=0,
        )
        result.append(
            LineItemInput(
                description=description,
                quantity=quantity,
                unit_amount_minor=unit_amount_minor,
                sort_order=index,
                description_ar=description_ar,
            )
        )
    return result


def validate_create_payload(raw: object) -> dict:
    if not isinstance(raw, dict):
        raise InvalidBillingInput([("body", "invalid")])
    unknown = set(raw) - CREATE_FIELDS
    if unknown:
        raise InvalidBillingInput([(field, "invalid") for field in sorted(unknown)])

    record_type = raw.get("record_type")
    if record_type not in RECORD_TYPES:
        raise InvalidBillingInput([("record_type", "invalid")])
    currency = validate_currency(raw.get("currency"))
    title_en = validate_text(
        "title_en", raw.get("title_en"), required=False, maximum=MAX_TITLE_LENGTH
    )
    title_ar = validate_text(
        "title_ar", raw.get("title_ar"), required=False, maximum=MAX_TITLE_LENGTH
    )
    tax_minor = _require_int(raw.get("tax_minor", 0), "tax_minor", minimum=0)
    discount_minor = _require_int(raw.get("discount_minor", 0), "discount_minor", minimum=0)
    customer_id = validate_uuid("customer_id", raw.get("customer_id"))
    branch_id = validate_uuid("branch_id", raw.get("branch_id"))
    department_id = validate_uuid("department_id", raw.get("department_id"))
    if department_id is not None and branch_id is None:
        raise InvalidBillingInput([("branch_id", "required")])
    payable_ref_type = raw.get("payable_ref_type")
    if payable_ref_type is not None and payable_ref_type not in PAYABLE_REF_TYPES:
        raise InvalidBillingInput([("payable_ref_type", "invalid")])
    payable_ref_id = validate_uuid("payable_ref_id", raw.get("payable_ref_id"))
    reference_record_id = validate_uuid("reference_record_id", raw.get("reference_record_id"))
    due_at = validate_due_at(raw.get("due_at"))
    line_items = validate_line_items(raw.get("line_items"))
    totals = calculate_record_totals(line_items, tax_minor=tax_minor, discount_minor=discount_minor)
    return {
        "record_type": record_type,
        "currency": currency,
        "title_en": title_en,
        "title_ar": title_ar,
        "customer_id": customer_id,
        "branch_id": branch_id,
        "department_id": department_id,
        "payable_ref_type": payable_ref_type,
        "payable_ref_id": payable_ref_id,
        "reference_record_id": reference_record_id,
        "due_at": due_at,
        "totals": totals,
    }


def validate_patch_payload(raw: object) -> dict:
    if not isinstance(raw, dict):
        raise InvalidBillingInput([("body", "invalid")])
    if not raw:
        raise InvalidBillingInput([("body", "invalid")])
    unknown = set(raw) - PATCH_FIELDS
    if unknown:
        raise InvalidBillingInput([(field, "invalid") for field in sorted(unknown)])
    parsed: dict = {}
    if "title_en" in raw:
        parsed["title_en"] = validate_text(
            "title_en", raw["title_en"], required=False, maximum=MAX_TITLE_LENGTH
        )
    if "title_ar" in raw:
        parsed["title_ar"] = validate_text(
            "title_ar", raw["title_ar"], required=False, maximum=MAX_TITLE_LENGTH
        )
    if "tax_minor" in raw:
        parsed["tax_minor"] = _require_int(raw["tax_minor"], "tax_minor", minimum=0)
    if "discount_minor" in raw:
        parsed["discount_minor"] = _require_int(raw["discount_minor"], "discount_minor", minimum=0)
    if "customer_id" in raw:
        parsed["customer_id"] = validate_uuid("customer_id", raw["customer_id"])
    if "payable_ref_type" in raw:
        value = raw["payable_ref_type"]
        if value is not None and value not in PAYABLE_REF_TYPES:
            raise InvalidBillingInput([("payable_ref_type", "invalid")])
        parsed["payable_ref_type"] = value
    if "payable_ref_id" in raw:
        parsed["payable_ref_id"] = validate_uuid("payable_ref_id", raw["payable_ref_id"])
    if "reference_record_id" in raw:
        parsed["reference_record_id"] = validate_uuid(
            "reference_record_id", raw["reference_record_id"]
        )
    if "due_at" in raw:
        parsed["due_at"] = validate_due_at(raw["due_at"])
    if "line_items" in raw:
        parsed["line_items"] = validate_line_items(raw["line_items"])
    return parsed


def format_etag(version: int) -> str:
    return f'"{version}"'


def parse_etag(value: object) -> int:
    if not isinstance(value, str):
        raise InvalidBillingInput([("if_match", "invalid")])
    match = ETAG_PATTERN.fullmatch(value.strip())
    if match is None:
        raise InvalidBillingInput([("if_match", "invalid")])
    return int(match.group(1))
