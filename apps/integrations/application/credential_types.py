from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class CredentialMetadata:
    id: UUID
    workspace_id: UUID
    label: str
    scopes: tuple[str, ...]
    status: str
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    revoked_at: datetime | None


@dataclass(frozen=True)
class CredentialResult:
    metadata: CredentialMetadata
    secret: str | None = field(default=None, repr=False)
    replayed: bool = False


@dataclass(frozen=True)
class CredentialPage:
    results: tuple[CredentialMetadata, ...]
    next: str | None
    previous: str | None


@dataclass(frozen=True)
class CredentialPrincipal:
    metadata: CredentialMetadata

    @property
    def credential_id(self):
        return self.metadata.id

    @property
    def workspace_id(self):
        return self.metadata.workspace_id

    @property
    def scopes(self):
        return self.metadata.scopes


class CredentialError(Exception):
    pass


class CredentialNotFound(CredentialError):
    pass


class CredentialInvalid(CredentialError):
    def __init__(self, field):
        self.field = field


class CredentialAuthenticationRequired(CredentialError):
    pass


class CredentialPermissionDenied(CredentialError):
    pass


class CredentialConflict(CredentialError):
    pass


class CredentialKeyReused(CredentialError):
    pass


class CredentialUnavailable(CredentialError):
    pass


class CredentialRateLimited(CredentialError):
    def __init__(self, retry_after):
        self.retry_after = retry_after


@dataclass(frozen=True)
class CredentialAdmission:
    allowed: bool
    retry_after: int = 0
