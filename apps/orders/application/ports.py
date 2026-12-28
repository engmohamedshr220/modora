from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from apps.workspaces.application.permissions import ActorScope


@dataclass(frozen=True)
class OrdersAdmissionDecision:
    allowed: bool
    retry_after: int | None = None


class OrdersAdmissionPort(Protocol):
    def admit(
        self,
        action: str,
        actor_type: str,
        actor_id: UUID,
        workspace_id: UUID,
        source: str,
    ) -> OrdersAdmissionDecision: ...


class PublicOrdersAdmissionPort(Protocol):
    def admit(
        self,
        action: str,
        source: str,
        *,
        workspace_id: UUID | None = None,
    ) -> OrdersAdmissionDecision: ...


@dataclass(frozen=True)
class OrdersSessionActor:
    token: str
    source: str


@dataclass(frozen=True)
class OrdersCredentialActor:
    credential_id: UUID
    workspace_id: UUID
    source: str


@dataclass(frozen=True)
class OrdersActorContext:
    actor_type: str
    actor_id: UUID
    scope: ActorScope


@dataclass(frozen=True)
class ResourceSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class CursorPage:
    items: list[dict]
    next_cursor: str | None
