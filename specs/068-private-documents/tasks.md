# Tasks: Private Case Documents (P12.02)

**Feature**: `068-private-documents` | **Plan**: [plan.md](plan.md) | **Contract**: [contracts/documents.md](contracts/documents.md)  
**Prerequisite**: Phase 1 & Phase 2 from `specs/067-cases-and-parties/tasks.md` (`T001`–`T009`).

## Phase 1 — Domain Validation & Hardened Private Storage

- [x] **T001** Create `apps/legal/domain/document_validation.py` (stdlib-only):
  - `ALLOWED_DOCUMENT_MIME_TYPES` & extension map (`.pdf`, `.txt`, `.png`, `.jpg`/`.jpeg`, `.docx`).
  - `validate_document_title(raw)`, `validate_document_visibility(raw)`, `validate_grant_permission(raw)`, `sanitize_document_filename(raw)`, `validate_mime_and_extension(content_type, filename)`, `build_content_disposition(filename)`.
  - Check: `python -c "import apps.legal.domain.document_validation"`.
- [x] **T002** Create `apps/legal/infrastructure/storage.py` implementing `LocalPrivateDocumentStorage(DocumentStoragePort)` with strict UUID storage key regex, `resolve().is_relative_to(root)`, symlink rejection, `0o600` atomic write with streaming SHA-256 + `max_bytes` enforcement, chunked reader, and idempotent `delete()`.
  - Check: `ruff check apps/legal/infrastructure/storage.py`.

## Phase 2 — Application Selectors & Service

- [x] **T003** Create `apps/legal/application/document_selectors.py`:
  - Fail-closed authorization helpers: `can_read_document(actor_ctx, doc, grant)`, `can_manage_document(actor_ctx, doc, grant)`.
  - `list_case_documents(actor_ctx, workspace_id, case_id, *, limit, cursor, status)` with SQL-level filtering so unauthorized `restricted` docs are never returned, signed cursor pagination (`SignedCursorCodec("legal.documents.cursor")`).
  - `get_case_document(actor_ctx, workspace_id, case_id, doc_id)` and `list_document_grants(actor_ctx, workspace_id, case_id, doc_id)`.
- [x] **T004** Create `apps/legal/application/document_service.py`:
  - `upload_document(...)`: auth + rate-limit (`upload`) + validate metadata & file -> stream to `DocumentStoragePort` outside DB tx -> short `transaction.atomic()` locking `Case` + idempotency + insert `CaseDocument` + auto-grant `manage` for non-owner uploader of `restricted` doc + PII-free `record_legal_audit` & `record_legal_document_event`; unlink orphan file on any failure/replay.
  - `download_document(...)`: auth + rate-limit (`download`) + verify `Case` in scope + `can_read_document` + `status == "active"` -> return `DocumentDownloadResult(stream, filename, content_type, size_bytes, content_disposition)`.
  - `update_document(...)` and `archive_document(...)`: `If-Match` optimistic concurrency, `can_manage_document` check, PII-free audit/event.
  - `grant_access(...)` and `revoke_access(...)`: Owner or `manage` grant required, validate target via `apps/workspaces/application/legal_members.py`, enforce partial unique active grant, PII-free audit/event.

## Phase 3 — API, Wiring & Security Verification

- [x] **T005** Create `apps/legal/api/document_serializers.py` and `apps/legal/api/document_views.py` (multipart upload handler, JSON metadata/grant handlers, `StreamingHttpResponse` download handler with `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store`).
- [x] **T006** Wire `document_service()` in `apps/legal/bootstrap.py` and document/grant routes in `apps/legal/api/urls.py`.
- [x] **T007** Write unit, API, and security tests in `apps/legal/tests/{test_documents_domain.py,test_documents_api.py,test_documents_security.py}`.
  - Check: `pytest apps/legal/tests/test_documents_domain.py apps/legal/tests/test_documents_api.py apps/legal/tests/test_documents_security.py`.
- [x] **T008** [P] Create `frontend/src/workspaces/legalDocumentsApi.ts` and `frontend/src/workspaces/WorkspaceCaseDocuments.tsx` (bilingual AR/EN, upload via `FormData`, download trigger, grant/revoke UI, archive action).
  - Check: `cd frontend && npm run typecheck && npm run lint && npm run build`.

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
