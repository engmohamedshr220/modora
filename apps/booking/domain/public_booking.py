import re
from uuid import UUID

from apps.booking.domain.policies import approval_deadline

_GUEST_CODE = re.compile(r"[0-9a-f]{64}", re.ASCII)


def validate_public_identity(identity, email, management_code):
    if identity == "guest":
        if not isinstance(management_code, str) or not _GUEST_CODE.fullmatch(management_code):
            raise ValueError("management_code")
    elif identity == "account":
        if email is not None or management_code is not None:
            raise ValueError("identity")
    else:
        raise ValueError("identity")


def validate_public_idempotency_key(key):
    try:
        parsed = UUID(key)
    except (TypeError, ValueError, AttributeError) as error:
        raise ValueError("idempotency_key") from error
    if parsed.version != 4 or str(parsed) != key:
        raise ValueError("idempotency_key")


def public_initial_state(policy, now, starts_at):
    if policy["approval_required"]:
        return "requested", approval_deadline(now, starts_at, policy["approval_timeout_minutes"])
    return "confirmed", None
