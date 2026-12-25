from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True)
class Admission:
    allowed: bool
    retry_after: int = 0


class AdmissionPort(Protocol):
    def admit(self, account_id: UUID, source: str) -> Admission: ...


class LockPort(Protocol):
    def try_attempt(self, account_id: UUID, key_digest: str) -> bool: ...
    def set_timeout(self) -> None: ...


class ProvisioningError(Exception):
    pass


class InProgress(ProvisioningError):
    pass


class KeyReused(ProvisioningError):
    pass


class AlreadyOwned(ProvisioningError):
    pass


class RateLimited(ProvisioningError):
    def __init__(self, retry_after):
        self.retry_after = retry_after


class Unavailable(ProvisioningError):
    def __init__(self, retry_after=None):
        self.retry_after = retry_after


@dataclass(frozen=True)
class Provisioned:
    body: dict
    replayed: bool = False


class WorkspaceValidation(ProvisioningError):
    def __init__(self, field, code):
        self.field = field
        self.code = code


class SettingsAdmissionPort(Protocol):
    def admit(self, account_id: UUID, workspace_id: UUID, source: str) -> Admission: ...


@dataclass(frozen=True)
class OnboardingSnapshot:
    body: dict
    etag: str


class OnboardingNotFound(ProvisioningError):
    pass


class OnboardingValidation(ProvisioningError):
    def __init__(self, errors):
        self.errors = list(errors)


class StaleOnboarding(ProvisioningError):
    pass


class OnboardingPreconditionRequired(ProvisioningError):
    pass


class OnboardingStateConflict(ProvisioningError):
    pass


class SettingsNotFound(Exception):
    pass


class StaleSettings(Exception):
    pass


class SettingsValidation(Exception):
    def __init__(self, errors):
        self.errors = errors


class EntitlementRequired(Exception):
    pass


class PlanLimitReached(Exception):
    pass
