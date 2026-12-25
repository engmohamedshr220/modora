from django.conf import settings

from apps.identity.application.ports import Admission, DependencyUnavailable
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class RedisAdmission:
    def __init__(self, url, namespace):
        self.limiter = SharedRateLimiter(url, namespace, "identity.registration.limit")
        self.client = self.limiter.client
        self.namespace = namespace

    def key(self, scope, value):
        return self.limiter.key(scope, value)

    def _admit_budgets(self, budgets):
        try:
            decision = self.limiter.admit(None, budgets)
        except RateLimitUnavailable as error:
            raise DependencyUnavailable from error
        return Admission(allowed=decision.allowed, retry_after=decision.retry_after)

    def admit(self, operation, source, address):
        limits = settings.REGISTRATION_LIMITS
        if operation in ("request", "resend"):
            budgets = [
                (operation + ":source", source, *limits["send_operation_source"]),
                (operation + ":address", address, *limits["send_operation_address"]),
                ("send:source", source, *limits["send_source"]),
                ("send:address", address, *limits["send_address"]),
                ("cooldown", address, *limits["cooldown"]),
                ("send:global", "all", *limits["send_global"]),
            ]
        elif operation == "complete":
            budgets = [
                ("complete:source", source, *limits["complete_source"]),
                ("complete:address", address, *limits["complete_address"]),
                ("complete:global", "all", *limits["complete_global"]),
            ]
        elif operation == "signin":
            limits = settings.PLATFORM_SIGNIN_LIMITS
            budgets = [
                ("signin:source", source, *limits["source"]),
                ("signin:address", address, *limits["address"]),
                ("signin:global", "all", *limits["global"]),
            ]
        else:
            raise ValueError("Unknown operation")
        return self._admit_budgets(budgets)


def configured_admission():
    return RedisAdmission(settings.REGISTRATION_REDIS_URL, settings.REGISTRATION_RATE_NAMESPACE)


def configured_session_admission():
    return RedisAdmission(settings.REGISTRATION_REDIS_URL, settings.PLATFORM_SIGNIN_RATE_NAMESPACE)


class RecoveryAdmission(RedisAdmission):
    def admit(self, operation, source, address):
        limits = settings.PLATFORM_RECOVERY_LIMITS
        if operation in ("request", "resend"):
            budgets = [
                ("send:source", source, *limits["send_source"]),
                ("send:address", address, *limits["send_address"]),
                ("cooldown", address, *limits["cooldown"]),
                ("send:global", "all", *limits["send_global"]),
            ]
        elif operation == "complete":
            budgets = [
                ("complete:source", source, *limits["complete_source"]),
                ("complete:address", address, *limits["complete_address"]),
                ("complete:global", "all", *limits["complete_global"]),
            ]
        else:
            raise ValueError("Unknown operation")
        return self._admit_budgets(budgets)


def configured_recovery_admission():
    return RecoveryAdmission(
        settings.REGISTRATION_REDIS_URL, settings.PLATFORM_RECOVERY_RATE_NAMESPACE
    )
