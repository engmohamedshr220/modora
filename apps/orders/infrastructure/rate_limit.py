from django.conf import settings

from apps.orders.application.ports import OrdersAdmissionDecision
from apps.orders.domain.errors import OrdersUnavailable
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class OrdersRateLimiter:
    def __init__(self, url: str, namespace: str):
        self.limiter = SharedRateLimiter(url, namespace, "orders.private.limit")

    def admit(
        self,
        action: str,
        actor_type: str,
        actor_id,
        workspace_id,
        source: str,
    ) -> OrdersAdmissionDecision:
        limits = settings.ORDERS_LIMITS[action]
        budgets = [
            ("workspace", str(workspace_id), *limits[0][1:]),
            ("caller", f"{actor_type}:{actor_id}:{workspace_id}", *limits[1][1:]),
            ("source", source, *limits[2][1:]),
        ]
        try:
            decision = self.limiter.admit(action, budgets)
        except RateLimitUnavailable as error:
            raise OrdersUnavailable from error
        return OrdersAdmissionDecision(decision.allowed, decision.retry_after)


class PublicOrdersRateLimiter:
    def __init__(self, url: str, namespace: str):
        self.limiter = SharedRateLimiter(url, namespace, "orders.public.limit")

    def admit(
        self,
        action: str,
        source: str,
        *,
        workspace_id=None,
    ) -> OrdersAdmissionDecision:
        limits = settings.PUBLIC_ORDERS_LIMITS[action]
        budgets = []
        for entry in limits:
            kind, count, window = entry
            if kind == "source":
                budgets.append(("source", source, count, window))
            elif kind == "workspace" and workspace_id is not None:
                budgets.append(("workspace", str(workspace_id), count, window))
        try:
            decision = self.limiter.admit(action, budgets)
        except RateLimitUnavailable as error:
            raise OrdersUnavailable from error
        return OrdersAdmissionDecision(decision.allowed, decision.retry_after)
