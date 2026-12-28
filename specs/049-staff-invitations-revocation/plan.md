# Implementation Plan: Invite and Revoke Staff (P6.01)

**Branch**: `feat/teams-and-locations`  
**Milestone**: P6.01  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md) · **Contracts**: [contracts/staff-invitations-revocation.md](contracts/staff-invitations-revocation.md) · **Tasks**: [tasks.md](tasks.md)

## Technical Context

- **Backend**: Python 3.12, Django, PostgreSQL, Redis, Celery / Celery Beat, `cryptography.fernet`
- **Frontend**: React 19, TypeScript, Vite, Playwright E2E (EN/AR, LTR/RTL)
- **Architectural style**: Modora Modular Monolith with strict layered DDD (`domain/` -> `application/` -> `infrastructure/` -> `api/`, wired in `bootstrap.py`, background tasks in `tasks.py`, persistence in `models.py` / `migrations/`).
- **Zero unresolved ambiguities**: Every role, permission, token format, email flow, HTTP status, error code, lock order, event schema, audit action, and file boundary is fixed below and in [data-model.md](data-model.md) and [contracts/staff-invitations-revocation.md](contracts/staff-invitations-revocation.md).

## Architectural Checks

- **Layer boundaries**: Pure domain validation, role matrix, token format regex, retry backoff, and bilingual email templates live strictly in `apps/workspaces/domain/` with zero Django/DB/SMTP/Redis imports. Application services own authorization, transactions, locking, and idempotency. SMTP, Fernet encryption, token generation, Redis rate limits, and Celery dispatch live strictly in `apps/workspaces/infrastructure/`. Views and serializers in `apps/workspaces/api/` never touch ORM models, domain policies, or concrete adapters directly.
- **No external I/O inside transactions**: SMTP delivery runs strictly in Phase 2 of `StaffInvitationDeliveryService.deliver()` with zero active DB transactions or row locks. Celery enqueue happens inside `transaction.on_commit()`.
- **Deadlock-free lock order**: `auth_user` (session writes) -> `IdempotencyRecord` -> `Workspace` -> `Membership(actor)` -> `Membership(target)` / `StaffInvitation` -> `WorkspaceAuditEntry` / `Event`.
- **Owner-spoofing & owner-revocation protection**: `memberships_granting` retains `Q(role="owner", workspace__owner_id=account_id)` for owner grants while enabling `Q(role__in=non_owner_roles)` for active operational staff roles (`receptionist`, `provider`). `revoke_membership` strictly forbids revoking `role == "owner"` or `user_id == workspace.owner_id`.
- **Zero secret leakage**: Invitation tokens (`msi_<43 base64url chars>`) are hashed with SHA-256 (`token_digest`) and only Fernet-encrypted ephemerally while `status="pending"` and `delivery_state in ("pending", "sending")`. Tokens are wiped from DB immediately upon send/exhaust/suppress/accept/revoke/expire, never returned in API responses, never recorded in audit entries or webhook events, and never placed in server-logged URLs (email links use client-only URL fragments `#token=...` plus manual code paste fallback).

---

## Backend Layered Design (`apps/workspaces` + `apps/integrations` + `modora`)

### 1. Domain Layer (`apps/workspaces/domain/`)

- **`apps/workspaces/domain/permissions.py`**:
  - Add `READ_MEMBERSHIPS = "memberships:read"` and `WRITE_MEMBERSHIPS = "memberships:write"` -> `frozenset({"owner"})`.
  - Define role sets:
    - `_OWNER_ONLY = frozenset({"owner"})`
    - `_STAFF_OPERATIONAL = frozenset({"owner", "receptionist", "provider"})`
    - `_CUSTOMER_WRITERS = frozenset({"owner", "receptionist"})`
  - Assign:
    - `READ_APPOINTMENTS`, `WRITE_APPOINTMENTS`, `READ_CUSTOMERS`, `READ_LOCATIONS`, `READ_SERVICES`, `READ_PROVIDERS`, `READ_SCHEDULES`, `READ_BOOKING_POLICY` -> `_STAFF_OPERATIONAL`
    - `WRITE_CUSTOMERS` -> `_CUSTOMER_WRITERS`
    - All settings, profile, publish, catalog writes, schedule/policy writes, onboarding, credentials, webhooks, and membership management -> `_OWNER_ONLY`
- **`apps/workspaces/domain/staff.py` (new, pure Python)**:
  - Constants: `OWNER_ROLE = "owner"`, `INVITABLE_ROLES = ("receptionist", "provider")`, `ALL_ROLES = ("owner", "receptionist", "provider")`, `INVITATION_STATUSES = ("pending", "accepted", "revoked", "expired")`, `MEMBERSHIP_STATUSES = ("active", "revoked")`, `DELIVERY_STATES = ("pending", "sending", "sent", "exhausted", "suppressed")`, `MAX_DELIVERY_ATTEMPTS = 5`, `DELIVERY_BACKOFF_SECONDS = (60, 300, 1800, 7200)`, `STALE_SENDING_SECONDS = 120`, `TOKEN_PREFIX = "msi_"`, `TOKEN_PATTERN = re.compile(r"^msi_[A-Za-z0-9_-]{43}$", re.ASCII)`.
  - Pure functions:
    - `validate_invitable_role(value) -> str` (rejects `"owner"` and unknown roles with `ValueError("role")`)
    - `validate_invitation_locale(value, default_locale) -> str`
    - `validate_invitation_token_syntax(value) -> str`
    - `validate_membership_status_filter(value) -> str | None`
    - `validate_invitation_status_filter(value) -> str | None`
    - `effective_invitation_status(stored_status, expires_at, now) -> str`
    - `ensure_invitation_revocable(stored_status, expires_at, now) -> None`
    - `ensure_invitation_acceptable(stored_status, expires_at, now) -> None`
    - `ensure_membership_revocable(role, status, *, is_workspace_owner: bool) -> None`
    - `next_delivery_retry_at(attempt_count: int, now: datetime) -> datetime | None`
    - `render_staff_invitation_email(locale, *, workspace_name, role, accept_url, token, expires_at_utc) -> tuple[str, str]` (bilingual EN/AR plain-text subject & body; localized role name, workspace name, expiry timestamp, `#token=` link, and manual code instructions; zero sensitive cross-tenant data).
- **`apps/workspaces/domain/audit.py`** & **`apps/workspaces/domain/support_access.py`**:
  - Add constants `MEMBERSHIP_INVITED = "membership.invited"`, `MEMBERSHIP_INVITATION_REVOKED = "membership.invitation_revoked"`, `MEMBERSHIP_ACCEPTED = "membership.accepted"`, `MEMBERSHIP_REVOKED = "membership.revoked"`.
  - Register all 4 in `ALLOWED_AUDIT_ACTIONS` in `apps/workspaces/domain/support_access.py`.

### 2. Persistence Layer (`apps/workspaces/models.py`, `apps/integrations/models.py`, Migrations)

- **`apps/workspaces/models.py`**:
  - Add `revoked_at` and indexes `ws_membership_ws_order_idx`, `ws_membership_user_active_idx` to `Membership`.
  - Add `StaffInvitation` model with all 11 PostgreSQL constraints and 3 indexes per [data-model.md](data-model.md).
  - Expand `WorkspaceAuditEntry` `workspace_audit_valid_action` check constraint to include the 4 staff audit actions.
- **`apps/workspaces/migrations/0007_staff_invitations_and_audit.py`**: schema migration.
- **`apps/integrations/domain/credentials.py`** & **`apps/integrations/models.py`**:
  - Add `MEMBERSHIPS_READ = "memberships:read"` (`1024`) and `MEMBERSHIPS_WRITE = "memberships:write"` (`2048`) to `SCOPE_BITS`.
  - Update `ApiCredential` `api_cred_valid_scopes` constraint (`scope_mask__lte=4095`).
- **`apps/integrations/migrations/0012_membership_credential_scopes.py`**: constraint migration.
- **`apps/integrations/domain/webhooks.py`**:
  - Add `"membership.invited"`, `"membership.invitation_revoked"`, `"membership.accepted"`, `"membership.revoked"` to `ALLOWED_EVENT_TYPES`.

### 3. Application Layer (`apps/workspaces/application/` & `apps/integrations/application/`)

- **`apps/workspaces/application/permissions.py`**:
  - Update `memberships_granting(account_id, workspace_id, permission)` to combine:
    - `Q(role="owner", workspace__owner_id=account_id)` when `"owner" in allowed_roles`
    - `Q(role__in=non_owner_roles)` when `non_owner_roles` is non-empty
    - Always filtering `workspace_id=workspace_id, user_id=account_id, status="active"`.
  - Update `owner_membership_for(account_id, workspace_id, permission, *, lock=False)`:
    - When `lock=True`: lock `Workspace` (`filter(pk=workspace_id, owner_id=account_id)` if `allowed_roles == {"owner"}`, else `filter(pk=workspace_id)`), then lock `memberships_granting(...).select_for_update(of=("self",))`.
    - Add semantic alias `active_membership_for = owner_membership_for` for readability in new code while keeping `owner_membership_for` 100% compatible with existing callers and tests.
- **`apps/workspaces/application/audit.py`**:
  - Add `record_staff_audit(workspace_id, actor_membership_id, *, action, occurred_at, metadata, request_id)` enforcing `connection.in_atomic_block` and PII-free dict validation.
- **`apps/integrations/application/events.py`**:
  - Add transactional helpers `record_membership_invited`, `record_membership_invitation_revoked`, `record_membership_accepted`, and `record_membership_revoked` delegating to `record_event(...)` with exact minimal payloads per [contracts/staff-invitations-revocation.md](contracts/staff-invitations-revocation.md).
- **`apps/workspaces/application/staff.py` (new)**:
  - Transport-neutral exceptions: `StaffNotFound`, `StaffValidation`, `StaffConflict`, `InvalidStaffTransition`, `StaffPermissionDenied`.
  - Actor dataclasses: `StaffSessionActor(token, source)`, `StaffCredentialActor(credential_id)`.
  - **`StaffManagementService`**:
    - `list_accessible_workspaces(token, source, *, limit=25, cursor=None)` — cursor-paginated active memberships for authenticated user (`select_related("workspace")`, single bounded query).
    - `list_memberships(actor, workspace_id, *, status=None, limit=25, cursor=None)` — cursor-paginated memberships (`select_related("user")`, single bounded query).
    - `get_membership(actor, workspace_id, membership_id)` — single membership + `ETag`.
    - `revoke_membership(actor, workspace_id, membership_id, *, idempotency_key, expected_etag=None, request_id=None)` — atomic via `IdempotencyService.run_atomic`, deterministic lock `Workspace -> actor -> target Membership`, enforces owner protection & active check, writes audit + `membership.revoked` event.
    - `list_invitations(actor, workspace_id, *, status=None, limit=25, cursor=None)` — cursor-paginated invitations with derived `expired` handling.
    - `create_invitation(actor, workspace_id, *, email, role, locale=None, idempotency_key, request_id=None)` — rate-limited, atomic via `IdempotencyService.run_atomic`, auto-expires stale pending rows for same canonical email, enforces no active member & no live pending invite, generates/hashes/encrypts token, writes audit + `membership.invited` event, schedules `transaction.on_commit(broker.enqueue)`.
    - `revoke_invitation(actor, workspace_id, invitation_id, *, idempotency_key, expected_etag=None, request_id=None)` — atomic via `IdempotencyService.run_atomic`, checks optional `If-Match`, transitions `pending -> revoked`, clears `encrypted_token`, suppresses unsent delivery, writes audit + `membership.invitation_revoked` event.
    - `accept_invitation(token, source, *, invitation_token, idempotency_key, request_id=None)` — validates token syntax, authenticates live verified `PlatformSession`, rate-limits, looks up by `token_digest` + verifies `canonical_email` match (uniform `404` otherwise), runs `IdempotencyService.run_atomic`, locks `auth_user -> Workspace -> StaffInvitation -> Membership`, creates/reactivates non-owner `Membership`, marks invitation `accepted` & clears `encrypted_token`, writes audit + `membership.accepted` event.
- **`apps/workspaces/application/staff_delivery.py` (new)**:
  - **`StaffInvitationDeliveryService(token_cipher, mail_adapter, accept_origin, clock)`**:
    - `deliver(invitation_id) -> str`: Phase 1 short atomic claim (`select_for_update(of=("self",), skip_locked=True)`) -> Phase 2 lock-free SMTP send -> Phase 3 short atomic outcome update (`sent` + wipe `encrypted_token`, or `pending` + backoff, or `exhausted`/`suppressed` + wipe `encrypted_token`).
    - `sweep(batch_size=100) -> int`: recovers stale `sending` rows (`>= 120s`) and delivers due `pending` rows in bounded batches.

### 4. Infrastructure, Tasks, Wiring & API (`apps/workspaces/`)

- **`apps/workspaces/infrastructure/staff_delivery.py` (new)**:
  - `StaffInvitationTokens`: `create() -> (token, digest)` (`"msi_" + secrets.token_urlsafe(32)`, SHA-256 hex), `digest(token)`.
  - `StaffInvitationTokenCipher`: Fernet protect/reveal bound to `(invitation_id, canonical_email)` using `STAFF_INVITATION_TOKEN_KEY or REGISTRATION_CODE_KEY`.
  - `SmtpStaffInvitationMailAdapter`: sends UTF-8 plain-text email via Django `send_mail` when `REGISTRATION_MAIL_ENABLED` (or `STAFF_INVITATION_MAIL_ENABLED`) is enabled; translates failures to `StaffMailDeliveryFailed("mail_disabled" | "smtp_unavailable")`.
  - `CeleryStaffInvitationBroker`: calls `deliver_staff_invitation.delay(invitation_id)` with error suppression on broker outage.
- **`apps/workspaces/infrastructure/rate_limits.py`**:
  - Add `StaffAdmission` using `SharedRateLimiter` with `WORKSPACE_STAFF_RATE_NAMESPACE` and `WORKSPACE_STAFF_LIMITS`.
- **`apps/workspaces/tasks.py` (new)**:
  - `@shared_task(name="workspaces.deliver_staff_invitation", ignore_result=True)`
  - `@shared_task(name="workspaces.sweep_staff_invitations", ignore_result=True)`
- **`modora/settings.py`**:
  - Add `"apps.workspaces.tasks"` to `CELERY_IMPORTS` and `"workspaces-staff-invitation-sweep"` (`30.0`s) to `CELERY_BEAT_SCHEDULE`.
  - Add `WORKSPACE_STAFF_RATE_NAMESPACE`, `WORKSPACE_STAFF_LIMITS`, `STAFF_INVITATION_LIFETIME_DAYS = 7`, `STAFF_INVITATION_TOKEN_KEY`.
- **`apps/workspaces/bootstrap.py`**:
  - Wire `staff_management_service()` and `staff_invitation_delivery_service()`.
- **`apps/workspaces/api/staff_views.py` (new)** & **`apps/workspaces/api/urls.py`**:
  - Thin HTTP endpoints for all 7 new paths (8 operations), dual-channel session + Bearer where specified, strict JSON size/key validation, `Cache-Control: no-store`, `ETag`, `Idempotent-Replayed`, and bilingual Problem Details mapping.
- **`modora/api/openapi.py`**, **`deploy/staging/nginx.conf`**, **`tests/test_openapi_contract.py`**, **`tests/test_staging_contract.py`**:
  - Register schemas (`Membership`, `MembershipPage`, `StaffInvitation`, `StaffInvitationPage`, `StaffInvitationCreate`, `StaffInvitationAccept`, `AcceptedInvitation`, `AccessibleWorkspaceItem`, `AccessibleWorkspacePage`) and all 7 paths / 8 operations (`83` paths / `107` ops).
  - Add private proxy routing for `/v1/workspaces/accessible`, `/v1/memberships`, and `/v1/staff_invitations` in `deploy/staging/nginx.conf` and verify in `tests/test_staging_contract.py`.

---

## Frontend Layered Design (`frontend/src/` + `frontend/tests/`)

- **`frontend/src/workspaces/staffApi.ts` (new)**:
  - Typed API client for `listAccessibleWorkspaces`, `listMemberships`, `getMembership`, `revokeMembership`, `listStaffInvitations`, `createStaffInvitation`, `revokeStaffInvitation`, `acceptStaffInvitation`.
  - Sends `Accept-Language`, `Modora-Workspace` (for workspace-scoped endpoints), `X-CSRFToken`, `Idempotency-Key`, and optional `If-Match`. Maps RFC 9457 error codes cleanly.
- **`frontend/src/workspaces/WorkspaceTeam.tsx` (new)**:
  - Bilingual EN/AR RTL/LTR Team Management section mounted in `WorkspacePage` for workspace owners:
    - **Invite staff form**: email (`dir="ltr"`, `inputMode="email"`), role selector (`receptionist` / `provider`), durable `Idempotency-Key` preserved across retries, localized validation/conflict/rate-limit feedback.
    - **Pending invitations list**: shows email (`<bdi dir="ltr">`), localized role label, localized status & delivery state badges, expiry timestamp (`<bdi dir="ltr">`), cursor pagination, and accessible `<dialog>` confirmation to revoke pending invitations (sending `If-Match` when available + `Idempotency-Key`).
    - **Workspace memberships list**: shows email (`<bdi dir="ltr">`), localized role label, active/revoked status badge, owner protection (no revoke button rendered for `role === "owner"`), cursor pagination, and accessible `<dialog>` confirmation to revoke active non-owner staff.
    - Fires `workspace-authority-lost` event on `401`/`404` for immediate concealment.
- **`frontend/src/workspaces/AcceptInvitationPage.tsx` (new)**:
  - Dedicated route `/accept-invitation`:
    - Reads `#token=msi_...` from `window.location.hash` on mount, stores in tab-scoped `sessionStorage` (`modora.pending_invitation_token`), and immediately clears the URL hash via `window.history.replaceState(null, "", "/accept-invitation")` so the secret never lingers in history or browser bars.
    - Also supports manual invitation code input (`dir="ltr"`) if the user pastes the code from email.
    - Checks `currentSession(locale)`:
      - When signed out: displays clear bilingual prompt with safe links to `/sign-in?next=%2Faccept-invitation` and `/register?next=%2Faccept-invitation` (preserving the token only in client-side `sessionStorage`, never in query strings).
      - When signed in: displays current signed-in email (`<bdi dir="ltr">`) and "Accept invitation" button sending `POST /v1/staff_invitations/accept` with `Idempotency-Key` + CSRF; clears `sessionStorage` on success and displays localized confirmation with link to `/account/workspace`.
      - Handles `404` (invalid/wrong-email), `409` (expired/revoked/already-accepted), `429` (rate-limited), and `503` (unavailable) with accessible `role="alert"` messages.
- **`frontend/src/session/SignInPage.tsx`** & **`frontend/src/registration/RegistrationPage.tsx`**:
  - Allow-list exact path `/accept-invitation` as a safe `next` return path (never allowing arbitrary external or open-redirect URLs).
  - In `RegistrationPage.tsx`, when `next === "/accept-invitation"`, link the post-verification "Sign in" CTA to `/sign-in?next=%2Faccept-invitation`.
- **`frontend/src/session/AccountPage.tsx`** & **`frontend/src/workspaces/WorkspacePage.tsx`**:
  - `AccountPage.tsx`: load `listAccessibleWorkspaces(locale)` alongside session info and render clickable workspace links (`/account/workspace?workspace=<id>` or switcher) with localized role badge so invited staff can discover and open workspaces they belong to.
  - `WorkspacePage.tsx`:
    - Keep existing owned-workspace creation and owner flow 100% intact for owners (`ownedWorkspace` + `currentWorkspace` + all owner panels + new `<WorkspaceTeam />`).
    - When `ownedWorkspace` returns `null` OR when `?workspace=<uuid>` targets an active staff membership from `listAccessibleWorkspaces`: load the active staff membership (`receptionist` / `provider`) and render the staff-permitted operational workspace panels (`WorkspaceAppointmentAvailability`, `WorkspaceAppointmentRequests`, `WorkspaceAppointmentCalendar`, `WorkspaceCustomers` for receptionist/provider) plus a workspace switcher if the user has multiple accessible workspaces!
    - On `workspace-authority-lost` or revalidation where membership is revoked, immediately conceal all workspace data and display the localized unavailable/revoked notice.
- **`frontend/src/App.tsx`**, **`frontend/src/i18n/messages.ts`**, **`frontend/src/i18n/document.ts`**:
  - Add `/accept-invitation` route in `App.tsx`, localized `staffMessages` in `messages.ts`, and document title mapping in `document.ts`.
- **`frontend/tests/workspace-staff.spec.ts` (new)**:
  - Comprehensive Playwright E2E suite covering EN (LTR desktop) and AR (RTL 320px mobile & desktop): invite staff, duplicate/validation handling, revoke pending invitation, unauthenticated `#token=...` -> `/sign-in?next=%2Faccept-invitation` -> accept flow, active member list & owner protection, revoke active receptionist, and immediate UI concealment on authority loss.

---

## Disjoint Parallel File Ownership Map

Two implementers can execute Backend and Frontend in parallel with **ZERO overlapping files**:

### Backend Track (Owner: Backend Implementer)
- `apps/workspaces/domain/permissions.py`
- `apps/workspaces/domain/staff.py` *(new)*
- `apps/workspaces/domain/audit.py`
- `apps/workspaces/domain/support_access.py`
- `apps/workspaces/models.py`
- `apps/workspaces/migrations/0007_staff_invitations_and_audit.py` *(new)*
- `apps/workspaces/application/permissions.py`
- `apps/workspaces/application/audit.py`
- `apps/workspaces/application/staff.py` *(new)*
- `apps/workspaces/application/staff_delivery.py` *(new)*
- `apps/workspaces/infrastructure/staff_delivery.py` *(new)*
- `apps/workspaces/infrastructure/rate_limits.py`
- `apps/workspaces/tasks.py` *(new)*
- `apps/workspaces/bootstrap.py`
- `apps/workspaces/api/staff_views.py` *(new)*
- `apps/workspaces/api/transport.py`
- `apps/workspaces/api/urls.py`
- `apps/integrations/domain/credentials.py`
- `apps/integrations/domain/webhooks.py`
- `apps/integrations/models.py`
- `apps/integrations/migrations/0012_membership_credential_scopes.py` *(new)*
- `apps/integrations/application/events.py`
- `modora/settings.py`
- `modora/api/openapi.py`
- `deploy/staging/nginx.conf`
- `apps/workspaces/tests/test_staff_policy.py` *(new)*
- `apps/workspaces/tests/test_staff_invitations.py` *(new)*
- `apps/workspaces/tests/test_staff_revocation_concurrency.py` *(new)*
- `apps/workspaces/tests/test_staff_delivery.py` *(new)*
- `apps/catalog/tests/test_location_policy.py`
- `apps/catalog/tests/test_service_policy.py`
- `apps/catalog/tests/test_provider_policy.py`
- `apps/customers/tests/test_customer_policy.py`
- `apps/integrations/tests/test_credential_storage.py`
- `tests/test_openapi_contract.py`
- `tests/test_staging_contract.py`

### Frontend Track (Owner: Frontend Implementer)
- `frontend/src/workspaces/staffApi.ts` *(new)*
- `frontend/src/workspaces/WorkspaceTeam.tsx` *(new)*
- `frontend/src/workspaces/AcceptInvitationPage.tsx` *(new)*
- `frontend/src/workspaces/WorkspacePage.tsx`
- `frontend/src/session/SignInPage.tsx`
- `frontend/src/registration/RegistrationPage.tsx`
- `frontend/src/session/AccountPage.tsx`
- `frontend/src/App.tsx`
- `frontend/src/i18n/messages.ts`
- `frontend/src/i18n/document.ts`
- `frontend/tests/workspace-staff.spec.ts` *(new)*

---

## Verification & Release Gate Commands

1. **Backend migrations & full PostgreSQL test suite**:
   - `uv run python manage.py makemigrations --check --dry-run`
   - `bash scripts/verify-backend.sh`
2. **Targeted P6.01 PostgreSQL & contract tests**:
   - `uv run pytest -p no:cacheprovider apps/workspaces/tests/test_staff_policy.py apps/workspaces/tests/test_staff_invitations.py apps/workspaces/tests/test_staff_revocation_concurrency.py apps/workspaces/tests/test_staff_delivery.py tests/test_openapi_contract.py tests/test_staging_contract.py`
3. **Static analysis & secrets**:
   - `uv run ruff check . && uv run ruff format --check . && gitleaks detect --no-git --source . --redact`
4. **Frontend checks & Playwright E2E**:
   - `cd frontend && npm run format:check && npm run lint && npm run typecheck && npm run build && npx playwright test tests/workspace-staff.spec.ts`
   - Full frontend regression: `cd frontend && npm run test:e2e`
