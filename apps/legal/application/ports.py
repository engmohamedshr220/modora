from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from apps.workspaces.domain.organization import ActorScope


@dataclass(frozen=True)
class LegalAdmissionDecision:
    allowed: bool
    retry_after: int | None = None


class LegalAdmissionPort(Protocol):
    def admit(
        self,
        action: str,
        actor_type: str,
        actor_id: UUID,
        workspace_id: UUID,
        source: str,
    ) -> LegalAdmissionDecision: ...


@dataclass(frozen=True)
class StoredDocumentStream:
    chunks: Iterator[bytes]
    size_bytes: int


class DocumentStoragePort(Protocol):
    def write_stream(
        self,
        storage_key: str,
        chunks: Iterable[bytes],
        *,
        max_bytes: int,
    ) -> tuple[int, str]: ...

    def open_stream(
        self,
        storage_key: str,
        *,
        chunk_size: int = 65536,
    ) -> StoredDocumentStream: ...

    def delete(self, storage_key: str) -> None: ...


@dataclass(frozen=True)
class LegalSessionActor:
    token: str
    source: str


@dataclass(frozen=True)
class LegalCredentialActor:
    credential_id: UUID
    workspace_id: UUID
    source: str


@dataclass(frozen=True)
class LegalActorContext:
    actor_type: str
    actor_id: UUID
    account_id: UUID | None
    scope: ActorScope


@dataclass(frozen=True)
class ResourceSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class CursorPage:
    items: list[dict]
    next_cursor: str | None


@dataclass(frozen=True)
class DocumentDownloadPayload:
    stream: StoredDocumentStream
    content_type: str
    filename: str
    content_disposition: str
    size_bytes: int
