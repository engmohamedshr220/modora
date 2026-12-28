from django.conf import settings

from apps.integrations.application.idempotency import IdempotencyService
from apps.legal.application.authority import LegalAuthority
from apps.legal.application.case_service import CaseService
from apps.legal.application.document_service import DocumentService
from apps.legal.application.task_service import TaskService
from apps.legal.infrastructure.rate_limit import LegalRateLimiter
from apps.legal.infrastructure.storage import LocalPrivateDocumentStorage


def _rate_limiter() -> LegalRateLimiter:
    return LegalRateLimiter(settings.REGISTRATION_REDIS_URL, settings.LEGAL_RATE_NAMESPACE)


def document_storage() -> LocalPrivateDocumentStorage:
    return LocalPrivateDocumentStorage(
        settings.LEGAL_DOCUMENT_STORAGE_ROOT,
        encryption_key=settings.LEGAL_DOCUMENT_ENCRYPTION_KEY,
        max_bytes=settings.LEGAL_DOCUMENT_MAX_BYTES,
    )


def case_service() -> CaseService:
    return CaseService(
        LegalAuthority(),
        _rate_limiter(),
        IdempotencyService(),
    )


def document_service() -> DocumentService:
    return DocumentService(
        LegalAuthority(),
        _rate_limiter(),
        document_storage(),
        IdempotencyService(),
        max_bytes=settings.LEGAL_DOCUMENT_MAX_BYTES,
    )


def task_service() -> TaskService:
    return TaskService(
        LegalAuthority(),
        _rate_limiter(),
        IdempotencyService(),
    )
