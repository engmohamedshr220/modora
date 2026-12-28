from django.conf import settings

from apps.catalog.application.ports import Admission, Unavailable
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class _CatalogAdmission:
    def __init__(self, url, namespace, operation, limits_attr):
        self.limiter = SharedRateLimiter(url, namespace, operation)
        self.client = self.limiter.client
        self.namespace = namespace
        self.limits_attr = limits_attr

    def admit(self, action, account_id, workspace_id, source):
        limits = getattr(settings, self.limits_attr)[action]
        budgets = []
        for scope_name, limit, window in limits:
            if scope_name == "account_workspace":
                budgets.append((scope_name, f"{account_id}:{workspace_id}", limit, window))
            elif scope_name == "source":
                budgets.append((scope_name, source, limit, window))
        try:
            decision = self.limiter.admit(action, budgets)
        except RateLimitUnavailable as error:
            raise Unavailable from error
        return Admission(decision.allowed, decision.retry_after)


class ProfileAdmission(_CatalogAdmission):
    def __init__(self, url, namespace):
        super().__init__(url, namespace, "catalog.profile.limit", "CATALOG_PROFILE_LIMITS")


class LocationAdmission(_CatalogAdmission):
    def __init__(self, url, namespace):
        super().__init__(url, namespace, "catalog.locations.limit", "CATALOG_LOCATION_LIMITS")


class ServiceAdmission(_CatalogAdmission):
    def __init__(self, url, namespace):
        super().__init__(url, namespace, "catalog.services.limit", "CATALOG_SERVICE_LIMITS")


class ProviderAdmission(_CatalogAdmission):
    def __init__(self, url, namespace):
        super().__init__(url, namespace, "catalog.providers.limit", "CATALOG_PROVIDER_LIMITS")


class ResourceAdmission(_CatalogAdmission):
    def __init__(self, url, namespace):
        super().__init__(url, namespace, "catalog.resources.limit", "CATALOG_RESOURCE_LIMITS")


class PublicProfileAdmission:
    def __init__(self, url, namespace):
        self.limiter = SharedRateLimiter(url, namespace, "catalog.public_profile.limit")
        self.client = self.limiter.client
        self.namespace = namespace

    def admit(self, source):
        limits = settings.CATALOG_PUBLIC_PROFILE_LIMITS["read"]
        budgets = [(scope_name, source, limit, window) for scope_name, limit, window in limits]
        try:
            decision = self.limiter.admit(None, budgets)
        except RateLimitUnavailable as error:
            raise Unavailable from error
        return Admission(decision.allowed, decision.retry_after)
