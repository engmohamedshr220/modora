# Tasks: Support, Administration & Audited Access (P5.03)

**Feature**: `043-support-admin-audit`
**Spec**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

## Phase 1: Domain Policy & Redaction

- [x] **T001** Create `apps/workspaces/domain/support_access.py` with pure Python constants (`SUPPORT_ACCESS_INSPECTED`, `ALLOWED_AUDIT_ACTIONS`, `ALLOWED_INSPECTION_SCOPES`, pagination bounds, reason length bounds), validators (`validate_inspection_scope`, `validate_inspection_reason`, `validate_audit_action`, `normalize_page_limit`), cursor codec (`encode_audit_cursor`, `decode_audit_cursor`), redaction helpers (`redact_text`, `redact_value`, `redact_mapping`, `redact_audit_entry`), and `build_support_summary`.
  - Check: Zero Django/DRF imports; passes `uv run ruff check apps/workspaces/domain/support_access.py`.

## Phase 2: Application Use Cases

- [x] **T002** Create `apps/workspaces/application/support_access.py` implementing `SupportAccessService` with `list_audit_entries` (owner-scoped, keyset-paginated using `ws_audit_scope_time_idx`, redacted) and `inspect_workspace` (transactional lock, explicit reason validation, mandatory `WorkspaceAuditEntry` capture, allow-listed read-only summary).
  - Check: Raises `SupportAccessDenied` (403) for non-owner/cross-tenant callers and `SupportAccessValidation` (400) for invalid filters/cursor/scope/reason. Passes `uv run ruff check apps/workspaces/application/support_access.py`.

## Phase 3: API Transport Layer

- [x] **T003** Create `apps/workspaces/api/support_access_views.py` implementing `workspace_audit_entries_endpoint` (`GET`) and `workspace_support_inspect_endpoint` (`POST`) with session + CSRF + `Modora-Workspace`, bearer rejection, `Cache-Control: no-store`, `Modora-Request-Id`, and RFC 9457 error mapping.
  - Check: Views do not import domain or ORM models. Passes `uv run ruff check apps/workspaces/api/support_access_views.py`.

## Phase 4: Backend Tests

- [x] **T004** Create `apps/workspaces/tests/test_support_access.py` covering domain redaction (tokens/secrets/hashes/emails/phones), reason validation, pagination bounds, cursor validation, cross-tenant 403 isolation, non-owner denial, unauthenticated 401, bearer rejection, and transactional `WorkspaceAuditEntry` recording on inspection.
  - Check: `uv run ruff check apps/workspaces/tests/test_support_access.py`.

## Phase 5: Frontend Client, Component & E2E Spec

- [x] **T005** Create `frontend/src/workspaces/supportAccessApi.ts` with typed API client functions (`listWorkspaceAuditEntries`, `inspectWorkspaceSupport`) and strict response validation.
- [x] **T006** Create `frontend/src/workspaces/WorkspaceSupportAccess.tsx` with bilingual AR/EN RTL/LTR audit log viewer, action filter, keyset pagination, redacted field rendering, audited inspection form, empty/loading/error/unauthorized states.
- [x] **T007** Create `frontend/tests/workspace-support-access.spec.ts` Playwright E2E spec with route mocks covering EN/LTR, AR/RTL, unauthorized state, audit list action filtering, pagination, and redacted payload rendering.

## Phase 6: Integration Follow-Up (Shared Files)

- [ ] **T008** Expand `WorkspaceAuditEntry` CheckConstraint `workspace_audit_valid_action` in `apps/workspaces/models.py` to include `"workspace.support_inspected"` and add migration.
- [ ] **T009** Mount `/v1/workspace_audit_entries` and `/v1/workspace_support_access/inspect` in `apps/workspaces/api/urls.py` and document in `modora/api/openapi.py`.
- [ ] **T010** Render `<WorkspaceSupportAccess />` in `frontend/src/workspaces/WorkspacePage.tsx`.
