from apps.billing.domain.errors import InvalidBillingTransition

RECORD_TYPES = ("invoice", "receipt", "due", "credit_note")
RECORD_TYPE_PREFIXES = {
    "invoice": "INV",
    "receipt": "REC",
    "due": "DUE",
    "credit_note": "CRD",
}
BILLING_STATUSES = ("draft", "issued", "partially_paid", "paid", "void")
PAYABLE_REF_TYPES = ("appointment", "capacity_booking", "manual")
TERMINAL_STATUSES = frozenset({"paid", "void"})


def can_edit_draft(status: str) -> bool:
    return status == "draft"


def can_issue(status: str, total_minor: int, line_count: int) -> bool:
    return (
        status == "draft"
        and type(total_minor) is int
        and total_minor > 0
        and type(line_count) is int
        and line_count >= 1
    )


def can_void(status: str, paid_minor: int) -> bool:
    if type(paid_minor) is not int or paid_minor < 0:
        return False
    return status == "draft" or (status == "issued" and paid_minor == 0)


def next_status_after_settlement(status: str, total_minor: int, new_paid_minor: int) -> str:
    if status not in ("issued", "partially_paid"):
        raise InvalidBillingTransition(f"Cannot settle billing record in status '{status}'.")
    if (
        type(total_minor) is not int
        or total_minor <= 0
        or type(new_paid_minor) is not int
        or new_paid_minor < 0
        or new_paid_minor > total_minor
    ):
        raise InvalidBillingTransition("Invalid settlement totals.")
    if new_paid_minor == total_minor:
        return "paid"
    if new_paid_minor > 0:
        return "partially_paid"
    return "issued"


def can_apply_credit_note(original_status: str) -> bool:
    return original_status in ("issued", "partially_paid", "paid")
