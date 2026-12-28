# Tasks: Authorize Cross-Workspace Free/Busy Sharing (P13.02)

**Feature**: `071-cross-workspace-free-busy`  
**Branch**: `057-lead-capture` (shared working tree; do not switch branches or create worktrees)  
**Design references**: [spec.md](spec.md) · [data-model.md](data-model.md) · [contracts/cross-workspace-free-busy.md](contracts/cross-workspace-free-busy.md) · [plan.md](plan.md)

## Lane Split & Disjoint File Ownership

- **BACKEND Lane (`backend-impl`)**: Owns `T001`–`T009` — ONLY files under `apps/`, `modora/`, `deploy/`, and `tests/`.
- **FRONTEND Lane (`frontend-impl`)**: Owns `T010`–`T013` — ONLY files under `frontend/`.
- **Zero shared files** between lanes. Both lanes build strictly against [contracts/cross-workspace-free-busy.md](contracts/cross-workspace-free-busy.md).
- **Mandatory DDD & Privacy Guardrails**:
  - `apps/booking/domain/free_busy.py` MUST NOT import Django, DRF, ORM models, Celery, or Redis.
  - `apps/booking/application/free_busy.py` MUST NOT import `apps.catalog.models` or `apps.workspaces.models`.
  - `apps/booking/api/free_busy_views.py` MUST NOT import `domain/` or ORM `models` directly.
  - `GET /v1/cross_workspace_free_busy` MUST return strictly 6 top-level keys and strictly 3 keys per busy interval (`occupied_start`, `occupied_end`, `reason: "unavailable"`). Zero private booking or grantor metadata!
  - NEVER lock the partner workspace's `Workspace` row (deadlock prevention).

---

## BACKEND LANE (`T001`–`T009`)

### Phase 1 — Permissions, Audit, Webhook Registry, Catalog Selectors & Schema

- [x] **T001 [P]** Add free/busy permissions, `workspace_exists`, audit actions/migration, and webhook event types in `apps/workspaces/domain/permissions.py`, `apps/workspaces/application/permissions.py`, `apps/workspaces/domain/audit.py`, `apps/workspaces/models.py`, `apps/workspaces/migrations/0020_free_busy_grant_audit.py`, `apps/workspaces/application/audit.py`, and `apps/integrations/domain/webhooks.py`:
  - In `apps/workspaces/domain/permissions.py`: add `READ_FREE_BUSY_GRANTS = "free_busy_grants:read"` (`_STAFF_OPERATIONAL`) and `MANAGE_FREE_BUSY_GRANTS = "free_busy_grants:manage"` (`_OWNER_ONLY`).
  - In `apps/workspaces/application/permissions.py`: add `workspace_exists(workspace_id) -> bool` returning `Workspace.objects.filter(pk=workspace_id).exists()`.
  - In `apps/workspaces/domain/audit.py`: add `FREE_BUSY_GRANT_CREATED = "free_busy_grant.created"`, `FREE_BUSY_GRANT_ACCEPTED = "free_busy_grant.accepted"`, `FREE_BUSY_GRANT_REVOKED = "free_busy_grant.revoked"`, and `FREE_BUSY_AUDIT_ACTIONS`.
  - In `apps/workspaces/models.py` + `apps/workspaces/migrations/0020_free_busy_grant_audit.py` (depends on `0019_org_scheduling_audit`): add those 3 actions to `workspace_audit_valid_action`.
  - In `apps/workspaces/application/audit.py`: add `record_free_busy_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id)` requiring `connection.in_atomic_block`, `action in FREE_BUSY_AUDIT_ACTIONS`, and rejecting PII keys `("name", "display_name", "description", "email", "phone", "token", "customer_id", "appointment_id")`.
  - In `apps/integrations/domain/webhooks.py`: add `"free_busy_grant.created"`, `"free_busy_grant.accepted"`, `"free_busy_grant.revoked"` to `ALLOWED_EVENT_TYPES`.
  - **Completion check**: `uv run python -c "from apps.workspaces.application.audit import record_free_busy_audit; from apps.workspaces.application.permissions import workspace_exists; from apps.integrations.domain.webhooks import ALLOWED_EVENT_TYPES; assert 'free_busy_grant.revoked' in ALLOWED_EVENT_TYPES"` succeeds.

- [x] **T002 [P]** Add read-only subject status selectors in `apps/catalog/application/providers.py` and `apps/catalog/application/resources.py`:
  - In `apps/catalog/application/providers.py`: add `provider_status_in_workspace(workspace_id, provider_id) -> str | None` returning `"active"` if active, `"inactive"` if inactive, or `None` if not found in `workspace_id`.
  - In `apps/catalog/application/resources.py`: add `resource_status_in_workspace(workspace_id, resource_id) -> str | None` returning `resource.status` (`"active"`, `"inactive"`, `"archived"`) or `None` if not found in `workspace_id`.
  - **Completion check**: `uv run python -c "from apps.catalog.application.providers import provider_status_in_workspace; from apps.catalog.application.resources import resource_status_in_workspace"` succeeds.

- [x] **T003 [P]** Implement pure domain rules in `apps/booking/domain/free_busy.py` and add `FreeBusyGrant` model + migration in `apps/booking/models.py` and `apps/booking/migrations/0013_free_busy_grant.py`:
  - In `apps/booking/domain/free_busy.py` (stdlib-only, zero Django imports): define `GRANT_STATUSES`, `SUBJECT_TYPES`, `MAX_GRANT_LIFETIME_DAYS = 365`, `validate_grant_create(data, *, source_workspace_id, now)` (validates canonical UUIDs `target_workspace_id != source_workspace_id`, `subject_type in ("provider", "resource")`, `subject_id`, optional ISO-8601 UTC aware `expires_at` with `now < expires_at <= now + 365d` or `None`, rejecting unknown keys), `is_grant_effective(status, expires_at, now)`, `can_accept_grant(status, expires_at, now)`, `can_revoke_grant(status)`.
  - In `apps/booking/models.py`: add `FreeBusyGrant` with all fields, 7 DB constraints (`booking_fbg_distinct_ws`, `booking_fbg_subject_xor`, `booking_fbg_valid_status`, `booking_fbg_pos_version`, `booking_fbg_valid_ts`, `booking_fbg_uniq_open_prov`, `booking_fbg_uniq_open_res`), and 3 indexes (`booking_fbg_src_cur_idx`, `booking_fbg_tgt_cur_idx`, `booking_fbg_tgt_status_idx`) from [data-model.md](data-model.md).
  - Generate `apps/booking/migrations/0013_free_busy_grant.py` (depends on `("booking", "0012_capacity_booking")`).
  - **Completion check**: `uv run python manage.py makemigrations --check --dry-run` passes with zero drift.

**Checkpoint (Phase 1)**: Schema, migrations, permissions, audit/webhook registries, catalog selectors, and pure domain rules are ready.

---

### Phase 2 — Application Service & Privacy-Hardened Free/Busy Query (US1, US2, US3)

- [x] **T004 [US1][US2][US3]** Implement `FreeBusyService` in `apps/booking/application/free_busy.py` and wire `free_busy_service()` in `apps/booking/bootstrap.py` (depends on T001, T002, T003):
  - Implement dual-channel methods on `FreeBusyService`:
    - `list_grants(actor, workspace_id, *, limit=25, cursor=None, direction=None, status=None, subject_type=None)`: requires `READ_FREE_BUSY_GRANTS` (session) or `appointments:read` (Bearer), then `require_module_access(workspace_id, APPOINTMENT_BOOKING)`. Filters `source_workspace_id=workspace_id` (`outgoing`), `target_workspace_id=workspace_id` (`incoming`), or both, paginated with `SignedCursorCodec("booking.free_busy_grants.cursor")`. Returns zero grantor/grantee metadata (strictly fields from contract).
    - `get_grant(actor, workspace_id, grant_id)`: requires `READ_FREE_BUSY_GRANTS` + `APPOINTMENT_BOOKING`; returns grant iff `source_workspace_id == workspace_id` or `target_workspace_id == workspace_id`, else `BookingNotFound`.
    - `create_grant(actor, workspace_id, values, request_id, *, idempotency_key=None)`: requires `MANAGE_FREE_BUSY_GRANTS` (session owner-only) or `appointments:write` (Bearer), then `APPOINTMENT_BOOKING` (and `RESOURCE_MANAGEMENT` if `subject_type == "resource"`). Validates via `validate_grant_create`; verifies `workspace_exists(target_workspace_id)` (`FreeBusyValidation([("target_workspace_id", "invalid")])` if missing); verifies subject via `provider_status_in_workspace` / `resource_status_in_workspace` (`BookingNotFound` if `None`, `FreeBusyConflict` if `!= "active"`). Under lock order `Workspace(source) -> Membership -> IdempotencyRecord -> FreeBusyGrant`: creates `pending` grant (`IntegrityError -> FreeBusyConflict`), emits `free_busy_grant.created` outbox event + `record_free_busy_audit` in `source_workspace`.
    - `accept_grant(actor, workspace_id, grant_id, expected_etag, request_id, *, idempotency_key=None)`: requires `MANAGE_FREE_BUSY_GRANTS` + `APPOINTMENT_BOOKING` + `If-Match` (`428` missing, `400` malformed/`*`, `412` stale). Locks ONLY `target_workspace` (+ `Membership`) -> `IdempotencyRecord` -> `FreeBusyGrant.objects.select_for_update()`. Rejects if `grant.target_workspace_id != workspace_id` (`BookingNotFound`); rejects if `not can_accept_grant(grant.status, grant.expires_at, now)` (`FreeBusyStateConflict -> 409 invalid_state_transition`). Sets `status="active"`, `accepted_at=now`, increments `version`, emits `free_busy_grant.accepted` + audit in `target_workspace`.
    - `revoke_grant(actor, workspace_id, grant_id, expected_etag, request_id, *, idempotency_key=None)`: requires `MANAGE_FREE_BUSY_GRANTS` + `APPOINTMENT_BOOKING` + `If-Match`. Locks ONLY acting `workspace_id` (+ `Membership`) -> `IdempotencyRecord` -> `FreeBusyGrant.objects.select_for_update()`. Rejects if `workspace_id not in (grant.source_workspace_id, grant.target_workspace_id)` (`BookingNotFound`); rejects if `not can_revoke_grant(grant.status)` (`FreeBusyStateConflict -> 409 invalid_state_transition`). Sets `status="revoked"`, `revoked_at=now`, `revoked_by_workspace_id=workspace_id`, increments `version`, emits `free_busy_grant.revoked` + audit in acting workspace.
    - `query_free_busy(actor, workspace_id, query)`: validates `validate_coordination_range(start_date, end_date)` (`1..7` days), authorizes `READ_APPOINTMENTS` + `APPOINTMENT_BOOKING`. Fetches `FreeBusyGrant` with `pk=grant_id, target_workspace_id=workspace_id`; if missing or `not is_grant_effective(grant.status, grant.expires_at, now)` -> `BookingNotFound`. Computes UTC window `[start_date 00:00Z, (end_date + 1d) 00:00Z)`, queries ONLY `(occupied_start, occupied_end)` tuples for active appointments (`CONFIRMED`, `CHECKED_IN`, or `REQUESTED` with `approval_expires_at > now`) for `shared_provider_context(grant.source_workspace_id, grant.provider_id)` (if provider) or `AppointmentResource` (if resource), merges via `merge_half_open_intervals`, and returns strictly 6 top-level keys and 3-key opaque busy items (`occupied_start`, `occupied_end`, `reason: "unavailable"`).
  - **Completion check**: `uv run python -c "from apps.booking.bootstrap import free_busy_service; free_busy_service()"` succeeds.

---

### Phase 3 — HTTP Views, Transport, Staging Proxy & OpenAPI 3.1.0 (US1, US2, US3)

- [x] **T005 [US1][US2]** Implement thin HTTP views in `apps/booking/api/free_busy_views.py` and register routes in `apps/booking/api/urls.py` (depends on T004):
  - Expose `GET/POST /v1/free_busy_grants`, `GET /v1/free_busy_grants/{id}`, `POST /v1/free_busy_grants/{id}/accept`, `POST /v1/free_busy_grants/{id}/revoke`, and `GET /v1/cross_workspace_free_busy` with `Cache-Control: no-store`, `ETag: "v<version>"`, `Idempotent-Replayed`, dual-channel auth (`appointments:read` / `appointments:write`), and bilingual RFC 9457 Problem Details mapping.
  - **Completion check**: `uv run python -c "import apps.booking.api.urls"` succeeds.

- [x] **T006 [US1][US2]** Update session transport, staging Nginx, OpenAPI 3.1.0, and contract tests in `apps/identity/api/session_transport.py`, `deploy/staging/nginx.conf`, `modora/api/openapi.py`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py` (depends on T005):
  - In `apps/identity/api/session_transport.py`: add `/v1/free_busy_grants`, `/v1/free_busy_grants/`, and `/v1/cross_workspace_free_busy` alongside `/v1/schedule_coordination`.
  - In `deploy/staging/nginx.conf`: add `free_busy_grants|cross_workspace_free_busy` to the workspace-authenticated `/v1/` location regex.
  - In `modora/api/openapi.py`: add `FreeBusyGrant`, `FreeBusyGrantCreateRequest`, `FreeBusyGrantPage`, `CrossWorkspaceFreeBusy` schemas and the 5 new paths / 6 new operations (`175` total paths / `232` total operations).
  - Update `tests/test_openapi_contract.py` and `tests/test_staging_contract.py`.
  - **Completion check**: `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

---

### Phase 4 — Domain, Privacy, N+1 & Concurrency Tests (US1, US2, US3)

- [x] **T007 [P] [US1]** Add pure domain tests in `apps/booking/tests/test_free_busy_policy.py` (depends on T003):
  - Test `validate_grant_create` (valid provider/resource with/without `expires_at`, self-grant rejected, past/`>365d`/naive `expires_at` rejected, unknown keys rejected, invalid UUID/subject_type rejected), `is_grant_effective`, `can_accept_grant`, `can_revoke_grant`.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/booking/tests/test_free_busy_policy.py` passes.

- [x] **T008 [US1][US2][US3]** Add real PostgreSQL + Redis integration, privacy audit, N+1, and concurrency tests in `apps/booking/tests/test_free_busy_sharing.py` (depends on T006):
  - Full bilateral lifecycle via Session AND Bearer (`appointments:read`/`appointments:write`): create (`201`, `Idempotency-Key` replay & mismatch), grantor cannot `/accept` (`404`), unrelated Workspace C gets `404` on all endpoints, grantee `/accept` with `If-Match` (`428` missing, `412` stale, `200` active), duplicate open grant (`409 conflict`), re-grant after revoke succeeds, resource grant requires `resource_management` entitlement (`403`), non-owner session cannot create/accept/revoke (`404`).
  - **Privacy & Opaque Interval Proof**: create confirmed, checked-in, unexpired requested, cancelled, declined, expired-requested, and completed bookings in Workspace A (with sensitive customer names, emails, notes, service names, location names) for both a provider and a resource. Query `GET /v1/cross_workspace_free_busy` from Workspace B and assert:
    - Exact 6 top-level keys and exact 3 keys (`occupied_start`, `occupied_end`, `reason == "unavailable"`) on every interval.
    - Serialized JSON contains ZERO substrings of grantor workspace name/slug, provider display_name, resource name/code, customer name/email, service name, location name, or appointment IDs!
    - Cancelled/declined/expired/completed bookings are omitted; adjacent/overlapping bookings are coalesced.
    - Pending, revoked, and expired grants return `404 not_found`.
    - `CaptureQueriesContext` O(1) guard: query count is identical with 2 vs 10 appointments (`<= 6` queries).
  - **Transactional Outbox & Audit**: verify `free_busy_grant.{created,accepted,revoked}` events and `WorkspaceAuditEntry` rows are recorded ONLY in the acting workspace with zero PII keys.
  - **Real PostgreSQL `TransactionTestCase` Concurrency**:
    1. Race Grantor `POST /revoke` vs Grantee `POST /accept` on a `pending` grant: zero deadlocks, deterministic final state (`revoked` or `active`), valid version/audit.
    2. Race Grantor `POST /revoke` vs Grantee `GET /v1/cross_workspace_free_busy` on an `active` grant: clean serialization and immediate `404` on any query after revocation commits.
  - **Completion check**: `uv run python manage.py test apps.booking.tests.test_free_busy_sharing apps.booking.tests.test_schedule_coordination` passes with 0 failures.

- [x] **T009** Run full backend gate for 071 (depends on T007, T008):
  - Run `makemigrations --check --dry-run`, `ruff check .`, `ruff format --check` on touched backend files, `gitleaks`, `pytest` policy+OpenAPI+staging, and PostgreSQL+Redis `manage.py test` on `test_free_busy_sharing`, `test_schedule_coordination`, and `test_p6_exit_check`.

---

## FRONTEND LANE (`T010`–`T013`) — Parallel with Backend

**API Contract**: Implement strictly against [contracts/cross-workspace-free-busy.md](contracts/cross-workspace-free-busy.md).

- [x] **T010 [P] [US4]** Create `frontend/src/workspaces/freeBusyApi.ts` and add EN/AR `freeBusyMessages` in `frontend/src/i18n/messages.ts`:
  - Implement `FreeBusyGrantRecord`, `FreeBusyGrantPage`, `CrossWorkspaceFreeBusyResult`, `listFreeBusyGrants`, `getFreeBusyGrant`, `createFreeBusyGrant` (`Idempotency-Key`), `acceptFreeBusyGrant` (`If-Match` using `etag || "v" + version`), `revokeFreeBusyGrant` (`If-Match`), and `queryCrossWorkspaceFreeBusy`.
  - Add complete EN/AR labels in `frontend/src/i18n/messages.ts` (`freeBusyMessages`) for grant creation, direction/status badges, Accept / Revoke `<dialog>` confirmation, opaque free/busy query form, `"Unavailable"` / `"غير متاح"` block labels, entitlement notice, and error alerts.
  - **Completion check**: `cd frontend && npm run typecheck` passes.

- [x] **T011 [US4]** Create `frontend/src/workspaces/WorkspaceFreeBusySharing.tsx` and mount it in `frontend/src/workspaces/WorkspacePage.tsx` (depends on T010):
  - Mount in `WorkspacePage.tsx` for both owners (`canManage={true}`) and active staff (`canManage={false}`) — ensure defensive loading (`403 entitlement_required` shows localized notice; transport errors degrade gracefully without breaking existing `WorkspacePage` E2E specs; `401` dispatches `workspace-authority-lost`).
  - Owner grant management: create outgoing grant form (target workspace UUID, `provider` / `resource` toggle, subject selector from workspace providers/resources with manual UUID fallback, optional expiry), grant list with direction/status filters, Accept button for incoming `pending` grants, and Revoke button opening an accessible `<dialog>` for `pending`/`active` grants.
  - Partner free/busy query section (owner + staff): select active incoming grant + 1–7 day date range, query `GET /v1/cross_workspace_free_busy`, render opaque busy blocks with `<bdi dir="ltr">` UTC timestamps and `"Unavailable"` / `"غير متاح"` labels.
  - Zero horizontal overflow at 320px RTL.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` passes.

- [x] **T012 [US4]** Add bilingual Playwright E2E suite in `frontend/tests/workspace-free-busy.spec.ts` (depends on T011):
  - Cover EN (LTR desktop) and AR (RTL 320px mobile + desktop):
    1. Create outgoing provider grant (`POST /v1/free_busy_grants`), verify `pending` badge.
    2. Accept incoming `pending` grant (`POST /v1/free_busy_grants/{id}/accept` with `If-Match`), verify `active` badge.
    3. Query `GET /v1/cross_workspace_free_busy` for active incoming grant, verify opaque busy intervals render with `"Unavailable"` / `"غير متاح"` and zero private booking details.
    4. Revoke active grant via `<dialog>` (`POST /v1/free_busy_grants/{id}/revoke` with `If-Match`).
    5. Verify `409` conflict / `412` stale error notices and zero horizontal overflow at 320px RTL.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npx playwright test tests/workspace-free-busy.spec.ts tests/workspace-schedule-coordination.spec.ts` passes with 0 failures.

- [x] **T013 [US4]** Verify zero regressions on existing `WorkspacePage` Playwright specs (`tests/workspace-providers.spec.ts`, `tests/workspace-schedule.spec.ts`, `tests/workspace-staff.spec.ts`) (depends on T012):
  - **Completion check**: `cd frontend && npx playwright test tests/workspace-free-busy.spec.ts tests/workspace-schedule-coordination.spec.ts tests/workspace-providers.spec.ts tests/workspace-schedule.spec.ts` passes with 0 failures.

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
