# Implementation Plan: Authorize Cross-Workspace Free/Busy Sharing (P13.02)

**Branch**: `057-lead-capture` (shared working tree)  
**Milestone**: P13.02 — Organization scheduling  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md) · **Contract**: [contracts/cross-workspace-free-busy.md](contracts/cross-workspace-free-busy.md) · **Tasks**: [tasks.md](tasks.md)

## Technical Context & DDD Guardrails

- `apps/booking/domain/free_busy.py`: pure Python stdlib-only (zero Django/ORM/DRF imports).
- `apps/booking/application/free_busy.py`: NEVER imports `apps.catalog.models` or `apps.workspaces.models`. Uses:
  - `apps/workspaces/application/permissions.py:workspace_exists`
  - `apps/catalog/application/providers.py:provider_status_in_workspace`, `shared_provider_context`
  - `apps/catalog/application/resources.py:resource_status_in_workspace`
  - `apps/workspaces/application/audit.py:record_free_busy_audit`
  - `apps/booking/domain/coordination.py:validate_coordination_range`, `merge_half_open_intervals`
- `apps/booking/api/free_busy_views.py`: thin HTTP translation only; NEVER imports `domain/` or ORM `models` directly.
- Deadlock-free lock order: acting `Workspace` (+ `Membership` for session) -> `IdempotencyRecord` -> `FreeBusyGrant.objects.select_for_update()`. NEVER lock the partner workspace's `Workspace` row.
- Strict Privacy Invariant: `GET /v1/cross_workspace_free_busy` returns strictly 6 top-level keys and strictly 3 keys per interval (`occupied_start`, `occupied_end`, `reason: "unavailable"`). Grant responses NEVER contain workspace names/slugs, provider display names, resource names/codes, or booking details.

---

## Backend Layered Design (`apps/`, `modora/`, `deploy/`, `tests/`)

### 1. Workspaces Permissions, Audit & Integrations Event Registry

- `apps/workspaces/domain/permissions.py`: add `READ_FREE_BUSY_GRANTS = "free_busy_grants:read"` (`_STAFF_OPERATIONAL`) and `MANAGE_FREE_BUSY_GRANTS = "free_busy_grants:manage"` (`_OWNER_ONLY`).
- `apps/workspaces/application/permissions.py`: add `workspace_exists(workspace_id) -> bool`.
- `apps/workspaces/domain/audit.py`: add `FREE_BUSY_GRANT_CREATED = "free_busy_grant.created"`, `FREE_BUSY_GRANT_ACCEPTED = "free_busy_grant.accepted"`, `FREE_BUSY_GRANT_REVOKED = "free_busy_grant.revoked"`, and `FREE_BUSY_AUDIT_ACTIONS`.
- `apps/workspaces/models.py` + `apps/workspaces/migrations/0020_free_busy_grant_audit.py`: extend `workspace_audit_valid_action` constraint with the 3 new actions (depends on `0019_org_scheduling_audit`).
- `apps/workspaces/application/audit.py`: add `record_free_busy_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id)` enforcing `in_atomic_block`, valid action, and PII-key rejection (`name`, `display_name`, `description`, `email`, `phone`, `token`, `customer_id`, `appointment_id`).
- `apps/integrations/domain/webhooks.py`: add `"free_busy_grant.created"`, `"free_busy_grant.accepted"`, `"free_busy_grant.revoked"` to `ALLOWED_EVENT_TYPES`.

### 2. Catalog Subject-Status Selectors (`apps/catalog/`)

- `apps/catalog/application/providers.py`: add `provider_status_in_workspace(workspace_id, provider_id) -> str | None` returning `"active"` / `"inactive"` / `None`.
- `apps/catalog/application/resources.py`: add `resource_status_in_workspace(workspace_id, resource_id) -> str | None` returning `status` (`"active"` / `"inactive"` / `"archived"`) or `None`.

### 3. Booking Domain, Persistence, Application & API (`apps/booking/`)

- `apps/booking/domain/free_busy.py` *(new, stdlib-only)*:
  - Constants: `GRANT_STATUSES = ("pending", "active", "revoked")`, `SUBJECT_TYPES = ("provider", "resource")`, `MAX_GRANT_LIFETIME_DAYS = 365`.
  - `validate_grant_create(data, *, source_workspace_id, now)` -> validates `target_workspace_id` (canonical UUID `!= source_workspace_id`), `subject_type`, `subject_id` (canonical UUID), optional `expires_at` (ISO-8601 UTC aware, `now < expires_at <= now + 365d` or `None`).
  - `is_grant_effective(status, expires_at, now) -> bool`: `status == "active" and (expires_at is None or expires_at > now)`.
  - `can_accept_grant(status, expires_at, now) -> bool`: `status == "pending" and (expires_at is None or expires_at > now)`.
  - `can_revoke_grant(status) -> bool`: `status in ("pending", "active")`.
- `apps/booking/models.py` + `apps/booking/migrations/0013_free_busy_grant.py`:
  - Add `FreeBusyGrant` model with all 7 constraints and 3 indexes from [data-model.md](data-model.md).
- `apps/booking/application/free_busy.py` *(new)*:
  - `FreeBusyService(authority, locks, clock=None)` with `list_grants`, `get_grant`, `create_grant`, `accept_grant`, `revoke_grant`, `query_free_busy`.
  - Uses `SignedCursorCodec("booking.free_busy_grants.cursor")`.
  - `query_free_busy` computes UTC window `[start_date 00:00Z, (end_date + 1d) 00:00Z)`, queries ONLY `(occupied_start, occupied_end)` tuples for `active_status_q`, merges via `merge_half_open_intervals`, returns strictly 6 top-level keys and 3-key opaque intervals in O(1) SQL queries.
- `apps/booking/bootstrap.py`: add `free_busy_service()`.
- `apps/booking/api/free_busy_views.py` *(new)* + `apps/booking/api/urls.py`:
  - `free_busy_grants_collection_endpoint` (`GET`, `POST`)
  - `free_busy_grant_detail_endpoint` (`GET`)
  - `free_busy_grant_action_endpoint` (`POST` for `accept` / `revoke`)
  - `cross_workspace_free_busy_endpoint` (`GET`)
- `apps/identity/api/session_transport.py`: register `/v1/free_busy_grants`, `/v1/free_busy_grants/`, `/v1/cross_workspace_free_busy`.
- `deploy/staging/nginx.conf`: add `free_busy_grants|cross_workspace_free_busy` to the workspace-authenticated `/v1/` regex.
- `modora/api/openapi.py`, `tests/test_openapi_contract.py`, `tests/test_staging_contract.py`: register `+5` paths (`175` total) and `+6` ops (`232` total).

---

## Frontend Layered Design (`frontend/src/`, `frontend/tests/`)

- `frontend/src/workspaces/freeBusyApi.ts` *(new)*:
  - Types & functions matching [contracts/cross-workspace-free-busy.md](contracts/cross-workspace-free-busy.md): `listFreeBusyGrants`, `getFreeBusyGrant`, `createFreeBusyGrant`, `acceptFreeBusyGrant` (`If-Match`), `revokeFreeBusyGrant` (`If-Match`), `queryCrossWorkspaceFreeBusy`.
- `frontend/src/i18n/messages.ts`:
  - Add EN/AR `freeBusyMessages` for grant creation form, direction/status filters, outgoing/incoming badges, Accept / Revoke `<dialog>` confirmation, opaque free/busy query form, "Unavailable" / "غير متاح" interval rendering, empty states, and error banners.
- `frontend/src/workspaces/WorkspaceFreeBusySharing.tsx` *(new)*:
  - Mounted in `frontend/src/workspaces/WorkspacePage.tsx` for owners (`canManage={true}`) and active staff (`canManage={false}`).
  - Owners can create outgoing grants (target workspace UUID, subject type provider/resource, subject selector from workspace providers/resources, optional expiry), accept incoming pending grants, and revoke pending/active grants via accessible `<dialog>`.
  - Operators (owner & staff) can select any active incoming grant + 1–7 day date range and view opaque busy UTC intervals (`<bdi dir="ltr">` timestamps + "Unavailable" / "غير متاح").
  - Handles `403 entitlement_required` gracefully with localized notice; dispatches `workspace-authority-lost` on `401` / workspace `404`.
  - Zero horizontal overflow at 320px RTL.
- `frontend/tests/workspace-free-busy.spec.ts` *(new)*:
  - Playwright E2E covering EN (LTR desktop) and AR (RTL 320px mobile + desktop): create outgoing grant, accept incoming grant (`If-Match`), query opaque free/busy intervals, revoke via `<dialog>`, `409`/`412` error handling, and `404` authority-loss concealment.

---

## Disjoint File Ownership Map (Zero Overlap)

### Backend Lane (`backend-impl`)
- `apps/workspaces/domain/permissions.py`
- `apps/workspaces/application/permissions.py`
- `apps/workspaces/domain/audit.py`
- `apps/workspaces/models.py`
- `apps/workspaces/migrations/0020_free_busy_grant_audit.py` *(new)*
- `apps/workspaces/application/audit.py`
- `apps/integrations/domain/webhooks.py`
- `apps/catalog/application/providers.py`
- `apps/catalog/application/resources.py`
- `apps/booking/domain/free_busy.py` *(new)*
- `apps/booking/models.py`
- `apps/booking/migrations/0013_free_busy_grant.py` *(new)*
- `apps/booking/application/free_busy.py` *(new)*
- `apps/booking/bootstrap.py`
- `apps/booking/api/free_busy_views.py` *(new)*
- `apps/booking/api/urls.py`
- `apps/identity/api/session_transport.py`
- `deploy/staging/nginx.conf`
- `modora/api/openapi.py`
- `tests/test_openapi_contract.py`
- `tests/test_staging_contract.py`
- `apps/booking/tests/test_free_busy_policy.py` *(new)*
- `apps/booking/tests/test_free_busy_sharing.py` *(new)*

### Frontend Lane (`frontend-impl`)
- `frontend/src/workspaces/freeBusyApi.ts` *(new)*
- `frontend/src/workspaces/WorkspaceFreeBusySharing.tsx` *(new)*
- `frontend/src/workspaces/WorkspacePage.tsx`
- `frontend/src/i18n/messages.ts`
- `frontend/tests/workspace-free-busy.spec.ts` *(new)*
