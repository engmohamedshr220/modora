from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


class WebhookInvalid(Exception):
    def __init__(self, field):
        super().__init__(field)
        self.field = field


class WebhookAuthenticationRequired(Exception):
    pass


class WebhookPermissionDenied(Exception):
    pass


class WebhookNotFound(Exception):
    pass


class WebhookKeyReused(Exception):
    pass


class WebhookRateLimited(Exception):
    def __init__(self, retry_after):
        super().__init__(str(retry_after))
        self.retry_after = retry_after


class WebhookUnavailable(Exception):
    pass


@dataclass(frozen=True)
class WebhookAdmission:
    allowed: bool
    retry_after: int


@dataclass(frozen=True)
class WebhookMetadata:
    id: UUID
    workspace_id: UUID
    label: str
    url: str
    event_types: tuple[str, ...]
    status: str
    signing_secret_prefix: str
    signing_secret_overlap_until: datetime | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class WebhookPage:
    results: tuple[WebhookMetadata, ...]
    next: str | None
    previous: str | None


@dataclass(frozen=True)
class WebhookMutationResult:
    endpoint: WebhookMetadata
    signing_secret: str | None = None
    replayed: bool = False

    def __repr__(self):
        return (
            f"WebhookMutationResult(endpoint={self.endpoint!r}, "
            f"signing_secret=<redacted>, replayed={self.replayed!r})"
        )
