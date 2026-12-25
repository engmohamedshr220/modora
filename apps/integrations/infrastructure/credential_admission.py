from django.conf import settings

from apps.integrations.application.credential_types import (
    CredentialAdmission,
    CredentialUnavailable,
)
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class CredentialRateLimits:
    def __init__(self, url):
        self.limiter = SharedRateLimiter(
            url, "modora:integrations:credentials:v1", "integrations.credentials.limit"
        )
        self.client = self.limiter.client

    def admit(self, group, **identifiers):
        budgets = [
            (scope, str(identifiers[scope]), limit, seconds)
            for scope, limit, seconds in settings.CREDENTIAL_LIMITS[group]
        ]
        try:
            decision = self.limiter.admit(group, budgets)
        except RateLimitUnavailable as error:
            raise CredentialUnavailable from error
        return CredentialAdmission(decision.allowed, decision.retry_after)
