# Implementation Plan: Support, Administration & Audited Access (P5.03)

**Branch**: `043-support-admin-audit` | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

## Layer Boundaries

Following `docs/architecture.md#layer-responsibilities`:

- **Domain** (`apps/workspaces/domain/support_access.py`): Pure Python (stdlib only, zero Django/DRF imports).
  - Constants: `SUPPORT_ACCESS_INSPECTED`, `ALLOWED_AUDIT_ACTIONS`, `ALLOWED_INSPECTION_SCOPES`, `DEFAULT_PAGE_LIMIT` (25), `MIN_PAGE_LIMIT` (1), `MAX_PAGE_LIMIT` (100), `MIN_REASON_LENGTH` (8), `MAX_REASON_LENGTH` (500).
  - Validation: `validate_inspection_scope`, `validate_inspection_reason`, `validate_audit_action`, `normalize_page_limit`, `encode_audit_cursor`, `decode_audit_cursor`.
  - Redaction: `redact_text`, `redact_value`, `redact_mapping`, `redact_audit_entry`, `build_support_summary`.
- **Application** (`apps/workspaces/application/support_access.py`):
  - Exceptions: `SupportAccessDenied`, `SupportAccessValidation`.
  - `SupportAccessService(current_account_id)`:
    - `list_audit_entries(session_token, workspace_id, *, action=None, limit=25, cursor=None)`
    - `inspect_workspace(session_token, workspace_id, *, scope, reason, request_id)`
  - Reuses existing `WorkspaceAuditEntry`, `Workspace`, `WorkspaceEntitlement`, `WorkspaceOnboarding`, and `owner_membership_for` from `apps.workspaces.application.permissions`.
  - Uses `transaction.atomic()` with `lock=True` on `owner_membership_for` when recording `SUPPORT_ACCESS_INSPECTED`.
- **API** (`apps/workspaces/api/support_access_views.py`):
  - `GET /v1/workspace_audit_entries` (`workspace_audit_entries_endpoint`): session + `Modora-Workspace`, `Cache-Control: no-store`, RFC 9457 errors, `Modora-Request-Id`.
  - `POST /v1/workspace_support_access/inspect` (`workspace_support_inspect_endpoint`): session + CSRF + `Modora-Workspace` + JSON body (`scope`, `reason`), `Cache-Control: no-store`, RFC 9457 errors.
  - Never imports domain or ORM models directly; delegates strictly to `SupportAccessService`.
- **Frontend**:
  - `frontend/src/workspaces/supportAccessApi.ts`: typed client for both endpoints with strict runtime shape guards.
  - `frontend/src/workspaces/WorkspaceSupportAccess.tsx`: bilingual AR/EN RTL/LTR audit history viewer with action filter, pagination, redacted field rendering, empty/loading/error/unauthorized states, and audited read-only inspection form.

## Required Shared-File Integration (Not Modified by P5.03 Slice)

1. **Model constraint & migration (`apps/workspaces/models.py`)**:
   The existing `WorkspaceAuditEntry` `CheckConstraint` named `workspace_audit_valid_action` restricts `action` to `["workspace.created", "workspace.settings_updated"]`. Before enabling `POST /v1/workspace_support_access/inspect` against PostgreSQL, expand the constraint to include `"workspace.support_inspected"` and generate/apply a Django migration.
2. **URL routing (`apps/workspaces/api/urls.py`)**:
   Mount `workspace_audit_entries` and `workspace_support_access/inspect`.
3. **OpenAPI (`modora/api/openapi.py`)**:
   Register both paths and RFC 9457 error responses.
4. **Workspace UI (`frontend/src/workspaces/WorkspacePage.tsx`)**:
   Render `<WorkspaceSupportAccess locale={locale} workspace={workspace.id} />`.

## API Contracts

### `GET /v1/workspace_audit_entries`
- Headers: `Modora-Workspace: <uuid>`, Cookie: `modora_session`
- Query params: `action` (optional, allow-listed), `limit` (optional, 1..100, default 25), `cursor` (optional, opaque base64url)
- Response `200 OK` (`Cache-Control: no-store`):
  ```json
  {
    "results": [
      {
        "id": "<uuid>",
        "action": "workspace.settings_updated",
        "actor_membership_id": "<uuid>",
        "occurred_at": "2026-12-25T10:00:00Z",
        "request_id": "<uuid|null>",
        "changed_fields": ["time_zone"]
      }
    ],
    "next_cursor": "<opaque|null>",
    "has_more": false,
    "limit": 25
  }
  ```

### `POST /v1/workspace_support_access/inspect`
- Headers: `Modora-Workspace: <uuid>`, `X-CSRFToken: <token>`, `Content-Type: application/json`, Cookie: `modora_session`
- Body: `{"scope": "workspace_settings", "reason": "Investigating timezone display issue"}`
- Response `200 OK` (`Cache-Control: no-store`):
  ```json
  {
    "audit_entry_id": "<uuid>",
    "workspace_id": "<uuid>",
    "scope": "workspace_settings",
    "inspected_at": "2026-12-25T10:05:00Z",
    "summary": {
      "workspace_id": "<uuid>",
      "default_locale": "en",
      "currency": "EGP",
      "time_zone": "Africa/Cairo"
    }
  }
  ```

## Security Controls

- Fail-closed 403 for non-owners, inactive members, and cross-tenant workspace UUIDs.
- Rejects `Authorization: Bearer` headers on both endpoints so owner session authority cannot be bypassed by API credentials.
- Enforces CSRF validation on `POST /v1/workspace_support_access/inspect`.
- Keyset pagination uses the existing `ws_audit_scope_time_idx` index (`workspace, -occurred_at, -id`) and fetches `limit + 1` rows.
- All audit payloads and inspection reasons pass through domain redaction before persistence/response.
- All responses explicitly set `Cache-Control: no-store`.
