from django.conf import settings
from django.utils.crypto import salted_hmac
from redis import Redis
from redis.exceptions import RedisError

from apps.identity.application.ports import Admission, DependencyUnavailable
from modora.redis_admission import ADMIT


class RedisAdmission:
    def __init__(self, url, namespace):
        self.client = Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
        self.namespace = namespace

    def key(self, scope, value):
        digest = salted_hmac("identity.registration.limit", value).hexdigest()
        return f"{self.namespace}:{scope}:{digest}"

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
        keys = [self.key(scope, value) for scope, value, _, _ in budgets]
        args = [number for _, _, limit, ttl in budgets for number in (limit, ttl)]
        try:
            retry = int(self.client.eval(ADMIT, len(keys), *keys, *args))
        except RedisError as error:
            raise DependencyUnavailable from error
        return Admission(allowed=not retry, retry_after=retry)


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
        keys = [self.key(scope, value) for scope, value, _, _ in budgets]
        args = [number for _, _, limit, ttl in budgets for number in (limit, ttl)]
        try:
            retry = int(self.client.eval(ADMIT, len(keys), *keys, *args))
        except RedisError as error:
            raise DependencyUnavailable from error
        return Admission(allowed=not retry, retry_after=retry)


def configured_recovery_admission():
    return RecoveryAdmission(
        settings.REGISTRATION_REDIS_URL, settings.PLATFORM_RECOVERY_RATE_NAMESPACE
    )
