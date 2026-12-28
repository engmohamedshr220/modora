from dataclasses import dataclass
from uuid import UUID

from apps.workspaces.application.permissions import ActorScope


@dataclass(frozen=True)
class LeadAdmissionDecision:
    allowed: bool
    retry_after: int | None = None


@dataclass(frozen=True)
class LeadSessionActor:
    token: str
    source: str


@dataclass(frozen=True)
class LeadCredentialActor:
    credential_id: UUID
    workspace_id: UUID
    source: str


@dataclass(frozen=True)
class LeadActorContext:
    actor_type: str
    actor_id: UUID
    scope: ActorScope


@dataclass(frozen=True)
class LeadSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class LeadPage:
    results: list[dict]
    next_cursor: str | None
    previous_cursor: str | None


class LeadNotFound(Exception):
    pass


class LeadPermissionDenied(Exception):
    pass


class LeadEntitlementRequired(Exception):
    pass


class LeadValidation(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("Invalid lead input.")


class LeadPreconditionRequired(Exception):
    pass


class StaleLead(Exception):
    pass


class RateLimited(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after
        super().__init__("Rate limited.")


class Unavailable(Exception):
    def __init__(self, retry_after=None):
        self.retry_after = retry_after
        super().__init__("Service unavailable.")
