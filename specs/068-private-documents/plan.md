# Implementation Plan: Private Case Documents (P12.02)

**Feature**: `068-private-documents` (P12.02) | **Branch**: `feat/legal-cases-documents` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Implement private case document storage behind `DocumentStoragePort` (`apps/legal/application/ports.py`) with a hardened local-directory adapter (`apps/legal/infrastructure/storage.py`), fail-closed `CaseDocument` & `CaseDocumentAccess` authorization, streaming authenticated downloads with strict security headers, and the bilingual `WorkspaceCaseDocuments.tsx` UI.

## Storage & Security Architecture

### 1. Application Port (`apps/legal/application/ports.py`)
```python
@dataclass(frozen=True)
class StoredDocumentStream:
    chunks: Iterator[bytes]
    size_bytes: int


class DocumentStoragePort(Protocol):
    def write_stream(
        self, storage_key: str, chunks: Iterable[bytes], *, max_bytes: int
    ) -> tuple[int, str]:
        """Write bounded byte chunks to opaque storage_key; return (size_bytes, sha256_hex)."""

    def open_stream(self, storage_key: str, *, chunk_size: int = 65536) -> StoredDocumentStream:
        """Open a chunked read stream for storage_key."""

    def delete(self, storage_key: str) -> None:
        """Best-effort delete of storage_key (idempotent if already absent)."""
```

### 2. Local Private Directory Adapter (`apps/legal/infrastructure/storage.py`)
- Root directory from `settings.LEGAL_DOCUMENT_STORAGE_ROOT` (outside repository and never served by static/media web roots).
- The storage key contains three UUID path segments and an extension. New rows use `.enc`, while existing `.bin` rows keep their stored format.
- Path resolution check: `target = (root / storage_key).resolve()` MUST satisfy `target.is_relative_to(root.resolve())` and reject any symlink component.
- Atomic write: bound plaintext at the 5 MiB application limit, compute its SHA-256 digest, and authenticate and encrypt with AES-256-GCM using a random nonce and the storage key as associated data. Write the versioned envelope to an exclusive `0o600` temp file and publish with `os.replace`.
- Read: bound and authenticate the entire envelope before yielding 64 KiB plaintext chunks. A file at a different key fails authentication. A missing key or corrupt ciphertext returns `503` before streaming begins. Legacy plaintext is selected by the existing database key.
- Configure `LEGAL_DOCUMENT_ENCRYPTION_KEY` with a base64-encoded 32-byte key supplied by the deployment environment. Keep the key stable across container recreation and protect its backup independently of the private files. Rotate it only through a separately verified re-encryption procedure. Existing plaintext files require migration before an at-rest encryption requirement can cover them.

### 3. Why `multipart/form-data` Works with `DATA_UPLOAD_MAX_MEMORY_SIZE = 8192`
- `settings.DATA_UPLOAD_MAX_MEMORY_SIZE = 8192` restricts non-file POST fields (`request.POST` / `request.body`), NOT uploaded files in `request.FILES`.
- `document_views.py` parses `request.FILES["file"]` and small `request.POST` metadata fields (`title`, `visibility`) for `POST /v1/cases/{id}/documents`, while all other endpoints remain strict `application/json`.
- File reading + `storage.write_stream(...)` executes **outside** `transaction.atomic()` after authentication, rate limiting (`LEGAL_LIMITS["upload"]`), and metadata validation; if the subsequent DB transaction fails (e.g., archived case, stale/replayed idempotency, or error), `storage.delete(storage_key)` immediately cleans up the orphan file.

### 4. Data Model (`apps/legal/models.py`, created in `0001_initial.py`)

#### `CaseDocument`
- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="legal_case_documents")`
- `case`: `ForeignKey(Case, on_delete=models.PROTECT, related_name="documents")`
- `title`: `CharField(max_length=160)`
- `filename`: `CharField(max_length=180)`
- `content_type`: `CharField(max_length=128)`
- `size_bytes`: `PositiveBigIntegerField()` (`>= 1`)
- `sha256_digest`: `CharField(max_length=64)`
- `visibility`: `CharField(max_length=16, default="restricted")` (`restricted | case_team`)
- `uploaded_by_account_id`: `UUIDField(null=True, blank=True)` (`None` only when uploaded by `api_credential` with `visibility="case_team"`)
- `storage_key`: `CharField(max_length=160, unique=True)`
- `status`: `CharField(max_length=16, default="active")` (`active | archived`)
- `version`: `PositiveIntegerField(default=1)`
- `archived_at`: `DateTimeField(null=True, blank=True)`
- `created_at`: `DateTimeField()`
- `updated_at`: `DateTimeField()`
- Constraints: `case_doc_valid_visibility`, `case_doc_valid_status`, `case_doc_positive_size`, `case_doc_positive_version`, `case_doc_valid_timestamps`, `case_doc_archived_shape`.
- Indexes: `case_doc_case_order_idx(case, -created_at, -id)`, `case_doc_ws_case_vis_idx(workspace, case, visibility, status)`.

#### `CaseDocumentAccess`
- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="legal_document_grants")`
- `document`: `ForeignKey(CaseDocument, on_delete=models.PROTECT, related_name="access_grants")`
- `account_id`: `UUIDField(db_index=True)`
- `permission`: `CharField(max_length=16)` (`read | manage`)
- `granted_by_account_id`: `UUIDField()`
- `created_at`: `DateTimeField()`
- `revoked_at`: `DateTimeField(null=True, blank=True)`
- Constraints:
  - `case_doc_access_valid_perm` (`permission__in=["read", "manage"]`)
  - `case_doc_access_unique_active` (`UniqueConstraint(fields=["document", "account_id"], condition=Q(revoked_at__isnull=True))`)
  - `case_doc_access_valid_revoked` (`revoked_at__isnull=True | revoked_at__gte=F("created_at")`)
- Indexes: `case_doc_access_lookup_idx(document, account_id, revoked_at)`.

## Verification Strategy

1. Unit tests (`apps/legal/tests/test_documents_domain.py`): zero Django imports, MIME/extension allowlist, filename sanitization, RFC 5987 `Content-Disposition` escaping, storage key regex.
2. API tests (`apps/legal/tests/test_documents_api.py`): multipart upload, idempotent replay, metadata update with `ETag`/`If-Match`, streaming download byte-for-byte & SHA-256 verification, grant/revoke lifecycle, archive blocking mutations & downloads.
3. Security tests (`apps/legal/tests/test_documents_security.py`):
   - `restricted` document DENIED (`403`) to non-owner without grant and to API credential; OMITTED from list.
   - Revoking grant immediately returns `403` on download/detail.
   - Path traversal / symlink rejection in `LocalPrivateDocumentStorage`.
   - Oversized file -> `413 payload_too_large` and zero orphan files left on disk.
   - Forbidden MIME (`text/html`, `image/svg+xml`, `.exe`) -> `400 validation_error`.
   - Audit entries & webhook events contain ZERO `title`, `filename`, `storage_key`, `content_type`, `sha256_digest`, or bytes.
   - Download headers strictly include `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`.
