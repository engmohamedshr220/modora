"""Pure domain invariants, validation, HMAC verification, and state machines (stdlib only)."""

import hashlib
import hmac
import re
import unicodedata
from urllib.parse import urlparse
from uuid import uuid4

from apps.payments.domain.errors import (
    InvalidPaymentTransitionError,
    PaymentValidationError,
    RefundLimitExceededError,
    WebhookPayloadMismatchError,
)
from apps.payments.domain.gateway import SUPPORTED_PROVIDERS

ATTEMPT_STATUSES = ("pending", "succeeded", "failed", "unknown")
TERMINAL_ATTEMPT_STATUSES = frozenset({"succeeded", "failed"})
ALLOWED_ATTEMPT_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"succeeded", "failed", "unknown"}),
    "unknown": frozenset({"succeeded", "failed"}),
    "succeeded": frozenset(),
    "failed": frozenset(),
}

RECONCILIATION_STATUSES = ("none", "late_payment_review_required", "resolved")
RESOLUTION_CODES = ("manual_credit", "refunded", "other")
WEBHOOK_OUTCOMES = ("applied", "ignored_terminal", "late_payment_flagged", "rejected_mismatch")

REFUND_STATUSES = ("pending", "succeeded", "failed", "unknown")
TERMINAL_REFUND_STATUSES = frozenset({"succeeded", "failed"})
ALLOWED_REFUND_TRANSITIONS: dict[str, frozenset[str]] = {
    "pending": frozenset({"succeeded", "failed", "unknown"}),
    "unknown": frozenset({"succeeded", "failed"}),
    "succeeded": frozenset(),
    "failed": frozenset(),
}
REFUND_REASON_CODES = (
    "customer_request",
    "duplicate",
    "late_payment",
    "service_cancelled",
    "other",
)

_CURRENCY_RE = re.compile(r"^[A-Z]{3}$", re.ASCII)
_MERCHANT_REF_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$", re.ASCII)
_CREDENTIAL_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$", re.ASCII)
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$", re.ASCII)
_FORBIDDEN_CREDENTIAL_KEYS = frozenset(
    {"card_number", "pan", "cvv", "cvc", "pin", "track_data", "expiry"}
)
_MAX_AMOUNT_MINOR = 9_999_999_999_999
_MAX_RETURN_URL_LEN = 2048
_MAX_LABEL_LEN = 80
_MAX_SECRET_LEN = 256
_MIN_SECRET_LEN = 12


def make_internal_reference(prefix: str) -> str:
    if prefix not in ("pay", "ref"):
        raise ValueError("Invalid internal reference prefix.")
    return f"{prefix}_{uuid4().hex}"


def can_transition_attempt(current: str, target: str) -> bool:
    return target in ALLOWED_ATTEMPT_TRANSITIONS.get(current, frozenset())


def assert_attempt_transition(current: str, target: str) -> None:
    if not can_transition_attempt(current, target):
        raise InvalidPaymentTransitionError(
            f"Cannot transition payment attempt from '{current}' to '{target}'."
        )


def can_resolve_reconciliation(current: str) -> bool:
    return current == "late_payment_review_required"


def can_transition_refund(current: str, target: str) -> bool:
    return target in ALLOWED_REFUND_TRANSITIONS.get(current, frozenset())


def assert_refund_transition(current: str, target: str) -> None:
    if not can_transition_refund(current, target):
        raise InvalidPaymentTransitionError(
            f"Cannot transition refund from '{current}' to '{target}'."
        )


def validate_provider(value: object) -> str:
    if not isinstance(value, str) or value not in SUPPORTED_PROVIDERS:
        raise PaymentValidationError([("provider", "invalid")])
    return value


def validate_merchant_ref(value: object) -> str:
    if not isinstance(value, str) or not _MERCHANT_REF_RE.fullmatch(value):
        raise PaymentValidationError([("merchant_ref", "invalid")])
    return value


def validate_label(value: object) -> str:
    if not isinstance(value, str):
        raise PaymentValidationError([("label", "invalid")])
    normalized = unicodedata.normalize("NFC", value)
    if any(unicodedata.category(ch) in {"Cc", "Cf", "Cs"} for ch in normalized):
        raise PaymentValidationError([("label", "invalid")])
    cleaned = normalized.strip()
    if not 1 <= len(cleaned) <= _MAX_LABEL_LEN:
        raise PaymentValidationError([("label", "invalid_length")])
    return cleaned


def validate_currency(value: object, *, field: str = "currency") -> str:
    if not isinstance(value, str) or not _CURRENCY_RE.fullmatch(value):
        raise PaymentValidationError([(field, "invalid")])
    return value


def validate_amount_minor(
    value: object, *, field: str = "amount_minor", maximum: int | None = None
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PaymentValidationError([(field, "invalid")])
    if value <= 0 or value > _MAX_AMOUNT_MINOR:
        raise PaymentValidationError([(field, "invalid")])
    if maximum is not None and value > maximum:
        raise PaymentValidationError([(field, "invalid")])
    return value


def validate_checkout_amount(requested_minor: object | None, balance_due_minor: int) -> int:
    if isinstance(balance_due_minor, bool) or not isinstance(balance_due_minor, int):
        raise PaymentValidationError([("amount_minor", "invalid")])
    if balance_due_minor <= 0:
        raise InvalidPaymentTransitionError("Billing record has no remaining balance due.")
    if requested_minor is None:
        return balance_due_minor
    return validate_amount_minor(requested_minor, field="amount_minor", maximum=balance_due_minor)


def validate_refund_amount(
    requested_minor: object | None, captured_minor: int, already_reserved_minor: int
) -> int:
    if (
        isinstance(captured_minor, bool)
        or not isinstance(captured_minor, int)
        or captured_minor <= 0
    ):
        raise InvalidPaymentTransitionError("Payment attempt has no captured amount.")
    if (
        isinstance(already_reserved_minor, bool)
        or not isinstance(already_reserved_minor, int)
        or already_reserved_minor < 0
    ):
        raise ValueError("Invalid reserved refund total.")
    remaining = captured_minor - already_reserved_minor
    if remaining <= 0:
        raise RefundLimitExceededError("No refundable balance remains for this payment attempt.")
    if requested_minor is None:
        return remaining
    amount = validate_amount_minor(requested_minor, field="amount_minor")
    if amount > remaining:
        raise RefundLimitExceededError("Requested refund exceeds remaining refundable balance.")
    return amount


def validate_reason_code(value: object) -> str:
    if not isinstance(value, str) or value not in REFUND_REASON_CODES:
        raise PaymentValidationError([("reason_code", "invalid")])
    return value


def validate_resolution_code(value: object | None) -> str:
    if value is None:
        return "other"
    if not isinstance(value, str) or value not in RESOLUTION_CODES:
        raise PaymentValidationError([("resolution_code", "invalid")])
    return value


def validate_return_url(value: object | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value or len(value) > _MAX_RETURN_URL_LEN:
        raise PaymentValidationError([("return_url", "invalid")])
    if any(unicodedata.category(ch) in {"Cc", "Cf", "Cs"} for ch in value):
        raise PaymentValidationError([("return_url", "invalid")])
    parsed = urlparse(value)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise PaymentValidationError([("return_url", "invalid")])
    return value


def validate_credentials(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or not value or len(value) > 20:
        raise PaymentValidationError([("credentials", "invalid")])
    cleaned: dict[str, str] = {}
    for key, val in value.items():
        if not isinstance(key, str) or not _CREDENTIAL_KEY_RE.fullmatch(key):
            raise PaymentValidationError([("credentials", "invalid")])
        if key in _FORBIDDEN_CREDENTIAL_KEYS:
            raise PaymentValidationError([("credentials", "invalid")])
        if not isinstance(val, str) or not 1 <= len(val) <= 1024:
            raise PaymentValidationError([("credentials", "invalid")])
        if any(unicodedata.category(ch) in {"Cc", "Cf", "Cs"} for ch in val):
            raise PaymentValidationError([("credentials", "invalid")])
        cleaned[key] = val
    return cleaned


def validate_webhook_secret(value: object) -> str:
    if not isinstance(value, str):
        raise PaymentValidationError([("webhook_secret", "invalid")])
    if not _MIN_SECRET_LEN <= len(value) <= _MAX_SECRET_LEN:
        raise PaymentValidationError([("webhook_secret", "invalid_length")])
    if any(unicodedata.category(ch) in {"Cc", "Cf", "Cs"} for ch in value):
        raise PaymentValidationError([("webhook_secret", "invalid")])
    return value


def secret_prefix(secret: str) -> str:
    """Return a non-sensitive display prefix (never the full secret)."""
    if not isinstance(secret, str):
        return ""
    return secret[: min(8, max(0, len(secret) - 4))]


def sign_hmac_sha256(raw_body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_hmac_sha256_signature(raw_body: bytes, secret: str, signature_header: str) -> bool:
    if not isinstance(raw_body, (bytes, bytearray)) or not isinstance(secret, str) or not secret:
        return False
    if not isinstance(signature_header, str) or not signature_header.startswith("sha256="):
        return False
    provided_hex = signature_header[len("sha256=") :].strip().lower()
    if not _HEX64_RE.fullmatch(provided_hex):
        return False
    expected_hex = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected_hex, provided_hex)


def verify_webhook_against_attempt(
    *,
    attempt_provider: str,
    attempt_merchant_ref: str,
    attempt_amount_minor: int,
    attempt_currency: str,
    attempt_status: str,
    event_provider: str,
    event_merchant_ref: str,
    event_amount_minor: int,
    event_currency: str,
    event_status: str,
) -> str:
    """Verify immutable webhook invariants against the persisted PaymentAttempt.

    Returns:
        "apply" when the event can transition the attempt.
        "late_success" for verified success after a definitive failure.
        "ignored_terminal" for redundant or out-of-order terminal notifications.
    Raises:
        WebhookPayloadMismatchError when merchant/provider/amount/currency do not match.
    """
    if event_provider != attempt_provider or event_merchant_ref != attempt_merchant_ref:
        raise WebhookPayloadMismatchError("Webhook merchant or provider mismatch.")
    if (
        isinstance(event_amount_minor, bool)
        or not isinstance(event_amount_minor, int)
        or event_amount_minor != attempt_amount_minor
    ):
        raise WebhookPayloadMismatchError("Webhook amount mismatch.")
    if event_currency != attempt_currency:
        raise WebhookPayloadMismatchError("Webhook currency mismatch.")
    if event_status not in ("succeeded", "failed"):
        raise WebhookPayloadMismatchError("Unsupported webhook payment status.")
    if attempt_status == "failed" and event_status == "succeeded":
        return "late_success"
    if attempt_status in TERMINAL_ATTEMPT_STATUSES:
        return "ignored_terminal"
    assert_attempt_transition(attempt_status, event_status)
    return "apply"
