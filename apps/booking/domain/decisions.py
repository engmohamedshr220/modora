from datetime import datetime

DECISIONS = ("confirm", "decline")
TARGET_STATUS = {"confirm": "confirmed", "decline": "declined"}
VALID_STATUSES = (
    "requested",
    "confirmed",
    "checked_in",
    "completed",
    "no_show",
    "cancelled",
    "declined",
    "expired",
)


def validate_decision(
    status: str, approval_expires_at: datetime | None, now: datetime, decision: str
) -> str:
    if decision not in TARGET_STATUS:
        raise ValueError("decision")
    if status != "requested" or approval_expires_at is None or now >= approval_expires_at:
        raise ValueError("invalid_state_transition")
    return TARGET_STATUS[decision]


def validate_list_status(raw: str | None) -> str | None:
    if raw is None:
        return None
    if raw not in VALID_STATUSES:
        raise ValueError("status")
    return raw
