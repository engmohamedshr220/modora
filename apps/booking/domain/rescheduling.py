import re
from datetime import datetime

from apps.booking.domain.policies import public_change_allowed

_GUEST_CODE = re.compile(r"[0-9a-f]{64}", re.ASCII)


def validate_reschedule_eligibility(
    status: str,
    starts_at: datetime,
    approval_expires_at: datetime | None,
    now: datetime,
    *,
    public: bool = False,
    cutoff_minutes: int | None = None,
) -> None:
    if status == "confirmed":
        if now >= starts_at:
            raise ValueError("invalid_state_transition")
    elif status == "requested":
        if approval_expires_at is None or now >= approval_expires_at or now >= starts_at:
            raise ValueError("invalid_state_transition")
    else:
        raise ValueError("invalid_state_transition")

    if public and not public_change_allowed(now, starts_at, cutoff_minutes):
        raise ValueError("invalid_state_transition")


def rescheduled_approval_deadline(
    status: str,
    approval_expires_at: datetime | None,
    new_starts_at: datetime,
) -> datetime | None:
    if status == "requested" and approval_expires_at is not None:
        return min(approval_expires_at, new_starts_at)
    return approval_expires_at


def validate_public_reschedule_identity(identity: str, management_code: str | None) -> None:
    if identity == "guest":
        if not isinstance(management_code, str) or not _GUEST_CODE.fullmatch(management_code):
            raise ValueError("management_code")
    elif identity == "account":
        if management_code is not None:
            raise ValueError("identity")
    else:
        raise ValueError("identity")
