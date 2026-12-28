import hashlib
import hmac
import re
import secrets
import unicodedata
from dataclasses import dataclass
from uuid import UUID

from apps.orders.domain.errors import InvalidOrdersInput

MAX_ORDER_ITEMS = 50
MAX_ITEM_QUANTITY = 999
MAX_GUEST_NAME_LENGTH = 120
MAX_GUEST_PHONE_LENGTH = 32
MAX_GUEST_EMAIL_LENGTH = 254
MAX_NOTES_LENGTH = 1000
MAX_CANCELLATION_REASON_LENGTH = 200
PHONE_PATTERN = re.compile(r"^[+0-9][0-9\s\-().]{4,31}$", re.ASCII)
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

PRIVATE_ORDER_FIELDS = frozenset(
    {
        "items",
        "customer_id",
        "guest_name",
        "guest_phone",
        "guest_email",
        "notes",
        "location_id",
        "branch_id",
        "department_id",
        "billing_record_id",
    }
)
PUBLIC_ORDER_FIELDS = frozenset(
    {
        "items",
        "guest_name",
        "guest_phone",
        "guest_email",
        "notes",
        "account_recovery",
    }
)


@dataclass(frozen=True)
class OrderItemRequest:
    menu_item_id: UUID
    quantity: int
    sort_order: int


@dataclass(frozen=True)
class MenuItemPricingSnapshot:
    menu_item_id: UUID
    name_en: str
    name_ar: str
    unit_price_minor: int
    currency: str


@dataclass(frozen=True)
class OrderLineSnapshot:
    menu_item_id: UUID
    name_en_snapshot: str
    name_ar_snapshot: str
    unit_price_minor_snapshot: int
    quantity: int
    line_total_minor: int
    currency: str
    sort_order: int


@dataclass(frozen=True)
class OrderTotals:
    currency: str
    subtotal_minor: int
    total_minor: int
    item_count: int
    line_items: tuple[OrderLineSnapshot, ...]


def format_order_number(year: int, sequence_number: int) -> str:
    if (
        isinstance(sequence_number, bool)
        or not isinstance(sequence_number, int)
        or sequence_number < 1
    ):
        raise ValueError("Sequence number must be a positive integer.")
    return f"ORD-{year:04d}-{sequence_number:06d}"


def generate_public_status_token() -> str:
    return secrets.token_urlsafe(32)


def hash_public_status_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def verify_public_status_token(raw_token: str | None, stored_digest: str | None) -> bool:
    if not raw_token or not isinstance(raw_token, str) or not stored_digest:
        return False
    candidate_digest = hash_public_status_token(raw_token)
    return hmac.compare_digest(candidate_digest, stored_digest)


def _has_forbidden_controls(value: str, *, allow_newlines: bool = False) -> bool:
    for ch in value:
        if allow_newlines and ch in ("\n", "\r", "\t"):
            continue
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs"):
            return True
    return False


def _clean_optional_text(
    raw: object,
    field: str,
    *,
    max_len: int,
    allow_newlines: bool = False,
) -> tuple[str | None, tuple[str, str] | None]:
    if raw is None:
        return "", None
    if not isinstance(raw, str):
        return None, (field, "invalid")
    normalized = unicodedata.normalize("NFC", raw).strip()
    if _has_forbidden_controls(normalized, allow_newlines=allow_newlines):
        return None, (field, "invalid")
    if len(normalized) > max_len:
        return None, (field, "invalid_length")
    return normalized, None


def _parse_uuid(raw: object) -> UUID | None:
    if not isinstance(raw, str):
        return None
    try:
        parsed = UUID(raw)
        if str(parsed) != raw:
            return None
    except ValueError:
        return None
    return parsed


def _parse_uuid_or_none(raw: object, field: str) -> tuple[UUID | None, tuple[str, str] | None]:
    if raw is None:
        return None, None
    parsed = _parse_uuid(raw)
    if parsed is None:
        return None, (field, "invalid")
    return parsed, None


def _validate_items(
    raw_items: object,
) -> tuple[tuple[OrderItemRequest, ...], list[tuple[str, str]]]:
    if not isinstance(raw_items, list) or not raw_items:
        return (), [("items", "required" if raw_items is None else "invalid")]
    if len(raw_items) > MAX_ORDER_ITEMS:
        return (), [("items", "invalid")]

    errors: list[tuple[str, str]] = []
    seen_ids: set[UUID] = set()
    items: list[OrderItemRequest] = []
    for index, entry in enumerate(raw_items):
        if not isinstance(entry, dict) or set(entry) != {"menu_item_id", "quantity"}:
            errors.append((f"items[{index}]", "invalid"))
            continue
        menu_item_id = _parse_uuid(entry["menu_item_id"])
        if menu_item_id is None:
            errors.append((f"items[{index}].menu_item_id", "invalid"))
            continue
        if menu_item_id in seen_ids:
            errors.append((f"items[{index}].menu_item_id", "invalid"))
            continue
        quantity = entry["quantity"]
        if (
            isinstance(quantity, bool)
            or not isinstance(quantity, int)
            or not 1 <= quantity <= MAX_ITEM_QUANTITY
        ):
            errors.append((f"items[{index}].quantity", "invalid"))
            continue
        seen_ids.add(menu_item_id)
        items.append(
            OrderItemRequest(
                menu_item_id=menu_item_id,
                quantity=quantity,
                sort_order=index,
            )
        )
    return tuple(items), errors


def _validate_contact_and_notes(
    raw_payload: dict,
    *,
    require_contact: bool,
) -> tuple[dict, list[tuple[str, str]]]:
    errors: list[tuple[str, str]] = []
    result: dict = {}

    guest_name, err = _clean_optional_text(
        raw_payload.get("guest_name", ""),
        "guest_name",
        max_len=MAX_GUEST_NAME_LENGTH,
    )
    if err:
        errors.append(err)
    elif require_contact and not guest_name:
        errors.append(("guest_name", "required"))
    else:
        result["guest_name"] = guest_name

    guest_phone, err = _clean_optional_text(
        raw_payload.get("guest_phone", ""),
        "guest_phone",
        max_len=MAX_GUEST_PHONE_LENGTH,
    )
    if err:
        errors.append(err)
    elif guest_phone and not PHONE_PATTERN.fullmatch(guest_phone):
        errors.append(("guest_phone", "invalid"))
    else:
        result["guest_phone"] = guest_phone

    guest_email, err = _clean_optional_text(
        raw_payload.get("guest_email", ""),
        "guest_email",
        max_len=MAX_GUEST_EMAIL_LENGTH,
    )
    if err:
        errors.append(err)
    elif guest_email and not EMAIL_PATTERN.fullmatch(guest_email):
        errors.append(("guest_email", "invalid"))
    else:
        result["guest_email"] = guest_email.lower() if guest_email else ""

    if require_contact and not result.get("guest_phone") and not result.get("guest_email"):
        errors.append(("guest_phone", "required"))

    notes, err = _clean_optional_text(
        raw_payload.get("notes", ""),
        "notes",
        max_len=MAX_NOTES_LENGTH,
        allow_newlines=True,
    )
    if err:
        errors.append(err)
    else:
        result["notes"] = notes

    return result, errors


def validate_private_order_payload(raw_payload: object) -> dict:
    if not isinstance(raw_payload, dict):
        raise InvalidOrdersInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    if set(raw_payload) - PRIVATE_ORDER_FIELDS:
        errors.append(("body", "invalid"))

    items, item_errors = _validate_items(raw_payload.get("items"))
    errors.extend(item_errors)

    contact, contact_errors = _validate_contact_and_notes(raw_payload, require_contact=False)
    errors.extend(contact_errors)

    parsed: dict = {"items": items, **contact}
    for field in ("customer_id", "location_id", "branch_id", "department_id", "billing_record_id"):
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


def validate_public_order_payload(raw_payload: object) -> dict:
    if not isinstance(raw_payload, dict):
        raise InvalidOrdersInput([("body", "invalid")])
    errors: list[tuple[str, str]] = []
    if set(raw_payload) - PUBLIC_ORDER_FIELDS:
        errors.append(("body", "invalid"))

    items, item_errors = _validate_items(raw_payload.get("items"))
    errors.extend(item_errors)

    contact, contact_errors = _validate_contact_and_notes(raw_payload, require_contact=True)
    errors.extend(contact_errors)
    account_recovery = raw_payload.get("account_recovery", False)
    if not isinstance(account_recovery, bool):
        errors.append(("account_recovery", "invalid"))

    if errors:
        raise InvalidOrdersInput(errors)
    return {"items": items, **contact, "account_recovery": account_recovery}


def validate_cancel_payload(raw_payload: object) -> str:
    if raw_payload is None:
        return ""
    if not isinstance(raw_payload, dict):
        raise InvalidOrdersInput([("body", "invalid")])
    if set(raw_payload) - {"reason"}:
        raise InvalidOrdersInput([("body", "invalid")])
    reason, err = _clean_optional_text(
        raw_payload.get("reason", ""),
        "reason",
        max_len=MAX_CANCELLATION_REASON_LENGTH,
    )
    if err:
        raise InvalidOrdersInput([err])
    return reason or ""


def calculate_order_totals(
    requested_items: tuple[OrderItemRequest, ...],
    snapshots_by_id: dict[UUID, MenuItemPricingSnapshot],
    workspace_currency: str,
) -> OrderTotals:
    if not requested_items:
        raise InvalidOrdersInput([("items", "required")])

    lines: list[OrderLineSnapshot] = []
    subtotal_minor = 0
    item_count = 0

    for req in requested_items:
        snap = snapshots_by_id.get(req.menu_item_id)
        if snap is None:
            raise InvalidOrdersInput([("items", "invalid")])
        if snap.currency != workspace_currency:
            raise InvalidOrdersInput([("currency", "invalid")])
        if (
            isinstance(snap.unit_price_minor, bool)
            or not isinstance(snap.unit_price_minor, int)
            or snap.unit_price_minor < 0
        ):
            raise InvalidOrdersInput([("price_minor", "invalid")])
        if (
            isinstance(req.quantity, bool)
            or not isinstance(req.quantity, int)
            or not 1 <= req.quantity <= MAX_ITEM_QUANTITY
        ):
            raise InvalidOrdersInput([("quantity", "invalid")])
        line_total_minor = snap.unit_price_minor * req.quantity
        subtotal_minor += line_total_minor
        item_count += req.quantity
        lines.append(
            OrderLineSnapshot(
                menu_item_id=snap.menu_item_id,
                name_en_snapshot=snap.name_en,
                name_ar_snapshot=snap.name_ar,
                unit_price_minor_snapshot=snap.unit_price_minor,
                quantity=req.quantity,
                line_total_minor=line_total_minor,
                currency=snap.currency,
                sort_order=req.sort_order,
            )
        )

    return OrderTotals(
        currency=workspace_currency,
        subtotal_minor=subtotal_minor,
        total_minor=subtotal_minor,
        item_count=item_count,
        line_items=tuple(lines),
    )
