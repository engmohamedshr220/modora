# Tasks: Define Departures or Session Occurrences (P8.01)

**Feature**: `054-capacity-occurrences`  
**Branch**: `feat/capacity-reservations`  
**Design references**: [spec.md](spec.md) · [data-model.md](data-model.md) · [contracts/capacity-occurrences.md](contracts/capacity-occurrences.md) · [plan.md](plan.md)

## Parallel Ownership Rules

- **Backend Track (`backend`)** owns ONLY files under `apps/`, `modora/`, `deploy/`, and `tests/` (`T001`–`T012`).
- **Frontend Track (`frontend`)** owns ONLY files under `frontend/` (`T013`–`T016`).
- **Zero shared files** exist between Backend and Frontend tracks. Both tracks can execute in parallel immediately because every URL, header, query parameter, payload schema, ETag format, credential scope, and error code is locked in [contracts/capacity-occurrences.md](contracts/capacity-occurrences.md).
- **Strict DDD Guardrails**:
  - `apps/*/domain/` MUST NOT import Django, DRF, Celery, Redis, or another app's `domain/`.
  - `apps/booking/api/` MUST NOT import `domain/`, ORM `models`, or `infrastructure/`.
  - `apps/booking/application/` MUST NOT import `infrastructure/` directly (wire via `apps/booking/bootstrap.py`) and MUST NOT import `apps/catalog/models.py` (use `apps/catalog/application/capacity_offerings.py` DTO selectors).
  - Zero cross-app ORM ForeignKeys from `booking.Occurrence` to `catalog.Service`/`Location`/`Provider` or `workspaces.Branch`/`Department` (use UUID fields + public application interfaces).

---

## Phase 1 — Entitlement, Permissions, Credential Scopes, Pure Domain Rules & Persistence (Backend Track)

**Goal**: Register `capacity_booking` entitlement, occurrence RBAC/audit/webhook vocabularies, `capacity:read`/`capacity:write` scopes (with widened `scope_mask`), pure `Occurrence` domain rules, `catalog` application DTO selectors, and PostgreSQL migrations.

- [x] **T001 [P]** Extend workspace entitlement, plan-access, RBAC, and audit domain modules in `apps/workspaces/domain/entitlements.py`, `apps/workspaces/domain/plan_access.py`, `apps/workspaces/domain/permissions.py`, `apps/workspaces/domain/audit.py`, and `apps/workspaces/domain/support_access.py`:
  - In `apps/workspaces/domain/entitlements.py`: add `CAPACITY_BOOKING = "capacity_booking"`, include it in `is_known_module`, and require `unit_limit is None` in `has_valid_unit_limit`.
  - In `apps/workspaces/domain/plan_access.py`: append `CAPACITY_BOOKING` to `KNOWN_MODULES` and add `CAPACITY_BOOKING: {"en": "Capacity Booking", "ar": "حجز السعة والرحلات"}` to `MODULE_LABELS`.
  - In `apps/workspaces/domain/permissions.py`: add `READ_OCCURRENCES = "occurrences:read"` (`_STAFF_OPERATIONAL`) and `WRITE_OCCURRENCES = "occurrences:write"` (`_OWNER_ONLY`).
  - In `apps/workspaces/domain/audit.py` and `apps/workspaces/domain/support_access.py`: add `OCCURRENCE_CREATED`, `OCCURRENCE_UPDATED`, `OCCURRENCE_CAPACITY_CHANGED`, `OCCURRENCE_CLOSED`, `OCCURRENCE_REOPENED`, `OCCURRENCE_CANCELLED`, `OCCURRENCE_AUDIT_ACTIONS`, and register all 6 in `ALLOWED_AUDIT_ACTIONS`.
  - **Completion check**: `uv run python -c "import apps.workspaces.domain.entitlements, apps.workspaces.domain.plan_access, apps.workspaces.domain.permissions, apps.workspaces.domain.audit, apps.workspaces.domain.support_access"` succeeds with zero Django imports.

- [x] **T002 [P]** Extend integration credential scopes and webhook events in `apps/integrations/domain/credentials.py`, `apps/integrations/domain/webhooks.py`, and `apps/integrations/application/events.py`:
  - In `apps/integrations/domain/credentials.py`: add `CAPACITY_READ = "capacity:read"` (`16384`) and `CAPACITY_WRITE = "capacity:write"` (`32768`) to `SCOPE_BITS` (total max mask `65535`).
  - In `apps/integrations/domain/webhooks.py`: add `"occurrence.created"`, `"occurrence.updated"`, `"occurrence.capacity_changed"`, `"occurrence.closed"`, `"occurrence.reopened"`, `"occurrence.cancelled"` to `ALLOWED_EVENT_TYPES`.
  - In `apps/integrations/application/events.py`: add `record_occurrence_event(...)` emitting minimal PII-free `Event` + `WebhookDelivery` outbox records inside the caller's active transaction per [contracts/capacity-occurrences.md](contracts/capacity-occurrences.md) §3 (strictly excluding `title` and display names; conditionally including `previous_status` on transitions and `previous_total_capacity` on `occurrence.capacity_changed`).
  - **Completion check**: `uv run python -c "import apps.integrations.domain.credentials, apps.integrations.domain.webhooks"` succeeds.

- [x] **T003 [P]** Implement pure `Occurrence` domain rules in `apps/booking/domain/occurrences.py` and read-only catalog DTO selectors in `apps/catalog/application/capacity_offerings.py`:
  - In `apps/booking/domain/occurrences.py` (new, pure Python — ZERO Django/DRF/Redis/Celery/cross-app imports): define `OCCURRENCE_STATUSES`, `OCCURRENCE_ACTIONS`, `MIN_CAPACITY = 1`, `MAX_CAPACITY = 100_000`, `MIN_OCCURRENCE_DURATION = timedelta(minutes=1)`, `MAX_OCCURRENCE_DURATION = timedelta(days=30)`, `MAX_OCCURRENCE_RANGE = timedelta(days=93)`, `CODE_PATTERN`, `MAX_TITLE_LENGTH = 120`, `CREATE_FIELDS`, `PATCH_FIELDS`. Implement `format_etag`, `parse_etag`, `validate_occurrence_code`, `validate_occurrence_title`, `validate_occurrence_capacity`, `validate_occurrence_timestamp`, `validate_occurrence_window`, `validate_occurrence_range`, `validate_occurrence_status_filter`, `validate_occurrence_create`, `validate_occurrence_patch` (rejecting `status`, `service_id`, `reserved_quantity`), `resolve_occurrence_scope` (enforcing [data-model.md](data-model.md) §4.2 coherence matrix), and `next_occurrence_status` (enforcing [data-model.md](data-model.md) §4.1 transitions).
  - In `apps/catalog/application/capacity_offerings.py` (new): implement frozen DTOs (`CapacityServiceInfo`, `CapacityLocationInfo`, `CapacityProviderInfo`) and selectors (`get_active_capacity_service`, `get_active_capacity_location`, `get_active_capacity_provider`, and O(1) batched `get_capacity_display_maps`) per [data-model.md](data-model.md) §6.1.
  - **Completion check**: `uv run python -c "import apps.booking.domain.occurrences, apps.catalog.application.capacity_offerings"` succeeds.

- [x] **T004** Add PostgreSQL models, constraint updates, migrations, and workspace helpers in `apps/workspaces/models.py`, `apps/workspaces/migrations/0010_capacity_booking_entitlement_and_audit.py`, `apps/workspaces/application/entitlements.py`, `apps/workspaces/application/audit.py`, `apps/workspaces/management/commands/grant_capacity_booking.py`, `apps/integrations/models.py`, `apps/integrations/migrations/0014_capacity_credential_scopes.py`, `apps/booking/models.py`, and `apps/booking/migrations/0011_capacity_occurrence.py` (depends on T001, T002, T003):
  - In `apps/workspaces/models.py` + `0010_capacity_booking_entitlement_and_audit.py`: expand `workspace_entitlement_valid_module_limit` for `"capacity_booking"` (`unit_limit__isnull=True`) and expand `workspace_audit_valid_action` for all 6 `occurrence.*` actions per [data-model.md](data-model.md) §2.
  - In `apps/workspaces/application/entitlements.py` and `apps/workspaces/management/commands/grant_capacity_booking.py` (new): add `grant_capacity_booking(workspace_id)` and matching operator command.
  - In `apps/workspaces/application/audit.py`: add `record_occurrence_audit(workspace_id, actor_id, *, action, occurred_at, metadata, request_id)` requiring `connection.in_atomic_block`, validating `action in OCCURRENCE_AUDIT_ACTIONS`, and rejecting forbidden PII/free-text keys (`title`, `name`, `description`, `email`, `phone`, `token`).
  - In `apps/integrations/models.py` + `0014_capacity_credential_scopes.py`: widen `ApiCredential.scope_mask` to `PositiveIntegerField()` and update `api_cred_valid_scopes` constraint to `scope_mask__gte=1, scope_mask__lte=65535` per [data-model.md](data-model.md) §3.
  - In `apps/booking/models.py` + `0011_capacity_occurrence.py`: add `Occurrence` with all fields, 7 constraints (`booking_occ_unique_ws_code`, `booking_occ_valid_status`, `booking_occ_time_bounds`, `booking_occ_capacity_bounds`, `booking_occ_scope_hierarchy`, `booking_occ_positive_version`, `booking_occ_valid_timestamps`), and 4 indexes per [data-model.md](data-model.md) §1.1.
  - **Completion check**: `uv run python manage.py makemigrations --check --dry-run` passes with zero drift.

**Checkpoint (Phase 1)**: All schemas, constraints, migrations, pure domain policies, credential scopes, and cross-module catalog/workspace/integration primitives are ready.

---

## Phase 2 — Occurrence Application Service, Authority & Wiring (Backend Track)

**Goal**: Extend `BookingAuthority` for distinct session permission vs Bearer scope, implement `OccurrenceService` (CRUD, explicit lifecycle transitions, `ActorScope` filtering, `capacity_booking` entitlement gating, optional `Idempotency-Key`, `If-Match`, deterministic locking, O(1) batched display enrichment, transactional events & audit) plus P8.02/P8.03 row-locking primitives.

- [x] **T005 [US1][US2][US3][US4]** Update `BookingAuthority` and wire `occurrence_service()` in `apps/booking/application/authority.py`, `apps/booking/application/occurrences.py`, and `apps/booking/bootstrap.py` (depends on T003, T004):
  - In `apps/booking/application/authority.py`: add optional `credential_scope=None` keyword parameter to `authorize_scoped` and `authorize` so Bearer credentials check `credential_scope or permission` while session members check `permission` (100% backward-compatible with all existing callers).
  - In `apps/booking/application/occurrences.py` (new): implement typed exceptions (`OccurrenceNotFound`, `OccurrenceValidation`, `OccurrenceConflict`, `OccurrenceStateConflict`, `StaleOccurrence`, `OccurrencePreconditionRequired`, `OccurrenceEntitlementRequired`), frozen DTOs (`OccurrenceSnapshot`, `OccurrencePage`, `OccurrenceCapacityInfo`), `lock_occurrence_for_capacity(workspace_id, occurrence_id)`, and `OccurrenceService(authority, locks, idempotency)` implementing `list`, `read`, `create`, `update`, and `transition` enforcing:
    1. Authority before entitlement (`authorize_scoped(..., READ_OCCURRENCES|WRITE_OCCURRENCES, credential_scope=CAPACITY_READ|CAPACITY_WRITE)` -> `require_module_access(workspace_id, CAPACITY_BOOKING)` mapping `EntitlementRequired` to `OccurrenceEntitlementRequired`).
    2. Chronological `(starts_at ASC, id ASC)` cursor pagination (`SignedCursorCodec("booking.occurrences.cursor")`), allow-listed filters (`service_id`, `location_id`, `provider_id`, `status`, `branch_id`, `department_id`, paired `starts_from`/`starts_to` <= 93 days), `scope_location_filter(scope)` / `scope_allows_target(...)` fail-closed `OccurrenceNotFound`, O(1) batched enrichment via `get_capacity_display_maps`, and `format_local_instant(dt, occ.time_zone)` for `local_starts_at`/`local_ends_at`.
    3. Deterministic lock order (`self.locks.set_timeout()` -> `authorize_scoped(..., write=True, lock=True, credential_scope=CAPACITY_WRITE)` -> `require_module_access` -> optional `self.idempotency.run_atomic(...)` -> catalog/org validation -> `Occurrence.objects.select_for_update()` -> savepoint insert/save mapping `booking_occ_unique_ws_code` `IntegrityError` to `OccurrenceConflict`).
    4. `create`: active capacity service (`booking_model="capacity"`), active location, optional active provider, default `ends_at = starts_at + timedelta(minutes=service.duration_minutes)` if omitted, `starts_at > now`, duration `1m..30d`, scope resolution + `validate_active_org_scope`, transactional `occurrence.created` event + audit.
    5. `update`: required `If-Match`, rejects `cancelled` (`OccurrenceStateConflict`), rejects `total_capacity < reserved_quantity` (`OccurrenceConflict`), updates `time_zone` on location change, no-op short-circuit, atomic `occurrence.capacity_changed` and/or `occurrence.updated` events + audit entries.
    6. `transition`: `close`, `reopen` (requires active capacity service, active location, active optional provider, and active org scope -> else `OccurrenceStateConflict`), `cancel` (requires `reserved_quantity == 0` -> else `OccurrenceStateConflict`), optional `If-Match`, optional `Idempotency-Key`, atomic `occurrence.{closed,reopened,cancelled}` event + audit.
  - In `apps/booking/bootstrap.py`: add `occurrence_service()` using `_booking_authority("modora:booking:occurrences:v1")`, `PostgresLocks()`, and `IdempotencyService()`.
  - **Completion check**: `uv run python -c "from apps.booking.bootstrap import occurrence_service; occurrence_service()"` succeeds.

---

## Phase 3 — HTTP Endpoints, Session Transport, OpenAPI 3.1.0 & Staging Proxy (Backend Track)

**Goal**: Expose all 5 occurrence paths / 7 operations via thin API views, wire session transport/CSRF/Origin, publish OpenAPI 3.1.0 (`100` paths / `133` ops), and update staging Nginx routing.

- [x] **T006 [US1][US2][US3][US4]** Implement thin occurrence API views and routing in `apps/booking/api/occurrence_views.py`, `apps/booking/api/urls.py`, and `apps/identity/api/session_transport.py` (depends on T005):
  - In `apps/booking/api/occurrence_views.py` (new — import ONLY from `apps.booking.application`, `apps.booking.bootstrap`, `apps.catalog.api.*` transport helpers, `apps.identity.api.transport`, `apps.identity.application.ports`, `apps.integrations.application`, and `modora.api`; NEVER `domain/`, `models`, or `infrastructure/`): implement `occurrences_collection_endpoint` (`GET`/`POST`), `occurrence_detail_endpoint` (`GET`/`PATCH`), and `occurrence_action_endpoint` (`POST` for `close`/`reopen`/`cancel`) with dual-channel session + Bearer (`capacity:read` / `capacity:write`), CSRF, `ETag`, `If-Match`, optional `Idempotency-Key`, `Idempotent-Replayed: true` (preserving original `201`/`200` status on replay), strict query/body parsing, and bilingual RFC 9457 error mapping per [contracts/capacity-occurrences.md](contracts/capacity-occurrences.md) §4.
  - In `apps/booking/api/urls.py`: register `occurrences`, `occurrences/<uuid:occurrence_id>`, `occurrences/<uuid:occurrence_id>/close`, `occurrences/<uuid:occurrence_id>/reopen`, and `occurrences/<uuid:occurrence_id>/cancel`.
  - In `apps/identity/api/session_transport.py`: add `path == "/v1/occurrences" or path.startswith("/v1/occurrences/")` to `is_catalog_path(path)`.
  - **Completion check**: `uv run python -c "import apps.booking.api.occurrence_views, apps.booking.api.urls"` succeeds.

- [x] **T007 [US1][US2][US4]** Update OpenAPI 3.1.0, staging Nginx proxy, and contract tests in `modora/api/openapi.py`, `deploy/staging/nginx.conf`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py` (depends on T006):
  - In `modora/api/openapi.py`: add schemas `Occurrence`, `OccurrenceCreateRequest`, `OccurrencePatchRequest`, `OccurrencePage`, and register all 5 paths / 7 operations (`listOccurrences`, `createOccurrence`, `getOccurrence`, `updateOccurrence`, `closeOccurrence`, `reopenOccurrence`, `cancelOccurrence`) under tag `"booking"` per [contracts/capacity-occurrences.md](contracts/capacity-occurrences.md).
  - In `tests/test_openapi_contract.py`: add the 5 new paths to `EXPECTED_METHODS`, update expected counts to `100` paths and `133` operations, and add a targeted assertion verifying `Occurrence` schema properties and query parameters.
  - In `deploy/staging/nginx.conf` and `tests/test_staging_contract.py`: add `occurrences` to the private `/v1/...` proxy regex block and assert `/v1/occurrences`, `/v1/occurrences/{id}`, `/v1/occurrences/{id}/close`, `/v1/occurrences/{id}/reopen`, and `/v1/occurrences/{id}/cancel` match.
  - **Completion check**: `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

---

## Phase 4 — Backend Verification Suite (Backend Track)

**Goal**: Prove all pure domain rules, entitlements, widened credential scopes, RBAC, `ActorScope` isolation, O(1) query count, dual-channel contracts, webhooks/audits, and real PostgreSQL concurrency invariants.

- [x] **T008 [P] [US1][US2][US3]** Add pure domain policy, entitlement, and credential scope tests in `apps/booking/tests/test_occurrence_policy.py`, `apps/workspaces/tests/test_entitlement_policy.py`, `apps/workspaces/tests/test_entitlements.py`, `apps/integrations/tests/test_credential_policy.py`, and `apps/integrations/tests/test_credential_storage.py` (depends on T001, T002, T003, T004):
  - In `apps/booking/tests/test_occurrence_policy.py` (new): test `validate_occurrence_code`, `validate_occurrence_title`, `validate_occurrence_capacity`, `validate_occurrence_timestamp`, `validate_occurrence_window` (1m..30d bounds + future check), `validate_occurrence_range` (paired bounds + 93d max), `validate_occurrence_create`/`patch` (rejection of `status`, `service_id`, `reserved_quantity`), full `resolve_occurrence_scope` coherence truth table, and full `next_occurrence_status` transition table.
  - In `apps/workspaces/tests/test_entitlement_policy.py` and `apps/workspaces/tests/test_entitlements.py`: verify `CAPACITY_BOOKING` is a known unlimited module (`unit_limit=None`, rejects integer limit `0`), `require_module_access`, and idempotent `grant_capacity_booking` command (including unknown workspace `CommandError`).
  - In `apps/integrations/tests/test_credential_policy.py` and `apps/integrations/tests/test_credential_storage.py`: verify `CAPACITY_READ` (`16384`), `CAPACITY_WRITE` (`32768`), max mask `65535` accepted, and `65536` rejected by DB constraint.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/booking/tests/test_occurrence_policy.py apps/workspaces/tests/test_entitlement_policy.py apps/workspaces/tests/test_entitlements.py apps/workspaces/tests/test_plan_access.py apps/integrations/tests/test_credential_policy.py apps/integrations/tests/test_credential_storage.py` passes.

- [x] **T009 [P] [US1][US2][US3][US4]** Add comprehensive PostgreSQL API, RBAC, entitlement, `ActorScope`, O(1) query-count, dual-channel, idempotency, webhook, and audit tests in `apps/booking/tests/test_occurrences.py` (depends on T007):
  - Entitlement gating: `403 entitlement_required` when disabled; authority-before-entitlement ordering (`401` unauthenticated, `404` foreign workspace before `403`).
  - Full CRUD & lifecycle via Session AND Bearer (`capacity:read` / `capacity:write`): default `ends_at` from `service.duration_minutes`, explicit multi-day `ends_at`, appointment service rejected (`400`), inactive/foreign service/location/provider rejected (`400`), optional `provider_id` set & cleared (`null`), DST-aware `local_starts_at`/`local_ends_at`, optional case-insensitive unique `code` (`409 conflict`) + unlimited `code=null`, `If-Match` `428`/`412`, no-op `PATCH` emits zero events/audits, `status`/`service_id`/`reserved_quantity` rejected in `PATCH`, capacity increase emits `occurrence.capacity_changed` (and combined patch emits both `occurrence.updated` + `occurrence.capacity_changed`), reducing `total_capacity < reserved_quantity` fails with `409 conflict`, `close -> reopen -> cancel`, `reopen` blocked when service/location/provider inactive or org scope archived (`409`), `cancel` blocked when `reserved_quantity > 0` (`409`), `cancelled` rejects `PATCH`/transitions (`409`), optional `Idempotency-Key` replay (`201`/`200` + `Idempotent-Replayed: true`) and mismatch (`409 idempotency_key_reused`), missing or unrelated Bearer scope (`capacity:read` on write, `appointments:write` on any occurrence op -> `403 permission_denied`), cross-tenant isolation (`404`/`400`), bilingual EN/AR Problem Details, chronological cursor pagination & filters (including paired `starts_from`/`starts_to` and `> 93` day rejection), and `lock_occurrence_for_capacity` verification.
  - **O(1) query-count guard**: assert identical query count on `GET /v1/occurrences` for 1 occurrence vs 15 occurrences across multiple services, locations, and providers (proving zero N+1 queries).
  - **`ActorScope` enforcement**: solo unscoped workspace compatibility, location scope inheritance & narrowing, branch-scoped and department-scoped `receptionist`/`provider` read filtering and uniform `404` on out-of-scope targets, fail-closed `404` when assigned branch/department is archived, and staff write denial.
  - **Transactional outbox & audit verification**: all 6 `occurrence.*` events and `WorkspaceAuditEntry` rows committed atomically with zero PII/free-text (`title` and display names excluded); rolled-back writes record zero events and zero audit rows.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/booking/tests/test_occurrences.py` passes.

- [x] **T010 [US2][US4]** Add real PostgreSQL `TransactionTestCase` concurrency tests in `apps/booking/tests/test_occurrence_concurrency.py` (depends on T007):
  - **Race 1 (Concurrent duplicate `(workspace, code)` creation)**: Two parallel `POST /v1/occurrences` with the same `code` and distinct idempotency keys -> exactly one `201` and one `409 conflict`, one DB row, one `occurrence.created` event, one audit entry.
  - **Race 2 (Concurrent lifecycle / stale `If-Match` capacity edit race)**: Parallel `close` vs `cancel` AND parallel `PATCH` capacity edits with the same `If-Match` -> deterministic serialization with consistent `version`, zero lost updates, and exact event/audit parity with committed mutations.
  - **Race 3 (Concurrent Bearer credential revocation vs occurrence write & replay)**: Revoking a `capacity:write` credential concurrently with a Bearer write produces either a clean committed write before revocation or `401` after revocation, and a revoked credential cannot replay a prior `Idempotency-Key`.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/booking/tests/test_occurrence_concurrency.py` passes on PostgreSQL.

- [x] **T011** Verify DDD layer boundaries across touched backend files (depends on T008, T009, T010):
  - Confirm `apps/booking/domain/occurrences.py` imports zero Django/DRF/Celery/Redis/cross-app modules, `apps/booking/api/occurrence_views.py` imports zero `domain/`, `models`, or `infrastructure/`, and `apps/booking/application/occurrences.py` imports zero `apps/catalog/models` or `infrastructure/`.

- [x] **T012** Run full backend verification gate (depends on T011):
  - Run `uv run ruff check . && uv run ruff format --check . && bash scripts/verify-backend.sh && gitleaks detect --no-git --source . --redact`.

---

## Phase 5 — User Story 5: Bilingual AR/EN RTL/LTR Capacity Occurrences UI (Frontend Track — Parallel with Backend)

**Goal**: Deliver the Capacity Occurrences API client, bilingual AR/EN RTL/LTR management & staff read-only UI, `planAccessApi` & `credentialApi` updates, mock route updates, and full Playwright E2E coverage.

- [x] **T013 [P] [US5]** Create `frontend/src/workspaces/occurrenceApi.ts`, update `frontend/src/workspaces/planAccessApi.ts`, `frontend/src/workspaces/credentialApi.ts`, `frontend/src/workspaces/WorkspaceCredentials.tsx`, and add bilingual messages in `frontend/src/i18n/messages.ts`:
  - In `frontend/src/workspaces/planAccessApi.ts`: add `"capacity_booking"` to `PlanModuleAccess["module_code"]`.
  - In `frontend/src/workspaces/credentialApi.ts` and `frontend/src/workspaces/WorkspaceCredentials.tsx`: add `"capacity:read"` and `"capacity:write"` to `credentialScopes` and `scopeLabelKeys`.
  - In `frontend/src/workspaces/occurrenceApi.ts` (new): define `OccurrenceStatus`, `OccurrenceLocalizedText`, `OccurrenceRecord`, `OccurrencePage`, `OccurrenceCreatePayload`, `OccurrencePatchPayload`, `OccurrenceApiError`, and implement `listOccurrences`, `getOccurrence`, `createOccurrence`, `updateOccurrence`, `closeOccurrence`, `reopenOccurrence`, `cancelOccurrence` with defensive `results` normalization, CSRF, `Modora-Workspace`, `If-Match`, `Idempotency-Key`, and `Accept-Language`.
  - In `frontend/src/i18n/messages.ts`: add `capacityRead`/`capacityWrite` labels to `credentialMessages`, and add complete EN/AR `occurrenceMessages` (headings, empty state, entitlement disabled notice, no-capacity-services hint, all 3 statuses, seat counter labels, filters, form labels/validation, lifecycle buttons, cancel `<dialog>` confirmation, stale conflict & `409` capacity/code recovery guidance).
  - **Completion check**: `cd frontend && npm run typecheck` passes.

- [x] **T014 [P] [US5]** Build `frontend/src/workspaces/WorkspaceOccurrences.tsx` (depends on T013):
  - Implement bilingual EN/AR RTL/LTR component accepting `{ locale, workspace, canWrite }`:
    - Gracefully render localized entitlement-disabled notice on `403 entitlement_required` (NEVER dispatching `workspace-authority-lost`).
    - Dispatch `workspace-authority-lost` ONLY on real API `401 authentication_required` or `404 not_found` (never on `transport_error` or `403 entitlement_required`).
    - Display chronological occurrence cards/rows showing localized service name, optional title override, optional code, location name + IANA time zone badge, formatted local start/end times, optional provider name, `remaining_capacity / total_capacity` seats (`reserved_quantity`), public/private badge, and status badge (`scheduled`, `closed`, `cancelled`).
    - Support filters (`service_id`, `location_id`, `status`) and cursor pagination (`Previous`/`Next`).
    - Owner mode (`canWrite=true`): load active capacity services (`booking_model === "capacity"`), active locations, active providers, and active branches/departments; render create/edit form (capacity service selector disabled on edit, location selector showing time zone, optional provider selector, start/optional end datetime inputs, total capacity integer, optional EN/AR title, optional code, `is_public` toggle, optional branch & cascading department selectors defaulting to location scope); send retry-safe `Idempotency-Key` and `If-Match`, handle `412` stale conflict & `409` duplicate code / capacity below reserved / invalid transition recovery; provide explicit `Edit`, `Close`, `Reopen`, and `Cancel` buttons with a native `<dialog>` confirmation modal for irreversible cancellation (`cancelled` rows show zero write controls).
    - Staff mode (`canWrite=false`): render read-only scoped occurrence list with zero write controls.
  - **Completion check**: `cd frontend && npm run typecheck && npm run lint` passes.

- [x] **T015 [US5]** Mount `WorkspaceOccurrences` in `frontend/src/workspaces/WorkspacePage.tsx` (depends on T014):
  - Mount `<WorkspaceOccurrences key={"occurrences:" + workspace.id + ":" + session.account.email} locale={locale} workspace={workspace.id} canWrite />` for workspace owners (after `WorkspaceAppointmentCalendar`).
  - Mount `<WorkspaceOccurrences key={"staff-occurrences:" + staffContext.workspace.id + ":" + session.account.email} locale={locale} workspace={staffContext.workspace.id} canWrite={false} />` for active staff members.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` passes.

- [x] **T016 [US5]** Update catch-all Playwright route mocks and add bilingual Playwright E2E suite in `frontend/tests/workspace-schedule.spec.ts`, `frontend/tests/workspace-resources.spec.ts`, `frontend/tests/workspace-resource-reservations.spec.ts`, and `frontend/tests/workspace-occurrences.spec.ts` (depends on T015):
  - Add `case "/v1/occurrences":` returning an empty page (`{ results: [], next: null, previous: null }`) to catch-all `**/v1/**` mocks in `workspace-schedule.spec.ts`, `workspace-resources.spec.ts`, `workspace-resource-reservations.spec.ts` (and any other catch-all test mock discovered by `npm run test:e2e`).
  - In `frontend/tests/workspace-occurrences.spec.ts` (new): cover EN (LTR desktop) and AR (RTL, 320px mobile with zero horizontal overflow + desktop):
    1. `403 entitlement_required` renders localized entitlement notice without authority-loss concealment.
    2. Owner creates a training session (omitting `ends_at`) and a tour departure (explicit `ends_at`, `code`, optional provider, `is_public`), edits `total_capacity` with `If-Match` (including `412` stale conflict reload & retry and `409` capacity-below-reserved recovery), filters by service/location/status, paginates, and transitions `close -> reopen -> cancel` via `<dialog>` confirmation (verifying cancelled row has zero write controls).
    3. Scoped staff member sees read-only occurrence list and conceals immediately on `404` authority loss.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e` passes with **0 failed** across the entire Playwright suite.

## QA Remediation Verification Evidence (2026-12-28)

Reconciled against implemented code and verified passing test evidence in `QA_REMEDIATION_P8_P13_REPORT.md`:
- Backend gate (`bash scripts/verify-backend.sh`): 708 Django PostgreSQL/Redis tests, 44 pytest policy tests, 23 OpenAPI contract tests, 18 staging contract tests, 7 plan-access tests, migration/drift checks, and Celery worker smoke passed.
- Frontend gate: Prettier, ESLint, TypeScript, Vite build, and 201 Chromium E2E tests passed.
- Disposable Nginx staging (`python3 scripts/verify-staging-local.py`): passed including P8 Celery Beat expiry, P9 CRM live flows, P10 sandbox payment + webhook, P11 menu-to-order + verified-account recovery, P12 5 MiB encrypted document upload/revocation/container-recreation, and P13 org coordination live flows.
