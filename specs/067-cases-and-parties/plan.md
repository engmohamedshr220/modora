# Implementation Plan: Cases and Parties (P12.01)

**Feature**: `067-cases-and-parties` (P12.01) | **Branch**: `feat/legal-cases-documents` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

## Summary

Scaffold `apps/legal` following Modora's strict layered DDD architecture, land the shared P12 platform foundation (`legal` entitlement, 6 RBAC permissions, 16 PII-free audit actions, 6 `ApiCredential` scopes `2^34..2^39`, 16 webhook event types, `session_transport` allowlist, settings, and `0001_initial.py` schema for all P12 models), implement `CaseSequence`/`Case`/`CaseParty` use cases and dual-channel `/v1/cases` APIs, and deliver the bilingual `WorkspaceCases.tsx` UI.

## Architecture and Layer Boundaries

| Layer | Package / Files | Allowed Dependencies |
| --- | --- | --- |
| Domain | `apps/legal/domain/{errors,transitions,case_validation,document_validation,task_validation}.py` | Python stdlib only (`dataclasses`, `re`, `unicodedata`, `datetime`). Zero Django/DRF imports. |
| Application | `apps/legal/application/{ports,authority,case_selectors,case_service,document_selectors,document_service,task_selectors,task_service}.py` | `apps/legal/domain`, `apps/legal/models`, `apps/workspaces/application/{permissions,entitlements,audit,legal_members}.py`, `apps/customers/application/legal_customers.py`, `apps/integrations/application/{idempotency,events,credential_auth,credential_types}.py`, `apps/identity/application/{sessions,ports}.py`. |
| Infrastructure | `apps/legal/infrastructure/{rate_limit,storage}.py` | `modora/redis_admission.py`, Python `pathlib`/`os`/`hashlib`. |
| Wiring | `apps/legal/bootstrap.py` | Binds `CaseService`, `DocumentService`, `TaskService`, `LegalRateLimiter`, `LocalPrivateDocumentStorage`, `IdempotencyService`. |
| API | `apps/legal/api/{transport,case_serializers,case_views,document_serializers,document_views,task_serializers,task_views,urls}.py` | `apps/legal/bootstrap.py` and `apps/legal/application/*` DTOs/exceptions ONLY. Never imports `domain`, `models`, or `infrastructure`. |

## Shared Cross-Module Additions (P12 Foundation — Done Once for P12.01–P12.03)

1. **`apps/workspaces/`**:
   - `domain/entitlements.py`: add `LEGAL = "legal"` (`unit_limit is None`).
   - `domain/permissions.py`: add:
     - `READ_LEGAL_CASES = "legal_cases:read"` (`_STAFF_OPERATIONAL`)
     - `WRITE_LEGAL_CASES = "legal_cases:write"` (`_STAFF_OPERATIONAL`)
     - `READ_LEGAL_DOCUMENTS = "legal_documents:read"` (`_STAFF_OPERATIONAL`)
     - `WRITE_LEGAL_DOCUMENTS = "legal_documents:write"` (`_STAFF_OPERATIONAL`)
     - `READ_LEGAL_TASKS = "legal_tasks:read"` (`_STAFF_OPERATIONAL`)
     - `WRITE_LEGAL_TASKS = "legal_tasks:write"` (`_STAFF_OPERATIONAL`)
   - `domain/audit.py`: add 16 constants (`<= 32` chars each):
     - Cases/Parties: `CASE_CREATED = "case.created"`, `CASE_UPDATED = "case.updated"`, `CASE_STATUS_CHANGED = "case.status_changed"`, `CASE_ARCHIVED = "case.archived"`, `CASE_PARTY_ADDED = "case_party.added"`, `CASE_PARTY_UPDATED = "case_party.updated"`, `CASE_PARTY_REMOVED = "case_party.removed"` (`LEGAL_CASE_AUDIT_ACTIONS`).
     - Documents: `CASE_DOCUMENT_UPLOADED = "case_document.uploaded"`, `CASE_DOCUMENT_UPDATED = "case_document.updated"`, `CASE_DOCUMENT_ARCHIVED = "case_document.archived"`, `CASE_DOCUMENT_ACCESS_GRANTED = "case_document.access_granted"`, `CASE_DOCUMENT_ACCESS_REVOKED = "case_document.access_revoked"` (`LEGAL_DOCUMENT_AUDIT_ACTIONS`).
     - Tasks: `CASE_TASK_CREATED = "case_task.created"`, `CASE_TASK_UPDATED = "case_task.updated"`, `CASE_TASK_COMPLETED = "case_task.completed"`, `CASE_TASK_CANCELLED = "case_task.cancelled"` (`LEGAL_TASK_AUDIT_ACTIONS`).
     - Union: `LEGAL_AUDIT_ACTIONS = LEGAL_CASE_AUDIT_ACTIONS | LEGAL_DOCUMENT_AUDIT_ACTIONS | LEGAL_TASK_AUDIT_ACTIONS`.
   - `application/entitlements.py`: add `require_legal_access(workspace_id)` and `grant_legal(workspace_id)`.
   - `application/audit.py`: add `record_legal_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id)` with forbidden PII guard (`title`, `summary`, `description`, `display_name`, `contact_email`, `contact_phone`, `email`, `phone`, `filename`, `storage_key`, `content_type`, `sha256_digest`, `content`, `bytes`, `token`).
   - `application/legal_members.py` (new): exposes `LegalMemberInfo(account_id, membership_id, role, branch_id, department_id)`, `get_active_legal_member(workspace_id, account_id) -> LegalMemberInfo | None`, `legal_member_covers_scope(member, branch_id, department_id) -> bool`.
   - `models.py` + `migrations/0018_legal_entitlement_and_audit.py`: depends on `("workspaces", "0017_orders_entitlement_and_audit")`; updates `workspace_entitlement_valid_module_limit` (adds `"legal"`) and `workspace_audit_valid_action` (adds all 16 actions).

2. **`apps/integrations/`**:
   - `domain/credentials.py`: add 6 scopes (`2^34..2^39`):
     - `LEGAL_CASES_READ = "legal_cases:read"` -> `17179869184` (`2^34`)
     - `LEGAL_CASES_WRITE = "legal_cases:write"` -> `34359738368` (`2^35`)
     - `LEGAL_DOCUMENTS_READ = "legal_documents:read"` -> `68719476736` (`2^36`)
     - `LEGAL_DOCUMENTS_WRITE = "legal_documents:write"` -> `137438953472` (`2^37`)
     - `LEGAL_TASKS_READ = "legal_tasks:read"` -> `274877906944` (`2^38`)
     - `LEGAL_TASKS_WRITE = "legal_tasks:write"` -> `549755813888` (`2^39`)
   - `models.py`: update `api_cred_valid_scopes` constraint upper bound to `1099511627775` (`2^40 - 1`).
   - `migrations/0021_legal_credential_scopes.py`: depends on `("integrations", "0020_orders_credential_scopes_bigint")` and `("workspaces", "0018_legal_entitlement_and_audit")`; removes and re-adds `api_cred_valid_scopes` with `scope_mask__gte=1, scope_mask__lte=1099511627775`.
   - `domain/webhooks.py`: add all 16 P12 event types to `ALLOWED_EVENT_TYPES`.
   - `application/events.py`: add `record_legal_case_event(...)`, `record_legal_document_event(...)`, `record_legal_task_event(...)` (strictly PII-free).

3. **`apps/customers/application/legal_customers.py`** (new):
   - Exposes `LegalCustomerInfo(id, workspace_id, full_name, is_active)` and `get_active_legal_customer(workspace_id, customer_id) -> LegalCustomerInfo | None`.

4. **`apps/identity/api/session_transport.py`**:
   - Add `is_legal_path(path)` matching `/v1/cases`, `/v1/cases/...`, `/v1/case_tasks`, `/v1/case_tasks/...`.
   - Wire into `SessionResponseMiddleware` (including `Vary: Authorization, Modora-Workspace`), `is_identity_browser_path`, `permitted` (`Modora-Workspace` + `POST`/`PATCH`/`DELETE` Origin checks), and `csrf_failure`.

5. **`modora/settings.py`, `modora/urls.py`, `modora/api/openapi.py`**:
   - Add `"apps.legal.apps.LegalConfig"` to `INSTALLED_APPS`.
   - Add `LEGAL_RATE_NAMESPACE = "modora:legal:v1"`, `LEGAL_LIMITS` (`read`, `write`, `upload`, `download`), `LEGAL_DOCUMENT_STORAGE_ROOT`, `LEGAL_DOCUMENT_MAX_BYTES = 5 * 1024 * 1024`.
   - Include `path("v1/", include("apps.legal.api.urls"))` in `modora/urls.py`.

## Data Model (`apps/legal/models.py`, `apps/legal/migrations/0001_initial.py`)

Single initial migration `0001_initial.py` creates all P12 tables (`CaseSequence`, `Case`, `CaseParty`, `CaseDocument`, `CaseDocumentAccess`, `CaseTask`) with full DB constraints and indexes:

### `CaseSequence`
- `workspace`: `OneToOneField("workspaces.Workspace", on_delete=models.PROTECT, primary_key=True, related_name="case_sequence")`
- `next_number`: `PositiveBigIntegerField(default=1)` (`>= 1`)
- `updated_at`: `DateTimeField()`

### `Case`
- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="legal_cases")`
- `case_number`: `CharField(max_length=32)` — unique per workspace (`case_unique_number`)
- `title`: `CharField(max_length=200)`
- `case_type`: `CharField(max_length=48)` (normalized slug/label, e.g. `litigation`, `corporate`, `advisory`, `family`, `real_estate`, `employment`, `other` or custom `1..48`)
- `status`: `CharField(max_length=16, default="open")` (`open | in_progress | on_hold | closed | archived`)
- `summary`: `TextField(blank=True, default="")`
- `branch_id`: `UUIDField(null=True, blank=True)`
- `department_id`: `UUIDField(null=True, blank=True)`
- `lead_account_id`: `UUIDField(null=True, blank=True, db_index=True)`
- `opened_at`: `DateTimeField()`
- `closed_at`: `DateTimeField(null=True, blank=True)`
- `version`: `PositiveIntegerField(default=1)`
- `created_at`: `DateTimeField()`
- `updated_at`: `DateTimeField()`
- Constraints: `case_unique_number`, `case_valid_status`, `case_positive_version`, `case_dept_requires_branch`, `case_valid_timestamps`, `case_closed_at_shape` (`status="closed"` implies `closed_at IS NOT NULL`).
- Indexes: `case_ws_order_idx(workspace, -created_at, -id)`, `case_ws_status_idx(workspace, status, -created_at, -id)`.

### `CaseParty`
- `id`: `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)`
- `workspace`: `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="legal_case_parties")`
- `case`: `ForeignKey(Case, on_delete=models.PROTECT, related_name="parties")`
- `party_role`: `CharField(max_length=24)` (`client | opposing | witness | counsel | other`)
- `display_name`: `CharField(max_length=160)`
- `customer_id`: `UUIDField(null=True, blank=True, db_index=True)`
- `contact_email`: `CharField(max_length=254, blank=True, default="")`
- `contact_phone`: `CharField(max_length=32, blank=True, default="")`
- `created_at`: `DateTimeField()`
- `updated_at`: `DateTimeField()`
- Constraints: `case_party_valid_role`, `case_party_valid_timestamps`.
- Indexes: `case_party_case_order_idx(case, created_at, id)`.

## Global Lock Ordering

`Workspace (lock_workspace)` -> `CaseSequence` -> `Case` -> `CaseParty` / `CaseDocument` -> `CaseDocumentAccess` / `CaseTask`.

## Verification Strategy

1. Unit tests (`apps/legal/tests/test_legal_domain.py`): zero Django imports, case state machine transitions, field validation, ETag parsing.
2. API & integration tests (`apps/legal/tests/test_cases_api.py`): CRUD, `ETag`/`If-Match` (`412`/`428`), `Idempotency-Key` replay & mismatch, `ActorScope` isolation, cross-tenant `404`, RBAC, `ApiCredential` scopes `2^34..2^39`, `CaseParty` customer linkage & PII absence in audit/events, O(1) query count on `GET /v1/cases`.
3. Concurrency tests (`apps/legal/tests/test_cases_concurrency.py`): PostgreSQL `TransactionTestCase` verifying concurrent `POST /v1/cases` allocates unique sequential `case_number`s with zero IntegrityErrors.
4. Frontend: `npm run typecheck && npm run lint && npm run build`.
