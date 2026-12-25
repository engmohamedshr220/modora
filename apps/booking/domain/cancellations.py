from datetime import datetime

from apps.booking.domain.policies import public_change_allowed
from apps.booking.domain.rescheduling import validate_public_reschedule_identity


def validate_cancellation_eligibility(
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


__all__ = ["validate_cancellation_eligibility", "validate_public_reschedule_identity"]
