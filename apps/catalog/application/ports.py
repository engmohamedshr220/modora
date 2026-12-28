from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class Admission:
    allowed: bool
    retry_after: int | None = None


@dataclass(frozen=True)
class ProfileSnapshot:
    body: dict
    etag: str


class ProfileNotFound(Exception):
    pass


class ProfileValidation(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("Profile validation failed.")


class ProfileSlugConflict(Exception):
    pass


class StaleProfile(Exception):
    pass


class ProfilePreconditionRequired(Exception):
    pass


class ProfileEntitlementRequired(Exception):
    pass


class ProfileStateConflict(Exception):
    pass


class RateLimited(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after
        super().__init__("Rate limited.")


class Unavailable(Exception):
    def __init__(self, retry_after=None):
        self.retry_after = retry_after
        super().__init__("Service unavailable.")


@dataclass(frozen=True)
class LocationSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class LocationPage:
    results: tuple[dict, ...]
    next: str | None
    previous: str | None


class LocationNotFound(Exception):
    pass


class LocationValidation(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("Location validation failed.")


class StaleLocation(Exception):
    pass


class LocationPreconditionRequired(Exception):
    pass


@dataclass(frozen=True)
class ServiceSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class ServicePage:
    results: tuple[dict, ...]
    next: str | None
    previous: str | None


class ServiceNotFound(Exception):
    pass


class ServiceValidation(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("Service validation failed.")


class StaleService(Exception):
    pass


class ServicePreconditionRequired(Exception):
    pass


class ServiceEntitlementRequired(Exception):
    pass


class ServicePlanLimitReached(Exception):
    pass


@dataclass(frozen=True)
class ProviderSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class ProviderPage:
    results: tuple[dict, ...]
    next: str | None
    previous: str | None


@dataclass(frozen=True)
class ProviderAssignmentPage:
    results: tuple[dict, ...]
    next: str | None
    previous: str | None


class ProviderNotFound(Exception):
    pass


class ProviderValidation(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("Provider validation failed.")


class ProviderConflict(Exception):
    pass


class StaleProvider(Exception):
    pass


class ProviderPreconditionRequired(Exception):
    pass


@dataclass(frozen=True)
class ResourceSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class ResourcePage:
    results: tuple[dict, ...]
    next: str | None
    previous: str | None


@dataclass(frozen=True)
class BookableResourceInfo:
    id: UUID
    workspace_id: UUID
    location_id: UUID
    resource_type: str
    code: str
    name: dict[str, str]
    status: str
    branch_id: UUID | None
    department_id: UUID | None


class ResourceNotFound(Exception):
    pass


class ResourceValidation(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("Resource validation failed.")


class ResourceConflict(Exception):
    pass


class ResourceStateConflict(Exception):
    pass


class StaleResource(Exception):
    pass


class ResourcePreconditionRequired(Exception):
    pass


class ResourceEntitlementRequired(Exception):
    pass
