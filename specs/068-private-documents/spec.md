# Feature Specification: Private Case Documents (P12.02)

**Feature Branch**: `feat/legal-cases-documents`  
**Spec ID**: `068-private-documents`  
**Phase**: P12.02 — Legal / Cases & Documents (`apps/legal`)  
**Status**: Planned  
**Created**: 2026-12-27

## Goal

Provide privacy-first, fail-closed storage, metadata management, explicit per-account access control (`CaseDocumentAccess`), and authenticated byte streaming for private case documents (`CaseDocument`), ensuring zero public URLs, strict path-traversal and MIME/size guards, and zero PII/filename/storage-key leakage in audit logs or webhook events.

## User Stories & Acceptance Criteria

### US1 — Upload Private Case Documents via Multipart Stream
- **As** an authorized workspace staff member or scoped API credential (`legal_documents:write`),
- **I want** to upload a document to a non-archived case with a title and visibility (`restricted` default, or `case_team`),
- **So that** case evidence and contracts are stored privately outside any public web root with SHA-256 integrity tracking.
- **Acceptance Criteria**:
  1. `POST /v1/cases/{id}/documents` accepts `multipart/form-data` with required `file` (`1..LEGAL_DOCUMENT_MAX_BYTES`, default 5 MiB), required `title` (`1..160`), and optional `visibility` (`restricted` default | `case_team`).
  2. Allowed MIME types and extensions are strictly allowlisted (`application/pdf` `.pdf`, `text/plain` `.txt`, `image/png` `.png`, `image/jpeg` `.jpg`/`.jpeg`, `application/vnd.openxmlformats-officedocument.wordprocessingml.document` `.docx`). Extension/MIME mismatch, HTML/SVG/executable uploads, empty files, or oversized files (`413 payload_too_large`) are rejected before persistence.
  3. Storage encrypts and atomically writes bytes under an opaque UUID key (`<workspace_id>/<case_id>/<uuid4>.enc`) via `DocumentStoragePort` before acquiring DB locks. If the DB transaction fails or rolls back, the orphan file is deleted immediately. Missing or invalid key configuration returns `503 service_unavailable`.
  4. When a non-owner staff member uploads a `restricted` document, an active `CaseDocumentAccess(permission="manage")` row for the uploader's `account_id` is atomically created in the same transaction.
  5. Uploading a `restricted` document via an API credential is allowed only if `visibility="case_team"` (API credentials cannot create `restricted` documents they cannot manage, returning `403 permission_denied` if `visibility="restricted"`).
  6. Supports optional `Idempotency-Key` fingerprinted on `(case_id, title, filename, content_type, visibility, sha256_digest)` so retries replay `201` without storing duplicate files.

### US2 — Fail-Closed Document Visibility & Authorized Download
- **As** a workspace owner or explicitly authorized staff member (`legal_documents:read`),
- **I want** to list, inspect, and download authorized case documents while unauthorized users and credentials are strictly denied,
- **So that** confidential legal files are never exposed to unauthorized actors or public links.
- **Acceptance Criteria**:
  1. **Authorization Matrix**:
     - `restricted` document:
       - Workspace Owner (session `role == "owner"`): ALWAYS allowed (`read` and `manage`).
       - Non-owner staff (session, in-scope `ActorScope` for parent `Case`): allowed ONLY if an active (`revoked_at IS NULL`) `CaseDocumentAccess` grant exists for `(document, account_id)`. `read` or `manage` allows metadata + download; `manage` allows update/archive/grants.
       - API Credential: **ALWAYS DENIED** (`403 permission_denied` on detail/download/write; **omitted** from `GET /v1/cases/{id}/documents` list).
     - `case_team` document:
       - Any active in-scope workspace member with `legal_documents:read` (or API credential with `legal_documents:read`) may list/inspect/download.
  2. `GET /v1/cases/{id}/documents` filters out unauthorized `restricted` documents in SQL (never leaking existence or titles to unauthorized members/credentials).
  3. `GET /v1/cases/{id}/documents/{doc_id}/download` streams bytes in 64 KiB chunks with headers `Content-Type: <stored>`, `Content-Disposition: attachment; filename="..."; filename*=UTF-8''...`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`, `Content-Length`, and `Modora-Request-Id`.
  4. Downloading an `archived` document returns `409 invalid_state_transition`. Cross-tenant or out-of-`ActorScope` case returns `404 not_found`.
  5. Encrypted downloads authenticate the complete file before sending bytes. The scoped storage key binds ciphertext to its document. Existing `.bin` metadata keeps authorized access to legacy files, while `.enc` metadata requires valid ciphertext at the exact stored path.

### US3 — Grant and Revoke Explicit Document Access & Archive Documents
- **As** a workspace owner or a staff member with `manage` permission on a document,
- **I want** to grant (`read` or `manage`) and revoke per-account access on `restricted` documents, update document metadata/visibility, and archive documents with `ETag`/`If-Match`,
- **So that** access can be tightly controlled and revoked immediately.
- **Acceptance Criteria**:
  1. `POST /v1/cases/{id}/documents/{doc_id}/grants` validates target `account_id` via `apps/workspaces/application/legal_members.py` (must be an active workspace member covering the case's org scope) and creates an active `CaseDocumentAccess` (partial unique constraint enforces one active grant per `(document, account_id)`; updating an existing active grant's permission or returning `409` on duplicate is deterministic).
  2. `DELETE /v1/cases/{id}/documents/{doc_id}/grants/{grant_id}` sets `revoked_at = now`; subsequent download/detail attempts by that account immediately return `403 permission_denied`.
  3. `PATCH /v1/cases/{id}/documents/{doc_id}` and `POST /v1/cases/{id}/documents/{doc_id}/archive` require `If-Match` (`428`/`412`), increment `version`, and reject mutations on `archived` documents (`409`).
  4. **Zero PII / Zero Metadata Leakage**: `case_document.*` audit entries and webhook events contain ONLY opaque IDs (`case_id`, `document_id`, `visibility`, `status`, `version`, `grant_id`, `permission`, `actor_type`). NEVER `title`, `filename`, `storage_key`, `content_type`, `sha256_digest`, or bytes.

### US4 — Bilingual Private Documents UI (AR/EN, RTL/LTR)
- **As** an authenticated workspace user,
- **I want** a bilingual `WorkspaceCaseDocuments` panel to upload, download, archive, and manage access grants for a selected case,
- **So that** lawyers can securely share and revoke private case files from the browser.
