# Tasks: Invite and Revoke Staff (P6.01)

**Feature**: `049-staff-invitations-revocation`  
**Branch**: `feat/teams-and-locations`  
**Design references**: [spec.md](spec.md) · [data-model.md](data-model.md) · [contracts/staff-invitations-revocation.md](contracts/staff-invitations-revocation.md) · [plan.md](plan.md)

## Parallel Ownership Rules

- **Backend Implementer** owns ONLY files under `apps/`, `modora/`, `deploy/`, and `tests/`.
- **Frontend Implementer** owns ONLY files under `frontend/`.
- **Zero shared files** exist between Backend and Frontend tracks. The Frontend Track (`T012`–`T015`) can start immediately in parallel with the Backend Track (`T001`–`T011`) because every API path, header, payload, and error code is locked in [contracts/staff-invitations-revocation.md](contracts/staff-invitations-revocation.md).
- Follow strict Modora DDD layer boundaries (`domain/` pure Python, `application/` use cases & transactions, `infrastructure/` SMTP/Fernet/Redis/Celery adapters, `api/` thin HTTP transport, `bootstrap.py` wiring, `tasks.py` Celery entry points). Never hold DB locks during SMTP I/O.

---

## Phase 1 — Foundational Domain Rules, Persistence & Integrations Catalog (Backend Track)

**Goal**: Establish pure domain staff/permission rules, PostgreSQL schema, credential scopes, webhook event catalog, and audit action constraints.

- [ ] **T001 [P]** Implement pure staff domain rules and update workspace RBAC/audit vocabulary in `apps/workspaces/domain/staff.py`, `apps/workspaces/domain/permissions.py`, `apps/workspaces/domain/audit.py`, and `apps/workspaces/domain/support_access.py`:
  - In `apps/workspaces/domain/staff.py` (new, pure Python — zero Django/DB/SMTP/Redis imports): define `OWNER_ROLE = "owner"`, `INVITABLE_ROLES = ("receptionist", "provider")`, `ALL_ROLES = ("owner", "receptionist", "provider")`, `INVITATION_STATUSES = ("pending", "accepted", "revoked", "expired")`, `MEMBERSHIP_STATUSES = ("active", "revoked")`, `DELIVERY_STATES = ("pending", "sending", "sent", "exhausted", "suppressed")`, `MAX_DELIVERY_ATTEMPTS = 5`, `DELIVERY_BACKOFF_SECONDS = (60, 300, 1800, 7200)`, `STALE_SENDING_SECONDS = 120`, `TOKEN_PREFIX = "msi_"`, `TOKEN_PATTERN = re.compile(r"^msi_[A-Za-z0-9_-]{43}$", re.ASCII)`. Implement `validate_invitable_role`, `validate_invitation_locale`, `validate_invitation_token_syntax`, `validate_membership_status_filter`, `validate_invitation_status_filter`, `effective_invitation_status`, `ensure_invitation_revocable`, `ensure_invitation_acceptable`, `ensure_membership_revocable`, `next_delivery_retry_at`, and bilingual `render_staff_invitation_email(locale, *, workspace_name, role, accept_url, token, expires_at_utc) -> tuple[str, str]`.
  - In `apps/workspaces/domain/permissions.py`: add `READ_MEMBERSHIPS = "memberships:read"` and `WRITE_MEMBERSHIPS = "memberships:write"` (`{"owner"}`). Grant `READ_APPOINTMENTS`, `WRITE_APPOINTMENTS`, `READ_CUSTOMERS`, `READ_LOCATIONS`, `READ_SERVICES`, `READ_PROVIDERS`, `READ_SCHEDULES`, `READ_BOOKING_POLICY` to `frozenset({"owner", "receptionist", "provider"})`, and `WRITE_CUSTOMERS` to `frozenset({"owner", "receptionist"})`. Keep settings, profile, publish, catalog/schedule/policy writes, onboarding, credentials, webhooks, and membership management strictly `{"owner"}`.
  - In `apps/workspaces/domain/audit.py` and `apps/workspaces/domain/support_access.py`: add `MEMBERSHIP_INVITED = "membership.invited"`, `MEMBERSHIP_INVITATION_REVOKED = "membership.invitation_revoked"`, `MEMBERSHIP_ACCEPTED = "membership.accepted"`, and `MEMBERSHIP_REVOKED = "membership.revoked"` to constants and `ALLOWED_AUDIT_ACTIONS`.
  - **Completion check**: `uv run python -c "import apps.workspaces.domain.staff, apps.workspaces.domain.permissions, apps.workspaces.domain.audit, apps.workspaces.domain.support_access"` succeeds with zero Django imports inside `domain/staff.py`.

- [ ] **T002 [P]** Extend credential scopes, webhook event catalog, and integration models/migrations in `apps/integrations/domain/credentials.py`, `apps/integrations/domain/webhooks.py`, `apps/integrations/models.py`, `apps/integrations/migrations/0012_membership_credential_scopes.py`, `apps/integrations/application/events.py`, and `apps/integrations/tests/test_credential_storage.py`:
  - In `apps/integrations/domain/credentials.py`: add `MEMBERSHIPS_READ = "memberships:read"` (`1024`) and `MEMBERSHIPS_WRITE = "memberships:write"` (`2048`) to `SCOPE_BITS`.
  - In `apps/integrations/models.py` and `apps/integrations/migrations/0012_membership_credential_scopes.py`: update `api_cred_valid_scopes` constraint on `ApiCredential` to `scope_mask__gte=1, scope_mask__lte=4095`.
  - In `apps/integrations/domain/webhooks.py`: add `"membership.invited"`, `"membership.invitation_revoked"`, `"membership.accepted"`, `"membership.revoked"` to `ALLOWED_EVENT_TYPES`.
  - In `apps/integrations/application/events.py`: add `record_membership_invited`, `record_membership_invitation_revoked`, `record_membership_accepted`, and `record_membership_revoked` emitting minimal PII-free payloads matching [contracts/staff-invitations-revocation.md](contracts/staff-invitations-revocation.md) §3 inside an active DB transaction.
  - In `apps/integrations/tests/test_credential_storage.py`: update the out-of-range mask assertion `self.reject(scope_mask=1024)` to `self.reject(scope_mask=4096)`.
  - **Completion check**: `uv run python manage.py makemigrations integrations --check --dry-run` passes.

- [ ] **T003** Add `Membership.revoked_at`, `StaffInvitation` model, indexes, and expanded `WorkspaceAuditEntry` constraint in `apps/workspaces/models.py` and generate `apps/workspaces/migrations/0007_staff_invitations_and_audit.py` (depends on T001):
  - Implement exact fields, 11 PostgreSQL check/unique constraints (including partial unique `staff_inv_unique_pending_email`), and 3 indexes on `StaffInvitation`, plus `revoked_at` and 2 composite indexes on `Membership`, and updated `workspace_audit_valid_action` on `WorkspaceAuditEntry` per [data-model.md](data-model.md).
  - Do NOT add restrictive check constraints on `Membership.role` or `Membership.status` so legacy P1.06 fail-closed tests remain intact.
  - **Completion check**: `uv run python manage.py makemigrations --check --dry-run` passes cleanly.

**Checkpoint (Phase 1)**: Domain rules, migrations, credential scopes, and event schemas are in place.

---

## Phase 2 — Authority Resolution, Infrastructure Adapters & Transactional Audit (Backend Track)

**Goal**: Enable active `receptionist`/`provider` authorization without owner spoofing, wire lock-free email/token/rate-limit adapters, and update existing policy unit tests.

- [ ] **T004** Update workspace authority resolution and audit writer in `apps/workspaces/application/permissions.py` and `apps/workspaces/application/audit.py` (depends on T001, T003):
  - In `apps/workspaces/application/permissions.py`: update `memberships_granting(account_id, workspace_id, permission)` so `"owner"` grants ALWAYS require `workspace__owner_id=account_id`, while active non-owner roles in `roles_granting(permission)` match `status="active", role__in=non_owner_roles`. Update `owner_membership_for(..., lock=True)` to lock `Workspace` (`owner_id=account_id` only when `allowed_roles == {"owner"}`, else `pk=workspace_id`) before locking the granting `Membership` row. Export alias `active_membership_for = owner_membership_for`.
  - In `apps/workspaces/application/audit.py`: add `record_staff_audit(workspace_id, actor_membership_id, *, action, occurred_at, metadata, request_id)` requiring `connection.in_atomic_block`, verifying action is one of the 4 staff audit actions, and persisting PII-free `changed_fields` metadata.
  - Update exact `roles_granting` unit expectations in `apps/catalog/tests/test_location_policy.py`, `apps/catalog/tests/test_service_policy.py`, `apps/catalog/tests/test_provider_policy.py`, and `apps/customers/tests/test_customer_policy.py` to match the P6.01 role matrix (`READ_*` -> `{"owner", "receptionist", "provider"}`, `WRITE_CUSTOMERS` -> `{"owner", "receptionist"}`, catalog `WRITE_*` -> `{"owner"}`).
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/workspaces/tests/test_permissions_policy.py apps/workspaces/tests/test_membership_permissions.py apps/catalog/tests/test_location_policy.py apps/catalog/tests/test_service_policy.py apps/catalog/tests/test_provider_policy.py apps/customers/tests/test_customer_policy.py` passes.

- [ ] **T005 [P]** Implement staff infrastructure adapters, Celery tasks, and settings in `apps/workspaces/infrastructure/staff_delivery.py`, `apps/workspaces/infrastructure/rate_limits.py`, `apps/workspaces/tasks.py`, and `modora/settings.py` (depends on T001):
  - In `apps/workspaces/infrastructure/staff_delivery.py` (new): implement `StaffInvitationTokens` (`create() -> (token, sha256_hex)`, `digest(token)`), `StaffInvitationTokenCipher` (Fernet protect/reveal bound to `(invitation_id, canonical_email)` using `settings.STAFF_INVITATION_TOKEN_KEY or settings.REGISTRATION_CODE_KEY`), `StaffMailDeliveryFailed(code)`, `SmtpStaffInvitationMailAdapter` (UTF-8 plain-text `send_mail`, checking `REGISTRATION_MAIL_ENABLED` or `STAFF_INVITATION_MAIL_ENABLED`), and `CeleryStaffInvitationBroker` (calling `deliver_staff_invitation.delay(invitation_id)` with graceful broker-error suppression).
  - In `apps/workspaces/infrastructure/rate_limits.py`: add `StaffAdmission` backed by `SharedRateLimiter(url, namespace, "workspace.staff.limit")` supporting `admit(bucket, *, account_id=None, workspace_id=None, source)` for all 5 buckets (`"accessible"`, `"list"`, `"invite"`, `"revoke"`, `"accept"`).
  - In `apps/workspaces/tasks.py` (new): add `@shared_task(name="workspaces.deliver_staff_invitation", ignore_result=True)` and `@shared_task(name="workspaces.sweep_staff_invitations", ignore_result=True)` delegating to `staff_invitation_delivery_service()`.
  - In `modora/settings.py`: add `"apps.workspaces.tasks"` to `CELERY_IMPORTS`, add `"workspaces-staff-invitation-sweep"` (`30.0`s) to `CELERY_BEAT_SCHEDULE`, and configure `WORKSPACE_STAFF_RATE_NAMESPACE`, `WORKSPACE_STAFF_LIMITS`, `STAFF_INVITATION_LIFETIME_DAYS = 7`, and `STAFF_INVITATION_TOKEN_KEY`.
  - **Completion check**: `uv run python -c "import apps.workspaces.tasks, apps.workspaces.infrastructure.staff_delivery"` succeeds cleanly.

---

## Phase 3 — User Stories 1, 2, 3 & 4: Core Application Services, Delivery Worker, HTTP API & Contracts (Backend Track)

**Goal**: Implement the full invitation, delivery, acceptance, accessible-workspace discovery, membership listing, and revocation services plus HTTP endpoints, OpenAPI 3.1.0 registration, and staging Nginx routing.

- [ ] **T006 [US1][US2][US3][US4]** Implement `StaffManagementService` and `StaffInvitationDeliveryService` plus wiring in `apps/workspaces/application/staff.py`, `apps/workspaces/application/staff_delivery.py`, and `apps/workspaces/bootstrap.py` (depends on T002, T003, T004, T005):
  - In `apps/workspaces/application/staff.py` (new): implement all 8 operations per [contracts/staff-invitations-revocation.md](contracts/staff-invitations-revocation.md) and [data-model.md](data-model.md):
    - `list_accessible_workspaces(token, source, *, limit=25, cursor=None)` (`SignedCursorCodec("workspaces.accessible.cursor.v1")`, single `select_related("workspace")` query).
    - `list_memberships(actor, workspace_id, *, status=None, limit=25, cursor=None)` (`SignedCursorCodec("workspaces.memberships.cursor.v1")`, single `select_related("user")` query).
    - `get_membership(actor, workspace_id, membership_id)` returning `(body, etag)`.
    - `revoke_membership(actor, workspace_id, membership_id, *, idempotency_key, expected_etag=None, request_id=None)`: `IdempotencyService.run_atomic`, deterministic lock `Workspace -> actor -> target Membership`, owner-protection guard (`role == "owner"` or `user_id == workspace.owner_id` -> `InvalidStaffTransition`), optional `If-Match` check (`StaleSettings`), updates `status="revoked", revoked_at=now`, writes `WorkspaceAuditEntry(action="membership.revoked")` + `record_membership_revoked(...)`.
    - `list_invitations(actor, workspace_id, *, status=None, limit=25, cursor=None)` (`SignedCursorCodec("workspaces.staff_invitations.cursor.v1")`, derived `expired` filtering/status).
    - `create_invitation(actor, workspace_id, *, email, role, locale=None, idempotency_key, request_id=None)`: validates email (`canonical_address` + `validate_email`), non-owner role, locale; rate-limits; `IdempotencyService.run_atomic`; under `Workspace` lock rejects active member (`StaffConflict`), auto-expires stale pending rows for same canonical email, rejects live pending invitation (`StaffConflict`); creates `StaffInvitation` with hashed + encrypted token, writes `WorkspaceAuditEntry(action="membership.invited")` + `record_membership_invited(...)`, registers `transaction.on_commit(lambda: broker.enqueue(str(inv.pk)))`.
    - `revoke_invitation(actor, workspace_id, invitation_id, *, idempotency_key, expected_etag=None, request_id=None)`: `IdempotencyService.run_atomic`, locks `Workspace -> StaffInvitation`, checks optional `If-Match`, transitions live `pending -> revoked`, clears `encrypted_token=""`, suppresses pending delivery, writes `WorkspaceAuditEntry(action="membership.invitation_revoked")` + `record_membership_invitation_revoked(...)`.
    - `accept_invitation(token, source, *, invitation_token, idempotency_key, request_id=None)`: validates token syntax (`400`), authenticates live session (`401`), rate-limits (`429`/`503`), looks up by `token_digest` + checks `canonical_email` match (uniform `StaffNotFound` on mismatch or unknown token), runs `IdempotencyService.run_atomic` (`caller_type="public_account"`, payload `{"token_digest": token_digest}`), re-locks `locked_booking_account -> Workspace -> StaffInvitation -> Membership`, creates or reactivates non-owner `Membership`, marks invitation `accepted` & clears `encrypted_token=""`, writes `WorkspaceAuditEntry(action="membership.accepted")` + `record_membership_accepted(...)`.
  - In `apps/workspaces/application/staff_delivery.py` (new): implement two-phase lock-free `StaffInvitationDeliveryService.deliver(invitation_id)` (Phase 1 short atomic claim with `select_for_update(of=("self",), skip_locked=True)`, suppressing if revoked/accepted/expired; Phase 2 SMTP outside any DB transaction/lock; Phase 3 short atomic outcome commit clearing `encrypted_token=""` on `sent`/`exhausted`/`suppressed`) and bounded `sweep(batch_size=100)`.
  - In `apps/workspaces/bootstrap.py`: wire `staff_management_service()` and `staff_invitation_delivery_service()`.
  - **Completion check**: `uv run python -c "from apps.workspaces.bootstrap import staff_management_service, staff_invitation_delivery_service; staff_management_service(); staff_invitation_delivery_service()"` succeeds.

- [ ] **T007 [US1][US2][US3][US4]** Implement HTTP views, URL routing, problem mappings, OpenAPI 3.1.0 registration, and staging Nginx routing in `apps/workspaces/api/staff_views.py`, `apps/workspaces/api/transport.py`, `apps/workspaces/api/urls.py`, `modora/api/openapi.py`, `deploy/staging/nginx.conf`, `tests/test_openapi_contract.py`, and `tests/test_staging_contract.py` (depends on T006):
  - In `apps/workspaces/api/transport.py`: add bilingual `"conflict"` (`409`) and update `"invalid_state_transition"` detail if needed so staff transitions map cleanly to RFC 9457 Problem Details in EN and AR.
  - In `apps/workspaces/api/staff_views.py` (new) and `apps/workspaces/api/urls.py`: wire all 7 paths / 8 operations (`GET /v1/workspaces/accessible`, `GET /v1/memberships`, `GET /v1/memberships/{id}`, `POST /v1/memberships/{id}/revoke`, `GET /v1/staff_invitations`, `POST /v1/staff_invitations`, `POST /v1/staff_invitations/{id}/revoke`, `POST /v1/staff_invitations/accept`) with dual-channel session + Bearer where specified, CSRF on session POSTs, `Cache-Control: no-store`, `ETag`, `Idempotent-Replayed`, strict body caps (`2048` bytes), and exact error mapping.
  - In `modora/api/openapi.py` and `tests/test_openapi_contract.py`: register all new schemas and operations (`83` paths / `107` operations) and assert zero route/method drift and valid `$ref` pointers.
  - In `deploy/staging/nginx.conf` and `tests/test_staging_contract.py`: route `/v1/workspaces/accessible`, `/v1/memberships(/|$)`, and `/v1/staff_invitations(/|$)` behind staging basic auth with `Authorization ""`, `X-Forwarded-* ""`, and `X-Modora-Source $remote_addr`, and add contract assertions.
  - **Completion check**: `uv run pytest -p no:cacheprovider tests/test_openapi_contract.py tests/test_staging_contract.py` passes.

---

## Phase 4 — Backend Automated Verification Suite (Backend Track)

**Goal**: Prove every P6.01 domain invariant, delivery guarantee, concurrency race, RBAC boundary, tenant isolation rule, and contract on real PostgreSQL.

- [ ] **T008 [P] [US1][US2][US3][US4]** Add pure domain policy tests in `apps/workspaces/tests/test_staff_policy.py` (depends on T001):
  - Verify `validate_invitable_role` rejects `"owner"` and arbitrary strings; accepts `"receptionist"` and `"provider"`.
  - Verify `ensure_membership_revocable` blocks `role="owner"` and `is_workspace_owner=True` and already-revoked rows.
  - Verify `effective_invitation_status`, `ensure_invitation_revocable`, `ensure_invitation_acceptable`, `next_delivery_retry_at` backoff schedule `(60, 300, 1800, 7200)` and `None` at attempt 5, `TOKEN_PATTERN`, and bilingual EN/AR `render_staff_invitation_email` (localized role, workspace name, `#token=` link, manual token, zero cross-tenant data).
  - Verify `roles_granting` for `READ_MEMBERSHIPS`, `WRITE_MEMBERSHIPS`, operational permissions for `receptionist` and `provider`, and owner-only administrative permissions.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/workspaces/tests/test_staff_policy.py` passes.

- [ ] **T009 [P] [US1][US2][US3][US4]** Add end-to-end API, RBAC, dual-channel, pagination, idempotency, rate-limit, audit, and tenant isolation tests in `apps/workspaces/tests/test_staff_invitations.py` (depends on T007):
  - Test full lifecycle via session AND via Bearer credentials (`memberships:read`, `memberships:write`): invite -> list -> revoke pending -> re-invite -> accept -> list memberships -> get membership with `ETag` -> revoke active with `If-Match` / stale `412` -> re-invite & reactivate revoked member.
  - Verify plaintext token NEVER appears in `POST /v1/staff_invitations`, `GET /v1/staff_invitations`, `WorkspaceAuditEntry`, or `Event.data`.
  - Verify email normalization (case/IDNA duplicate -> `409`), owner self-invite -> `409`, `role="owner"` -> `400`, expired pending auto-replaces on re-invite.
  - Verify uniform `404 not_found` on unknown token, wrong-account email mismatch, cross-tenant membership ID, cross-tenant invitation ID, and non-owner calls to `/v1/memberships` / `/v1/staff_invitations`.
  - Verify owner protection (`POST /v1/memberships/{owner_id}/revoke` -> `409 invalid_state_transition`, zero events/audits).
  - Verify active `receptionist` can read/write appointments & customers and read catalog/schedules, CANNOT access workspace settings/team/credentials/webhooks/profile publish; active `provider` can read/write appointments and read customers/catalog/schedules, CANNOT write customers.
  - Verify `GET /v1/workspaces/accessible` lists owned + staff workspaces (N+1-free bounded query count) and immediately drops a workspace once membership is revoked, while preserving the user's separate owned workspace!
  - Verify idempotency replay (`Idempotent-Replayed: true`), key reuse with different body (`409 idempotency_key_reused`), Redis rate-limit `429` + `Retry-After` and Redis-down fail-closed `503`.
  - Verify `WorkspaceAuditEntry` and `integrations.Event` (`membership.invited`, `membership.invitation_revoked`, `membership.accepted`, `membership.revoked`) are created atomically with zero emails/tokens and rolled back cleanly on failure.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/workspaces/tests/test_staff_invitations.py` passes.

- [ ] **T010 [P] [US1][US2]** Add lock-free invitation email delivery and sweep tests in `apps/workspaces/tests/test_staff_delivery.py` (depends on T007):
  - Verify `deliver()` asserts `connection.in_atomic_block is False` inside mocked `mail_adapter.send()`, delivers EN and AR emails with `#token=` link and code, marks `delivery_state="sent"`, sets `sent_at`, and wipes `encrypted_token=""`.
  - Verify transient `smtp_unavailable` schedules bounded exponential backoff up to 5 attempts and transitions to `exhausted` while wiping `encrypted_token=""`.
  - Verify revoking or accepting an invitation before delivery suppresses email (`delivery_state="suppressed"`, zero SMTP calls, `encrypted_token=""`).
  - Verify `sweep()` recovers stale `sending` rows (`>= 120s`) and processes due `pending` rows in bounded batches.
  - Verify rolled-back invitation transaction leaves zero `StaffInvitation` rows and enqueues zero Celery tasks.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/workspaces/tests/test_staff_delivery.py` passes.

- [ ] **T011 [US2][US3]** Add real PostgreSQL `TransactionTestCase` concurrency and revocation-during-use tests in `apps/workspaces/tests/test_staff_revocation_concurrency.py` (depends on T007):
  - **Race 1 (Revoke receptionist during active appointment use)**: Run concurrent threads on PostgreSQL where Thread A (receptionist) reserves or confirms an appointment while Thread B (owner) revokes the receptionist's membership. Assert deterministic serialization: if revocation commits first, appointment mutation fails with `404` and records zero appointments/events/notifications; if appointment mutation commits first, revocation commits cleanly and the very next receptionist read/write fails with `404` while receptionist's separate owned workspace remains intact.
  - **Race 2 (Accept vs. Revoke pending invitation)**: Run concurrent accept and revoke on the same pending invitation; assert exactly one succeeds (`200`), the other gets `409 invalid_state_transition`, and final DB state + audit + events are consistent.
  - **Race 3 (Concurrent duplicate invites for same email with different idempotency keys)**: Assert exactly one returns `201` and the other returns `409 conflict`.
  - **Race 4 (Concurrent double accept with different idempotency keys)**: Assert exactly one returns `200` and the other returns `409 invalid_state_transition`, creating exactly one `Membership`.
  - **Completion check**: `uv run pytest -p no:cacheprovider apps/workspaces/tests/test_staff_revocation_concurrency.py` passes on PostgreSQL.

**Checkpoint (Backend Track Complete)**: Run `bash scripts/verify-backend.sh && uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`.

---

## Phase 5 — User Story 5: Bilingual AR/EN RTL/LTR Frontend & Playwright E2E (Frontend Track — Parallel with Backend)

**Goal**: Deliver the bilingual Team Management dashboard panel, dedicated `/accept-invitation` flow with safe sign-in/registration return, staff workspace access in `AccountPage` / `WorkspacePage`, and Playwright E2E coverage in EN (LTR) and AR (RTL, 320px + desktop).

- [ ] **T012 [P] [US5]** Add typed staff API client and bilingual EN/AR messages in `frontend/src/workspaces/staffApi.ts`, `frontend/src/i18n/messages.ts`, and `frontend/src/i18n/document.ts`:
  - In `frontend/src/workspaces/staffApi.ts` (new): implement typed `listAccessibleWorkspaces`, `listMemberships`, `getMembership`, `revokeMembership`, `listStaffInvitations`, `createStaffInvitation`, `revokeStaffInvitation`, `acceptStaffInvitation`, plus `StaffApiError` handling all contract error codes (`validation_error`, `authentication_required`, `permission_denied`, `not_found`, `conflict`, `invalid_state_transition`, `precondition_failed`, `idempotency_key_reused`, `idempotency_in_progress`, `rate_limited`, `service_unavailable`).
  - In `frontend/src/i18n/messages.ts`: add complete English and Arabic `staffMessages` covering Team heading, invite form (email, role labels `Receptionist` / `موظف استقبال`, `Provider` / `مقدم خدمة`, submit, retry), pending invitations list (status & delivery labels, expiry, revoke dialog), memberships list (owner badge, active/revoked status, revoke dialog, empty states, pagination), `/accept-invitation` page (instructions, sign-in/register prompts, code input, accept button, success & error states), and workspace switcher labels.
  - In `frontend/src/i18n/document.ts`: map `/accept-invitation` to `staffMessages[locale].acceptTitle`.
  - **Completion check**: `cd frontend && npm run typecheck` passes (once imported or standalone).

- [ ] **T013 [P] [US5]** Implement `WorkspaceTeam` and `AcceptInvitationPage` components in `frontend/src/workspaces/WorkspaceTeam.tsx` and `frontend/src/workspaces/AcceptInvitationPage.tsx` (depends on T012):
  - In `frontend/src/workspaces/WorkspaceTeam.tsx` (new):
    - Invite form with email (`dir="ltr"`), role selector (`receptionist` | `provider`), client-generated `Idempotency-Key` preserved across transient retries, and accessible `role="alert"` / `role="status"` feedback.
    - Paginated invitations list showing email (`<bdi dir="ltr">`), role, effective status, delivery state, expiry, and accessible `<dialog>` confirmation before revoking a `pending` invitation.
    - Paginated memberships list showing email (`<bdi dir="ltr">`), role, status, NO revoke button for `owner`, and accessible `<dialog>` confirmation before revoking an active non-owner member.
    - Dispatch `window.dispatchEvent(new Event("workspace-authority-lost"))` on `401` / `404` responses so the workspace conceals immediately.
  - In `frontend/src/workspaces/AcceptInvitationPage.tsx` (new):
    - On mount, extract `#token=msi_...` from `window.location.hash`, store in `sessionStorage` (`modora.pending_invitation_token`), and immediately clear the hash via `window.history.replaceState(null, "", "/accept-invitation")`.
    - Support manual code entry (`dir="ltr"`) as fallback.
    - Check `currentSession(locale)`: if signed out, show localized links to `/sign-in?next=%2Faccept-invitation` and `/register?next=%2Faccept-invitation`; if signed in, submit `acceptStaffInvitation` with `Idempotency-Key`, clear `sessionStorage` on success, and show localized link to open the joined workspace (`/account/workspace?workspace=<id>`).
  - **Completion check**: `cd frontend && npm run typecheck && npm run lint` passes.

- [ ] **T014 [US5]** Wire routes, safe auth return paths, and staff workspace discovery in `frontend/src/App.tsx`, `frontend/src/session/SignInPage.tsx`, `frontend/src/registration/RegistrationPage.tsx`, `frontend/src/session/AccountPage.tsx`, and `frontend/src/workspaces/WorkspacePage.tsx` (depends on T013):
  - In `frontend/src/App.tsx`: render `<AcceptInvitationPage locale={locale} />` for `path === "/accept-invitation"`.
  - In `frontend/src/session/SignInPage.tsx`: extend safe `returnPath` check to allow exact `/accept-invitation` alongside `/p/<slug>`.
  - In `frontend/src/registration/RegistrationPage.tsx`: read `next` query param; if exact `/accept-invitation`, append `?next=%2Faccept-invitation` to the post-verification Sign In link (never allowing arbitrary URLs).
  - In `frontend/src/session/AccountPage.tsx`: fetch `listAccessibleWorkspaces(locale)` and render links to each active workspace (`/account/workspace?workspace=<id>`) with localized role badge while preserving the existing `/account/workspace` owned-workspace link.
  - In `frontend/src/workspaces/WorkspacePage.tsx`: mount `<WorkspaceTeam locale={locale} workspace={workspace.id} />` for workspace owners; support loading an active staff workspace (`receptionist` / `provider`) via `listAccessibleWorkspaces` (and `?workspace=<id>` selector) rendering operational panels permitted for their role (`WorkspaceAppointmentAvailability`, `WorkspaceAppointmentRequests`, `WorkspaceAppointmentCalendar`, `WorkspaceCustomers`) while concealing owner-only panels and immediately concealing everything on authority loss or revocation! Preserve existing owned-workspace provisioning flow when the user has neither owned nor staff workspaces.
  - **Completion check**: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build` passes.

- [ ] **T015 [US5]** Add bilingual Playwright E2E tests in `frontend/tests/workspace-staff.spec.ts` (depends on T014):
  - Test EN (LTR desktop) and AR (RTL, 320px mobile with zero horizontal overflow + desktop):
    1. Owner invites a `receptionist`, verifies pending invitation renders with email/role/status and revokes a second pending invitation via confirmation dialog.
    2. Signed-out invitee lands on `/accept-invitation#token=msi_...`, verifies URL hash is stripped immediately to `/accept-invitation`, clicks Sign In (`/sign-in?next=%2Faccept-invitation`), returns to `/accept-invitation`, and accepts the invitation cleanly.
    3. Owner views active memberships list, verifies `owner` row has no revoke button, revokes the active `receptionist` via confirmation dialog, and verifies UI updates to `revoked`.
    4. Active staff member opens their workspace on `/account/workspace?workspace=...` and verifies immediate UI concealment when authority loss (`404`) occurs after revocation.
  - **Completion check**: `cd frontend && npx playwright test tests/workspace-staff.spec.ts` passes.

---

## Phase 6 — Final Integration & Full Verification Gate (depends on T011, T015)

- [ ] **T016** Run complete P6.01 cross-stack verification gates and inspect diffs:
  - Backend: `uv run python manage.py makemigrations --check --dry-run && bash scripts/verify-backend.sh`
  - Lint & secrets: `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`
  - Frontend: `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npm run test:e2e`
  - Confirm `git status` shows only intended files under `specs/049-staff-invitations-revocation/`, `apps/`, `modora/`, `deploy/`, `tests/`, and `frontend/` with zero stray artifacts or secrets.
