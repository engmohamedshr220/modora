from django.conf import settings

from apps.crm.application.authority import DealAuthority, FollowUpAuthority, LeadAuthority
from apps.crm.application.leads import LeadService
from apps.crm.infrastructure.rate_limits import LeadAdmission
from apps.integrations.application.idempotency import IdempotencyService


def lead_service():
    return LeadService(
        LeadAuthority(),
        LeadAdmission(settings.REGISTRATION_REDIS_URL, settings.CRM_RATE_NAMESPACE),
        IdempotencyService(),
    )


def deal_service():
    from apps.crm.application.deals import DealService

    return DealService(
        DealAuthority(),
        LeadAdmission(settings.REGISTRATION_REDIS_URL, settings.CRM_RATE_NAMESPACE),
        IdempotencyService(),
    )


def pipeline_service():
    from apps.crm.application.pipeline import PipelineService

    return PipelineService(
        DealAuthority(),
        LeadAdmission(settings.REGISTRATION_REDIS_URL, settings.CRM_RATE_NAMESPACE),
        IdempotencyService(),
    )


def follow_up_service():
    from apps.crm.application.follow_ups import FollowUpService

    return FollowUpService(
        FollowUpAuthority(),
        LeadAdmission(settings.REGISTRATION_REDIS_URL, settings.CRM_RATE_NAMESPACE),
        IdempotencyService(),
    )
