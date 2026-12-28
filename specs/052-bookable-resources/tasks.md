# Tasks: Register Bookable Resources (P7.01)

**Feature**: `052-bookable-resources`  
**Branch**: `feat/exclusive-resources`  
**Design references**: [spec.md](spec.md) · [data-model.md](data-model.md) · [contracts/bookable-resources.md](contracts/bookable-resources.md) · [plan.md](plan.md)

## Parallel Ownership Rules

- **Backend Track (`backend-impl`)** owns ONLY files under `apps/`, `modora/`, `deploy/`, and `tests/` (`T001`–`T011`).
- **Frontend Track (`frontend-impl`)** owns ONLY files under `frontend/` (`T012`–`T015`).
- **Zero shared files** exist between Backend and Frontend tracks. Both tracks can execute in parallel immediately because every URL, header, query parameter, payload schema, ETag format, and error code is locked in [contracts/bookable-resources.md](contracts/bookable-resources.md).
- **Strict DDD Guardrails**:
  - `apps/*/domain/` MUST NOT import Django, DRF, Celery, or Redis.
  - `apps/catalog/api/` MUST NOT import `domain/`, ORM `models`, or `infrastructure/`.
  - `apps/catalog/application/` MUST NOT import `infrastructure/` directly (wire via `apps/catalog/bootstrap.py`).
  - Zero cross-app ORM ForeignKeys between `catalog.BookableResource` and `workspaces.Branch`/`Department` (use UUID fields + `apps/workspaces/application/permissions.py` public interface).

---

## Phase 1 — Entitlement, Permissions, Pure Domain Rules & Persistence (Backend Track)

**Goal**: Register `resource_management` entitlement, resource RBAC/audit/webhook vocabularies, pure `BookableResource` domain rules, and PostgreSQL migrations.

- [ ] **T001 [P]** Extend workspace entitlement, RBAC, audit, and plan-access domain modules in `apps/workspaces/domain/entitlements.py`, `apps/workspaces/domain/plan_access.py`, `apps/workspaces/domain/permissions.py`, `apps/workspaces/domain/audit.py`, and `apps/workspaces/domain/support_access.py`:
  - In `apps/workspaces/domain/entitlements.py`: add `RESOURCE_MANAGEMENT = "resource_management"`, include it in `is_known_module`, and require `unit_limit is None` in `has_valid_unit_limit`.
  - In `apps/workspaces/domain/plan_access.py`: append `RESOURCE_MANAGEMENT` to `KNOWN_MODULES` and add `RESOURCE_MANAGEMENT: {"en": "Resource Management", "ar": "إدارة الموارد"}` to `MODULE_LABELS`.
  - In `apps/workspaces/domain/permissions.py`: add `READ_RESOURCES = "resources:read"` (`_STAFF_OPERATIONAL`) and `WRITE_RESOURCES = "resources:write"` (`_OWNER_ONLY`).
  - In `apps/workspaces/domain/audit.py` and `apps/workspaces/domain/support_access.py`: add `RESOURCE_CREATED`, `RESOURCE_UPDATED`, `RESOURCE_ACTIVATED`, `RESOURCE_DEACTIVATED`, `RESOURCE_ARCHIVED`, `RESOURCE_AUDIT_ACTIONS`, and register all 5 in `ALLOWED_AUDIT_ACTIONS`.
  - **Completion check**: `uv run python -c "import apps.workspaces.domain.entitlements, apps.workspaces.domain.plan_access, apps.workspaces.domain.permissions, apps.workspaces.domain.audit, apps.workspaces.domain.support_access"` succeeds with zero Django imports.

- [ ] **T002 [P]** Implement pure `BookableResource` domain rules in `apps/catalog/domain/resources.py` and register webhook events in `apps/integrations/domain/webhooks.py` and `apps/integrations/application/events.py`:
  - In `apps/catalog/domain/resources.py` (new, pure Python — zero Django/DB/Redis imports): define `RESOURCE_TYPES = ("room", "court", "equipment", "chair", "bay", "table", "other")`, `RESOURCE_STATUSES = ("active", "inactive", "archived")`, `RESOURCE_ACTIONS = ("activate", "deactivate", "archive")`, `CODE_PATTERN`, `MAX_NAME_LENGTH = 120`, `MAX_DESCRIPTION_LENGTH = 500`, `CREATE_FIELDS`, `PATCH_FIELDS`. Implement `validate_resource_code`, `validate_resource_type`, `validate_resource_status_filter`, `validate_resource_create`, `validate_resource_patch`, `resolve_resource_scope` (enforcing [data-model.md](data-model.md) §3.2 coherence matrix), and `next_resource_status` (enforcing [data-model.md](data-model.md) §3.1 transitions). Reuse `validate_bilingual_text` from `apps.catalog.domain.profile`.
  - In `apps/integrations/domain/webhooks.py`: add `"resource.created"`, `"resource.updated"`, `"resource.activated"`, `"resource.deactivated"`, `"resource.archived"` to `ALLOWED_EVENT_TYPES`.
  - In `apps/integrations/application/events.py`: add `record_resource_event(...)` emitting minimal PII-free `Event` + `WebhookDelivery` outbox records inside the caller's active transaction per [contracts/bookable-resources.md](contracts/bookable-resources.md) §3.
  - **Completion check**: `uv run python -c "import apps.catalog.domain.resources, apps.integrations.domain.webhooks"` succeeds.

- [ ] **T003** Add `BookableResource` model, workspace entitlement/audit constraint updates, migrations, and workspace application helpers in `apps/workspaces/models.py`, `apps/workspaces/migrations/0009_resource_management_entitlement_and_audit.py`, `apps/workspaces/application/entitlements.py`, `apps/workspaces/application/audit.py`, `apps/workspaces/management/commands/grant_resource_management.py`, `apps/catalog/models.py`, and `apps/catalog/migrations/0009_bookable_resource.py` (depends on T001, T002):
  - In `apps/workspaces/models.py` + `0009_resource_management_entitlement_and_audit.py`: expand `WorkspaceEntitlement.workspace_entitlement_valid_module_limit` to allow `"resource_management"` with `unit_limit__isnull=True`, and expand `WorkspaceAuditEntry.workspace_audit_valid_action` to allow all 5 `resource.*` actions per [data-model.md](data-model.md) §2.
  - In `apps/workspaces/application/entitlements.py` and `apps/workspaces/management/commands/grant_resource_management.py` (new): add `grant_resource_management(workspace_id)` and matching operator management command.
  - In `apps/workspaces/application/audit.py`: add `record_resource_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id)` requiring `connection.in_atomic_block`, validating `action in RESOURCE_AUDIT_ACTIONS`, and rejecting forbidden PII keys (`name`, `description`, `email`, `phone`, `token`).
  - In `apps/catalog/models.py` + `0009_bookable_resource.py`: add `BookableResource` with all fields, 6 constraints (`catalog_resource_unique_loc_code`, `catalog_resource_valid_type`, `catalog_resource_valid_status`, `catalog_resource_positive_version`, `catalog_resource_valid_timestamps`, `catalog_resource_scope_hierarchy`), and 4 indexes per [data-model.md](data-model.md) §1.1.
  - **Completion check**: `uv run python manage.py makemigrations --check --dry-run` passes with zero drift.

**Checkpoint (Phase 1)**: All schemas, constraints, migrations, domain policies, and cross-module workspace/integration primitives are ready.

---

## Phase 2 — Resource Application Service, Rate Limits & Wiring (Backend Track)

**Goal**: Implement `ResourceService` (CRUD, explicit lifecycle transitions, `ActorScope` filtering, `resource_management` entitlement gating, optional `Idempotency-Key`, `If-Match`, deterministic locking, transactional events & audit) plus the P7.02 read selector DTO.

- [ ] **T004 [US1][US2][US3][US4]** Define resource application ports, rate-limit settings/adapter, and wiring in `apps/catalog/application/ports.py`, `modora/settings.py`, `apps/catalog/infrastructure/rate_limits.py`, and `apps/catalog/bootstrap.py` (depends on T003):
  - In `apps/catalog/application/ports.py`: add `ResourceSnapshot`, `ResourcePage`, `BookableResourceInfo`, `ResourceNotFound`, `ResourceValidation`, `ResourceConflict`, `ResourceStateConflict`, `StaleResource`, `ResourcePreconditionRequired`, and `ResourceEntitlementRequired`.
  - In `modora/settings.py`: add `CATALOG_RESOURCE_RATE_NAMESPACE = "modora:catalog:resources:v1"` and `CATALOG_RESOURCE_LIMITS = {"read": (("account_workspace", 60, 60), ("source", 120, 60)), "write": (("account_workspace", 30, 60), ("source", 60, 60))}`.
  - In `apps/catalog/infrastructure/rate_limits.py`: add `ResourceAdmission(_CatalogAdmission)` using `"catalog.resources.limit"` and `"CATALOG_RESOURCE_LIMITS"`.
  - In `apps/catalog/bootstrap.py`: add `resource_service()` wiring `ResourceService` with `current_account_id`, `locked_account_id`, `ResourceAdmission`, and `PostgresLocks`.
  - **Completion check**: `uv run python -c "import apps.catalog.application.ports, apps.catalog.infrastructure.rate_limits"` succeeds.

- [ ] **T005 [US1][US2][US3][US4]** Implement `ResourceService` and P7.02 read selector in `apps/catalog/application/resources.py` (depends on T002, T003, T004):
  - Implement `list`, `list_by_credential`, `read`, `read_by_credential`, `create`, `create_by_credential`, `update`, `update_by_credential`, `transition`, and `transition_by_credential` enforcing:
    1. Authority before entitlement (`resolve_membership_scope` / `owner_membership_for` or `require_active_credential(..., lock=...)` -> rate limit -> `require_module_access(workspace_id, RESOURCE_MANAGEMENT)` mapping `EntitlementRequired` to `ResourceEntitlementRequired`).
    2. Cursor pagination (`SignedCursorCodec("catalog.resources.cursor")`, `(created_at, id)` order), allow-listed filters (`location_id`, `resource_type`, `status`, `branch_id`, `department_id`), and `scope_location_filter(scope)` / `scope_allows_target(...)` fail-closed `ResourceNotFound`.
    3. Deterministic lock order (`PostgresLocks.set_timeout()` -> `Workspace` -> `Membership`/`ApiCredential` -> `Location` -> `BookableResource.select_for_update()`), mapping `IntegrityError` on `catalog_resource_unique_loc_code` to `ResourceConflict`.
    4. Active same-workspace `Location` validation (`400` on create/move if missing/inactive/foreign), scope defaulting & coherence via `resolve_resource_scope` + `validate_active_org_scope`.
    5. Required `If-Match` on `update` (exact `"v<version>"`), optional `If-Match` on `transition`, no-op short-circuit on unchanged `update`, `archived` edit guard (`ResourceStateConflict`), and active-location + active-org-scope guard on `activate` (`ResourceStateConflict`).
    6. Optional `IdempotencyService().run_atomic(...)` for `create` (`201`), `update` (`200`), and `transition` (`200`) returning original status and `replayed` flag.
    7. Atomic `record_resource_event(...)` + `record_resource_audit(...)` inside `transaction.atomic(durable=True)`.
  - Implement public P7.02 helper `get_active_resources_for_booking(workspace_id, location_id, resource_ids) -> tuple[BookableResourceInfo, ...]` ordered by `id`.
  - **Completion check**: `uv run python -c "from apps.catalog.bootstrap import resource_service; resource_service()"` succeeds.

---

## Phase 3 — HTTP Endpoints, Session Transport, OpenAPI 3.1.0 & Staging Proxy (Backend Track)

**Goal**: Expose all 5 resource paths / 7 operations via thin API views, wire session middleware/CSRF/Origin, publish OpenAPI 3.1.0 (`95` paths / `126` ops), and update staging Nginx routing.

- [ ] **T006 [US1][US2][US3][US4]** Implement thin resource API views, serializers, transport error mapping, and URL routing in `apps/catalog/api/transport.py`, `apps/catalog/api/serializers.py`, `apps/catalog/api/resource_views.py`, `apps/catalog/api/urls.py`, and `apps/identity/api/session_transport.py` (depends on T005):
  - In `apps/catalog/api/transport.py`: add `RESOURCE_PROBLEM_OVERRIDES` and `resource_problem` covering all bilingual error messages in [contracts/bookable-resources.md](contracts/bookable-resources.md) §4 (including `not_found`, `conflict`, `invalid_state_transition`, `precondition_required`, `precondition_failed`, `entitlement_required`).
  - In `apps/catalog/api/serializers.py`: add `_RESOURCE_QUERY_KEYS`, `parse_resource_body`, `parse_resource_action_body` (strict empty JSON object `{}`), `parse_resource_list_query` (`limit`, `cursor`, `location_id`, `resource_type`, `status`, `branch_id`, `department_id`), and `build_resource_page_link`.
  - In `apps/catalog/api/resource_views.py` (new — import ONLY from `application/`, `bootstrap.py`, `serializers.py`, `transport.py`; NEVER `domain/`, `models`, or `infrastructure/`): implement `resources_collection_endpoint`, `resource_detail_endpoint`, `resource_activate_endpoint`, `resource_deactivate_endpoint`, and `resource_archive_endpoint` with dual-channel session + Bearer (`catalog:read` / `catalog:write`), CSRF, `ETag`, `If-Match`, optional `Idempotency-Key`, `Idempotent-Replayed: true` (preserving original `201`/`200` status on replay), and RFC 9457 error mapping.
  - In `apps/catalog/api/urls.py`: register `resources`, `resources/<uuid:resource_id>`, `resources/<uuid:resource_id>/activate`, `resources/<uuid:resource_id>/deactivate`, and `resources/<uuid:resource_id>/archive`.
  - In `apps/identity/api/session_transport.py`: add `path == "/v1/resources" or path.startswith("/v1/resources/")` to `is_catalog_path(path)`.
  - **Completion check**: `uv run python -c "import apps.catalog.api.resource_views, apps.catalog.api.urls"` succeeds.

- [ ] **T007 [US1][US2][US4]** Update OpenAPI 3.1.0, staging Nginx proxy, and contract tests in `modora/api/openapi.py`, `deploy/staging/nginx.conf`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py` (depends on T006):
  - In `modora/api/openapi.py`: add schemas `BookableResource`, `BookableResourceCreateRequest`, `BookableResourcePatchRequest`, `BookableResourcePage`, and register all 5 paths / 7 operations (`listResources`, `createResource`, `getResource`, `updateResource`, `activateResource`, `deactivateResource`, `archiveResource`) per [contracts/bookable-resources.md](contracts/bookable-resources.md).
  - In `tests/test_openapi_contract.py`: add the 5 new paths to `EXPECTED_METHODS` and update expected counts to `95` paths and `126` operations.
  - In `deploy/staging/nginx.conf` and `tests/test_staging_contract.py`: add `resources` to the private `/v1/...` proxy regex block and assert `/v1/resources`, `/v1/resources/{id}`, `/v1/resources/{id}/activate`, `/v1/resources/{id}/deactivate`, and `/v1/resources/{id}/archive` match.
  - **Completion check**: `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

---

## Phase 4 — Backend Verification Suite (Backend Track)

**Goal**: Prove all pure domain rules, entitlements, RBAC, `ActorScope` isolation, dual-channel contracts, webhooks/audits, and real PostgreSQL concurrency invariants.

- [ ] **T008 [P] [US1][US2][US3]** Add pure domain policy and entitlement tests in `apps/catalog/tests/test_resource_policy.py`, `apps/workspaces/tests/test_entitlement_policy.py`, and `apps/workspaces/tests/test_entitlements.py` (depends on T001, T002, T003):
  - In `apps/catalog/tests/test_resource_policy.py` (new): test `validate_resource_code`, `validate_resource_type`, `validate_resource_create`/`patch` (including rejection of `status` in body), full `resolve_resource_scope` coherence truth table, and full `next_resource_status` state transition table.
  - In `apps/workspaces/tests/test_entitlement_policy.py` and `apps/workspaces/tests/test_entitlements.py`: verify `RESOURCE_MANAGEMENT` is a known unlimited module (`unit_limit=None`, rejects integer limit `0`), `require_module_access`, and idempotent `grant_resource_management` command (including unknown workspace `CommandError`).
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/catalog/tests/test_resource_policy.py apps/workspaces/tests/test_entitlement_policy.py apps/workspaces/tests/test_entitlements.py apps/workspaces/tests/test_plan_access.py` passes.

- [ ] **T009 [P] [US1][US2][US3][US4]** Add comprehensive PostgreSQL API, RBAC, entitlement, `ActorScope`, dual-channel, idempotency, webhook, and audit tests in `apps/catalog/tests/test_resources.py` (depends on T007):
  - Entitlement gating: `403 entitlement_required` when disabled; authority-before-entitlement ordering (`401` unauthenticated, `404` foreign workspace before `403`).
  - Full CRUD & lifecycle via Session AND Bearer (`catalog:read` / `catalog:write`): all 7 resource types, case-insensitive `(location, code)` conflict `409`, same code allowed at different locations, `If-Match` `428`/`412`, no-op `PATCH` emits zero events/audits, `status` rejected in `PATCH`, `deactivate -> activate -> archive` transitions, `activate` blocked when location inactive or org scope archived (`409`), `archived` rejects `PATCH`/transitions (`409`), optional `Idempotency-Key` replay (`201`/`200` + `Idempotent-Replayed: true`) and payload mismatch (`409 idempotency_key_reused`), missing Bearer scope (`403 permission_denied`), cross-tenant isolation (`404`/`400`), bilingual EN/AR Problem Details, cursor pagination & filters, and `get_active_resources_for_booking` selector DTO verification.
  - `ActorScope` enforcement: solo unscoped workspace compatibility, location scope inheritance & narrowing, branch-scoped and department-scoped `receptionist`/`provider` read filtering and uniform `404` on out-of-scope targets, fail-closed `404` when assigned branch/department is archived, and staff write denial.
  - Transactional outbox & audit verification: all 5 `resource.*` events and `WorkspaceAuditEntry` rows committed atomically with zero PII (`name`/`description` excluded); rolled-back writes record zero events and zero audit rows.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/catalog/tests/test_resources.py` passes.

- [ ] **T010 [US2][US4]** Add real PostgreSQL `TransactionTestCase` concurrency tests in `apps/catalog/tests/test_resource_concurrency.py` (depends on T007):
  - **Race 1 (Concurrent duplicate `(location, code)` creation)**: Two parallel `POST /v1/resources` with the same `(location_id, code)` and distinct idempotency keys -> exactly one `201` and one `409 conflict`, one DB row, one `resource.created` event, one audit entry.
  - **Race 2 (Concurrent lifecycle / stale edit race)**: Parallel `deactivate` vs `archive` (and parallel `PATCH` with the same `If-Match` ETag) -> deterministic serialization with consistent `version`, no lost updates, and exact event/audit count parity with committed mutations.
  - **Race 3 (Concurrent Bearer credential revocation vs resource write)**: Revoking a `catalog:write` credential concurrently with a Bearer create/transition produces either a clean committed write before revocation or `401` after revocation, with zero post-revocation mutations.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/catalog/tests/test_resource_concurrency.py` passes on PostgreSQL.

- [ ] **T011** Run full backend verification gate (depends on T008, T009, T010):
  - Run `uv run ruff check . && uv run ruff format --check . && bash scripts/verify-backend.sh && gitleaks detect --no-git --source . --redact`.

---

## Phase 5 — User Story 5: Bilingual AR/EN RTL/LTR Bookable Resources UI (Frontend Track — Parallel with Backend)

**Goal**: Deliver the Bookable Resources API client, bilingual AR/EN RTL/LTR management & staff read-only UI, `planAccessApi` module union update, and full Playwright E2E coverage.

- [ ] **T012 [P] [US5]** Create `frontend/src/workspaces/resourceApi.ts`, update `frontend/src/workspaces/planAccessApi.ts`, and add bilingual messages in `frontend/src/i18n/messages.ts`:
  - In `frontend/src/workspaces/planAccessApi.ts`: add `"resource_management"` to `PlanModuleAccess["module_code"]`.
  - In `frontend/src/workspaces/resourceApi.ts` (new): define `ResourceType`, `ResourceStatus`, `BookableResourceRecord`, `BookableResourcePage`, `BookableResourceCreatePayload`, `BookableResourcePatchPayload`, `ResourceApiError`, and implement `listResources`, `getResource`, `createResource`, `updateResource`, `activateResource`, `deactivateResource`, `archiveResource` with defensive `results` normalization, CSRF, `Modora-Workspace`, `If-Match`, `Idempotency-Key`, and `Accept-Language`.
  - In `frontend/src/i18n/messages.ts`: add complete EN/AR `resourceMessages` (headings, empty state, entitlement disabled notice, all 7 resource types, all 3 statuses, filters, form fields/validation, lifecycle buttons, archive `<dialog>` confirmation, stale conflict & error guidance).
  - **Completion check**: `cd frontend && npm run typecheck` passes.

- [ ] **T013 [P] [US5]** Build `frontend/src/workspaces/WorkspaceResources.tsx` (depends on T012):
  - Implement bilingual EN/AR RTL/LTR component accepting `{ locale, workspace, canWrite }`:
    - Gracefully render localized entitlement-disabled notice on `403 entitlement_required` (never dispatching `workspace-authority-lost`).
    - Dispatch `workspace-authority-lost` ONLY on real API `401 authentication_required` or `404 not_found` (never on `transport_error` or `403 entitlement_required`).
    - Provide filters (`location_id`, `resource_type`, `status`) and cursor pagination (`Previous`/`Next`).
    - In owner mode (`canWrite=true`): create/edit form (location selector, EN/AR names, code, type selector, optional EN/AR descriptions, optional branch & cascading department selectors defaulting to the selected location's scope), retry-safe `Idempotency-Key`, `If-Match` on edit & transitions, `412` stale conflict & `409` duplicate/invalid-transition recovery, explicit `Deactivate` / `Activate` / `Archive` buttons, and an accessible `<dialog>` confirmation modal for irreversible archiving; archived rows render no edit/transition buttons.
    - In staff mode (`canWrite=false`): render read-only scoped resource list with zero write controls.
  - **Completion check**: `cd frontend && npm run typecheck && npm run lint` passes.

- [ ] **T014 [US5]** Mount `WorkspaceResources` in `frontend/src/workspaces/WorkspacePage.tsx` (depends on T013):
  - Mount `<WorkspaceResources key={"resources:" + workspace.id + ":" + session.account.email} locale={locale} workspace={workspace.id} canWrite />` for workspace owners (after `WorkspaceLocations`).
  - Mount `<WorkspaceResources key={"staff-resources:" + staffContext.workspace.id + ":" + session.account.email} locale={locale} workspace={staffContext.workspace.id} canWrite={false} />` for active staff members.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` passes.

- [ ] **T015 [US5]** Update schedule mock routes and add bilingual Playwright E2E suite in `frontend/tests/workspace-schedule.spec.ts` and `frontend/tests/workspace-resources.spec.ts` (depends on T014):
  - In `frontend/tests/workspace-schedule.spec.ts`: add `case "/v1/resources":` to the empty-page mock switch block alongside `/v1/branches` and `/v1/departments`.
  - In `frontend/tests/workspace-resources.spec.ts` (new): cover EN (LTR desktop) and AR (RTL, 320px mobile with zero horizontal overflow + desktop):
    1. `403 entitlement_required` renders localized entitlement notice without authority-loss concealment.
    2. Venue workflow setup: owner creates `pitch-1` (`court`), `room-a` (`room`), and `proj-1` (`equipment`), edits with `If-Match` (including `412` stale conflict reload & retry), filters by type/status, deactivates -> reactivates -> archives via `<dialog>` confirmation (confirming archived row has no edit/transition buttons).
    3. Scoped staff member sees read-only resource list and conceals immediately on `404` authority loss.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes with **0 failed** across the entire Playwright suite.
