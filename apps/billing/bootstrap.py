from django.conf import settings

from apps.billing.application.authority import BillingAuthority
from apps.billing.application.billing_service import BillingService
from apps.billing.infrastructure.rate_limit import BillingRateLimiter
from apps.integrations.application.idempotency import IdempotencyService


def billing_service() -> BillingService:
    return BillingService(
        BillingAuthority(),
        BillingRateLimiter(settings.REGISTRATION_REDIS_URL, settings.BILLING_RATE_NAMESPACE),
        IdempotencyService(),
    )
