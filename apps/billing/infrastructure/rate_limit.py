from django.conf import settings

from apps.billing.application.ports import BillingAdmissionDecision
from apps.billing.domain.errors import BillingUnavailable
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class BillingRateLimiter:
    def __init__(self, url: str, namespace: str):
        self.limiter = SharedRateLimiter(url, namespace, "billing.records.limit")

    def admit(
        self,
        action: str,
        actor_type: str,
        actor_id,
        workspace_id,
        source: str,
    ) -> BillingAdmissionDecision:
        limits = settings.BILLING_LIMITS[action]
        budgets = [
            ("workspace", str(workspace_id), *limits[0][1:]),
            ("caller", f"{actor_type}:{actor_id}:{workspace_id}", *limits[1][1:]),
            ("source", source, *limits[2][1:]),
        ]
        try:
            decision = self.limiter.admit(action, budgets)
        except RateLimitUnavailable as error:
            raise BillingUnavailable from error
        return BillingAdmissionDecision(decision.allowed, decision.retry_after)
