# API Contract: Private Case Documents (P12.02)

All endpoints are dual-channel (`Session` with `Modora-Workspace` + CSRF/Origin on writes, or `Bearer` token). All responses include `Modora-Request-Id` and `Cache-Control: no-store` (or `private, no-store` on downloads). **Zero public URLs exist.**

## 1. `GET /v1/cases/{id}/documents`
- **Scope / Permission**: `legal_documents:read`.
- **Query Params**: `limit` (`1..50`, default `20`), `cursor`, `status` (`active|archived`).
- **Privacy Filter**:
  - Owner session sees all documents in the case.
  - Non-owner session sees `case_team` documents + `restricted` documents where they hold an active (`revoked_at IS NULL`) `CaseDocumentAccess` grant.
  - API Credential sees ONLY `case_team` documents (`restricted` documents are omitted).
- **200 OK**:
```json
{
  "items": [
    {
      "id": "uuid",
      "case_id": "uuid",
      "title": "Signed Engagement Letter",
      "filename": "engagement.pdf",
      "content_type": "application/pdf",
      "size_bytes": 48210,
      "sha256_digest": "64-hex-chars",
      "visibility": "restricted",
      "status": "active",
      "uploaded_by_account_id": "uuid-or-null",
      "version": 1,
      "archived_at": null,
      "created_at": "2026-12-27T12:20:00Z",
      "updated_at": "2026-12-27T12:20:00Z"
    }
  ],
  "next_cursor": "opaque-or-null"
}
```
*(Note: `storage_key` is NEVER exposed in any API response.)*

## 2. `POST /v1/cases/{id}/documents`
- **Scope / Permission**: `legal_documents:write`.
- **Content-Type**: `multipart/form-data`.
- **Headers**: Optional `Idempotency-Key` (`1..128` printable ASCII chars).
- **Form Fields**:
  - `file` (required binary file, `1..LEGAL_DOCUMENT_MAX_BYTES`, allowlisted MIME & extension: `.pdf`, `.txt`, `.png`, `.jpg`/`.jpeg`, `.docx`).
  - `title` (required string, `1..160`).
  - `visibility` (optional: `"restricted"` default | `"case_team"`). API credentials MUST pass `"case_team"` (`"restricted"` returns `403 permission_denied`).
- **201 Created** (headers: `ETag: "1"`, `Location: /v1/cases/{id}/documents/{doc_id}`, `Idempotent-Replayed: true` on replay): returns CaseDocument metadata object.
- **Errors**: `400 validation_error`, `403 permission_denied` / `entitlement_required`, `404 not_found`, `409 invalid_state_transition` (archived case) / `idempotency_key_reused`, `413 payload_too_large`, `415 unsupported_media_type`, `429 rate_limited`.

## 3. `GET /v1/cases/{id}/documents/{doc_id}`
- **Scope / Permission**: `legal_documents:read` + document access check.
- **200 OK** (header: `ETag: "<version>"`): returns CaseDocument metadata object.
- **Errors**: `403 permission_denied` (unauthorized for `restricted` doc), `404 not_found` (unknown/cross-tenant/out-of-scope).

## 4. `GET /v1/cases/{id}/documents/{doc_id}/download`
- **Scope / Permission**: `legal_documents:read` + document access check.
- **200 OK**:
  - Streams raw file bytes in 64 KiB chunks.
  - Mandatory headers:
    - `Content-Type: <stored allowlisted content_type>`
    - `Content-Disposition: attachment; filename="<ascii-safe>"; filename*=UTF-8''<rfc5987>`
    - `X-Content-Type-Options: nosniff`
    - `Cache-Control: private, no-store`
    - `Content-Length: <size_bytes>`
    - `Modora-Request-Id: <uuid>`
- **Errors**: `403 permission_denied`, `404 not_found`, `409 invalid_state_transition` (if `status == "archived"`), `429 rate_limited`.

## 5. `PATCH /v1/cases/{id}/documents/{doc_id}` & `POST /v1/cases/{id}/documents/{doc_id}/archive`
- **Scope / Permission**: `legal_documents:write` + Owner or `manage` grant (for `restricted`) / in-scope writer (for `case_team`).
- **Headers**: `If-Match: "<version>"` (required).
- `PATCH` body (partial): `title`, `visibility` (`restricted | case_team`).
- `POST /archive`: empty body; sets `status="archived"`, `archived_at=now`.
- **200 OK** (header: `ETag: "<new_version>"`): returns updated CaseDocument metadata object.
- **Errors**: `403 permission_denied`, `404 not_found`, `409 invalid_state_transition`, `412 precondition_failed`, `428 precondition_required`.

## 6. Access Grants (`/v1/cases/{id}/documents/{doc_id}/grants`, `.../grants/{grant_id}`)
- **Authority**: Workspace Owner OR active staff member with `CaseDocumentAccess(permission="manage")` on the document (API credentials receive `403 permission_denied`).
- `GET /v1/cases/{id}/documents/{doc_id}/grants`: lists active (`revoked_at IS NULL`) grants `{"items": [{"id", "document_id", "account_id", "permission", "granted_by_account_id", "created_at"}]}`.
- `POST /v1/cases/{id}/documents/{doc_id}/grants`:
  - Body: `{"account_id": "uuid", "permission": "read|manage"}`.
  - Validates `account_id` is an active workspace member covering the case's org scope.
  - Returns `201 Created` with grant object (or `409 invalid_state_transition` if archived or active grant already exists).
- `DELETE /v1/cases/{id}/documents/{doc_id}/grants/{grant_id}`:
  - Marks `revoked_at = now`. Returns `204 No Content`.
- **Privacy Guarantee**: `case_document.*` audit entries and webhook events contain ONLY `case_id`, `document_id`, `visibility`, `status`, `version`, `grant_id`, `permission`, `actor_type`. NEVER `title`, `filename`, `storage_key`, `content_type`, `sha256_digest`, or file content.
