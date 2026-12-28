from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from apps.workspaces.application.permissions import ActorScope


@dataclass(frozen=True)
class BillingAdmissionDecision:
    allowed: bool
    retry_after: int | None = None


class BillingAdmissionPort(Protocol):
    def admit(
        self,
        action: str,
        actor_type: str,
        actor_id: UUID,
        workspace_id: UUID,
        source: str,
    ) -> BillingAdmissionDecision: ...


@dataclass(frozen=True)
class BillingSessionActor:
    token: str
    source: str


@dataclass(frozen=True)
class BillingCredentialActor:
    credential_id: UUID
    workspace_id: UUID
    source: str


@dataclass(frozen=True)
class BillingActorContext:
    actor_type: str
    actor_id: UUID
    scope: ActorScope


@dataclass(frozen=True)
class BillingSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class BillingPage:
    results: list[dict]
    next_cursor: str | None
    previous_cursor: str | None
