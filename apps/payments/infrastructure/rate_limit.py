"""Shared Redis rate limiting for payments APIs and public inbound webhooks."""

from django.conf import settings

from apps.payments.domain.errors import PaymentRateLimitedError, PaymentUnavailableError
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class PaymentRateLimiter:
    def __init__(self, url: str, namespace: str, webhook_namespace: str):
        self.limiter = SharedRateLimiter(url, namespace, "payments.api.limit")
        self.webhook_limiter = SharedRateLimiter(url, webhook_namespace, "payments.webhook.limit")

    def admit(self, action: str, *, actor_type: str, actor_id, workspace_id, source: str) -> None:
        rules = settings.PAYMENTS_LIMITS[action]
        values = {
            "workspace": str(workspace_id),
            "caller": f"{actor_type}:{actor_id}:{workspace_id}",
            "source": str(source),
        }
        budgets = [(scope, values[scope], limit, ttl) for scope, limit, ttl in rules]
        try:
            decision = self.limiter.admit(action, budgets)
        except RateLimitUnavailable as error:
            raise PaymentUnavailableError from error
        if not decision.allowed:
            raise PaymentRateLimitedError(decision.retry_after)

    def admit_webhook(self, *, source: str, config_id) -> None:
        rules = settings.PAYMENTS_LIMITS["webhook"]
        values = {
            "source": str(source),
            "config": str(config_id),
        }
        budgets = [(scope, values[scope], limit, ttl) for scope, limit, ttl in rules]
        try:
            decision = self.webhook_limiter.admit("webhook", budgets)
        except RateLimitUnavailable as error:
            raise PaymentUnavailableError from error
        if not decision.allowed:
            raise PaymentRateLimitedError(decision.retry_after)
