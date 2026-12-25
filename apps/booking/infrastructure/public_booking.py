from hashlib import sha256
from json import dumps

from django.utils.crypto import salted_hmac
from django.views.decorators.debug import sensitive_variables

from apps.catalog.application.ports import Unavailable
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class PublicBookingAdmission:
    def __init__(self, redis_url, limits):
        self.limits = limits
        self.limiter = SharedRateLimiter(
            redis_url, "modora:booking:public:v1", "booking.public.limit"
        )

    def admit(self, action, source):
        budgets = [
            (scope, source, limit, duration) for scope, limit, duration in self.limits[action]
        ]
        try:
            return self.limiter.admit(action, budgets)
        except RateLimitUnavailable as error:
            raise Unavailable from error


@sensitive_variables("management_code")
def guest_access_digest(workspace_id, management_code):
    """Hash a high-entropy proof with a purpose and workspace-specific namespace."""
    return sha256(
        b"modora.booking.guest-management.v1\0"
        + workspace_id.bytes
        + bytes.fromhex(management_code)
    ).hexdigest()


@sensitive_variables("full_name", "email")
def public_contact_fingerprint(full_name, email):
    return salted_hmac(
        "modora.booking.public-contact.v1", dumps([full_name, email]), algorithm="sha256"
    ).hexdigest()
