from django.conf import settings

from apps.customers.application.ports import Admission, Unavailable
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class CustomerAdmission:
    def __init__(self, url, namespace):
        self.limiter = SharedRateLimiter(url, namespace, "customers.limit")
        self.client = self.limiter.client
        self.namespace = namespace

    def admit(self, action, account_id, workspace_id, source):
        limits = settings.CUSTOMERS_LIMITS[action]
        budgets = []
        for scope_name, limit, window in limits:
            if scope_name == "account_workspace":
                budgets.append((scope_name, f"{account_id}:{workspace_id}", limit, window))
            elif scope_name == "source":
                budgets.append((scope_name, source, limit, window))
        try:
            decision = self.limiter.admit(None, budgets)
        except RateLimitUnavailable as error:
            raise Unavailable from error
        return Admission(decision.allowed, decision.retry_after)
