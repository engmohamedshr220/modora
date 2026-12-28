from django.conf import settings

from apps.crm.application.ports import LeadAdmissionDecision, Unavailable
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class LeadAdmission:
    def __init__(self, url, namespace):
        self.limiter = SharedRateLimiter(url, namespace, "crm.leads.limit")

    def admit(self, action, actor_type, actor_id, workspace_id, source):
        budgets = [
            ("workspace", str(workspace_id), *settings.CRM_LIMITS[action][0][1:]),
            (
                "caller",
                f"{actor_type}:{actor_id}:{workspace_id}",
                *settings.CRM_LIMITS[action][1][1:],
            ),
            ("source", source, *settings.CRM_LIMITS[action][2][1:]),
        ]
        try:
            decision = self.limiter.admit(action, budgets)
        except RateLimitUnavailable as error:
            raise Unavailable from error
        return LeadAdmissionDecision(decision.allowed, decision.retry_after)
