from django.conf import settings

from apps.workspaces.application.ports import Admission, Unavailable
from modora.redis_admission import RateLimitUnavailable, SharedRateLimiter


class WorkspaceAdmission:
    def __init__(self, url, namespace):
        self.limiter = SharedRateLimiter(url, namespace, "workspace.provision.limit")
        self.client = self.limiter.client
        self.namespace = namespace

    def admit(self, account_id, source):
        budgets = [
            ("account", str(account_id), *settings.WORKSPACE_CREATE_LIMITS["account"]),
            ("source", source, *settings.WORKSPACE_CREATE_LIMITS["source"]),
        ]
        try:
            decision = self.limiter.admit(None, budgets)
        except RateLimitUnavailable as error:
            raise Unavailable from error
        return Admission(decision.allowed, decision.retry_after)


class SettingsAdmission:
    def __init__(self, url, namespace):
        self.limiter = SharedRateLimiter(url, namespace, "workspace.settings.limit")
        self.client = self.limiter.client
        self.namespace = namespace

    def admit(self, account_id, workspace_id, source):
        budgets = [
            (
                "account_workspace",
                f"{account_id}:{workspace_id}",
                *settings.WORKSPACE_SETTINGS_LIMITS["account_workspace"],
            ),
            ("source", source, *settings.WORKSPACE_SETTINGS_LIMITS["source"]),
        ]
        try:
            decision = self.limiter.admit(None, budgets)
        except RateLimitUnavailable as error:
            raise Unavailable from error
        return Admission(decision.allowed, decision.retry_after)


class OnboardingAdmission:
    def __init__(self, url, namespace):
        self.limiter = SharedRateLimiter(url, namespace, "workspace.onboarding.limit")
        self.client = self.limiter.client
        self.namespace = namespace

    def admit(self, account_id, workspace_id, source):
        budgets = [
            (
                "account_workspace",
                f"{account_id}:{workspace_id}",
                *settings.WORKSPACE_ONBOARDING_LIMITS["account_workspace"],
            ),
            ("source", source, *settings.WORKSPACE_ONBOARDING_LIMITS["source"]),
        ]
        try:
            decision = self.limiter.admit(None, budgets)
        except RateLimitUnavailable as error:
            raise Unavailable from error
        return Admission(decision.allowed, decision.retry_after)


class StaffAdmission:
    def __init__(self, url, namespace):
        self.limiter = SharedRateLimiter(url, namespace, "workspace.staff.limit")
        self.client = self.limiter.client
        self.namespace = namespace

    def admit(self, bucket: str, *, account_id=None, workspace_id=None, source: str):
        rules = settings.WORKSPACE_STAFF_LIMITS[bucket]
        budgets = []
        for scope_name, limit, window in rules:
            if scope_name == "account":
                subject = str(account_id)
            elif scope_name == "workspace":
                subject = str(workspace_id)
            elif scope_name == "account_workspace":
                subject = f"{account_id}:{workspace_id}"
            else:
                subject = source
            budgets.append((f"{bucket}:{scope_name}", subject, limit, window))
        try:
            decision = self.limiter.admit(None, budgets)
        except RateLimitUnavailable as error:
            raise Unavailable from error
        return Admission(decision.allowed, decision.retry_after)


class OrganizationAdmission:
    def __init__(self, url, namespace):
        self.limiter = SharedRateLimiter(url, namespace, "workspace.org.limit")
        self.client = self.limiter.client
        self.namespace = namespace

    def admit(self, bucket: str, *, account_id=None, workspace_id=None, source: str):
        rules = settings.WORKSPACE_ORG_LIMITS[bucket]
        budgets = []
        for scope_name, limit, window in rules:
            if scope_name == "account_workspace":
                subject = f"{account_id}:{workspace_id}"
            else:
                subject = source
            budgets.append((f"{bucket}:{scope_name}", subject, limit, window))
        try:
            decision = self.limiter.admit(None, budgets)
        except RateLimitUnavailable as error:
            raise Unavailable from error
        return Admission(decision.allowed, decision.retry_after)
