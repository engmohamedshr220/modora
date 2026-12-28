# Feature Specification: Invite and Revoke Staff (P6.01)

**Feature Branch**: `feat/teams-and-locations`  
**Milestone**: P6.01 — Teams and locations  
**Created**: 2026-12-26  
**Status**: Ready for implementation  
**Dependencies**: P1.01–P1.08 (Identity, Sessions, Workspace Provisioning, Settings, Memberships, Entitlements, Audit), P2.01–P2.06 (Credentials, OpenAPI, Rate Limits, Idempotency, Webhooks), P4.01–P4.13 (Appointment Scheduling)

## Overview

Solo workspace owners can already run their entire booking operation on Modora. To grow into a multi-person team without losing tenant isolation or ownership guarantees, a workspace owner needs to invite staff members by email into a defined non-owner operational role (`receptionist` or `provider`), revoke pending invitations before acceptance, view their workspace team and pending invitations, and immediately revoke active non-owner staff memberships when someone leaves or should no longer have access.

This feature delivers the complete staff invitation and revocation lifecycle across both the bilingual Arabic/English dashboard and the versioned external API, with private email delivery, immediate revocation enforcement across active sessions and concurrent operations, owner protection, transactional audit logging, and minimal privacy-safe domain events.

## User Scenarios & Testing

### User Story 1 — Invite Staff by Email with Safe Delivery and Revocation (Priority: P1)

A workspace owner (or an external integration with staff-management authority) invites a colleague by email to join the workspace as a `receptionist` or `provider`. The system records a time-limited single-use invitation, sends a private bilingual invitation email without blocking the request, and allows the owner to view pending invitations or revoke a pending invitation before it is accepted.

**Why this priority**: Inviting staff and withdrawing mistakes before acceptance is the entry point for every multi-person workspace workflow.

**Independent Test**: An owner invites a colleague by email with role `receptionist`, verifies the invitation appears in the workspace invitation list without exposing the secret token, confirms the bilingual invitation email is delivered asynchronously with a single-use code/link, and verifies revoking a second pending invitation prevents later acceptance and suppresses unsent delivery.

**Acceptance Scenarios**:

1. **Given** an authenticated workspace owner, **When** they submit an invitation for an email address not currently active in the workspace with role `receptionist` or `provider` and a fresh retry key, **Then** the invitation is created in `pending` status with a 7-day expiry, the secret invitation token is never returned in the response, a `membership.invited` event and audit entry are recorded atomically, and a bilingual invitation email is queued for asynchronous delivery after commit.
2. **Given** an owner retries the exact same invitation request with the same retry key and payload, **When** the request is processed, **Then** the original invitation result is replayed without creating a duplicate invitation, duplicate email, or duplicate event.
3. **Given** a workspace already has an active member or a live pending invitation for that canonical email address, **When** an owner attempts to create another invitation for the same email, **Then** the request is rejected with a conflict error and no duplicate record or email is created.
4. **Given** an owner attempts to invite someone with the `owner` role or an unrecognized role, **When** the request is submitted, **Then** the request is rejected as a validation error because workspace ownership cannot be granted through staff invitations.
5. **Given** a `pending` invitation, **When** the owner revokes it, **Then** its status transitions atomically to `revoked`, any unsent invitation email is suppressed, a `membership.invitation_revoked` event and audit entry are recorded, and any subsequent acceptance attempt fails.

---

### User Story 2 — Accept Staff Invitation with Verified Account Ownership (Priority: P1)

An invited person opens their invitation link or enters their single-use invitation code on the acceptance page. If signed out, they are guided cleanly to sign in or register and verify an account, then returned safely to complete acceptance. When signed in with the verified account matching the invited email, accepting activates their workspace membership immediately and grants operational permissions for their assigned role.

**Why this priority**: Without verified, single-use acceptance, invited staff cannot join the workspace or perform their operational duties.

**Independent Test**: An invited user with a verified account (including a user who already owns a separate workspace) accepts a pending invitation, immediately gains role-scoped access to the invited workspace while preserving their own workspace ownership, and cannot replay the token to create duplicate memberships.

**Acceptance Scenarios**:

1. **Given** a signed-in user whose verified email matches a live `pending` invitation, **When** they submit the single-use invitation token, **Then** the invitation transitions atomically to `accepted`, an active membership with the invited role is created (or reactivated if the user was previously revoked in this workspace), the token can never be used again, and a `membership.accepted` event and audit entry are recorded in the same transaction.
2. **Given** an invited person who is currently signed out visits the invitation acceptance page from their invitation link, **When** they choose to sign in or register and verify an account, **Then** they are returned safely to the invitation acceptance page without exposing the invitation token in server-logged URLs or allowing open redirects.
3. **Given** a signed-in user whose verified email does NOT match the invitation's recipient email (or who submits an unknown or tampered token), **When** they attempt to accept the invitation, **Then** the request fails with a uniform not-found error that reveals neither whether the token exists nor which email or workspace it belongs to.
4. **Given** a matching invitee submits a token for an invitation that has already expired, been revoked, or been accepted (without a matching retry key replay), **When** they attempt to accept it, **Then** the request is rejected as an invalid state transition and no membership change or event occurs.
5. **Given** an invited user who already owns Workspace A accepts a `receptionist` invitation in Workspace B, **When** acceptance succeeds, **Then** they retain full ownership and access to Workspace A while gaining `receptionist` access to Workspace B and seeing Workspace B in their accessible workspaces list.

---

### User Story 3 — View Team and Immediately Revoke Active Non-Owner Staff (Priority: P1)

A workspace owner views a paginated list of workspace memberships (active and revoked) and revokes an active non-owner staff member (`receptionist` or `provider`). The revocation takes effect atomically and immediately: the revoked staff member's existing session loses access to the workspace on the very next request and in any concurrent operation losing the race, while the workspace owner membership remains strictly protected from revocation.

**Why this priority**: Immediate revocation during active use is a core security requirement and an explicit P6 Exit Check criterion.

**Independent Test**: While a receptionist holds an active session and is actively reading and mutating appointments in the workspace, the owner revokes the receptionist's membership. The receptionist's next read or write against that workspace fails immediately as not found, concurrent in-flight writes serialize cleanly with zero split-brain mutations, the owner cannot revoke their own owner membership, and the receptionist's own separate workspace (if any) stays unaffected.

**Acceptance Scenarios**:

1. **Given** an active `receptionist` or `provider` membership in the workspace, **When** the owner revokes that membership, **Then** the membership transitions atomically to `revoked` with a revocation timestamp, a `membership.revoked` event and audit entry are recorded in the same transaction, and the response reflects the revoked state.
2. **Given** a receptionist whose membership has just been revoked while they remain signed in, **When** their existing session makes any workspace read or write request (appointments, customers, locations, services, providers, schedules, booking policy, or accessible workspaces), **Then** the workspace request is immediately denied as not found with zero business changes, zero events, and zero unauthorized deliveries, while their platform session and any other workspace memberships they hold remain intact.
3. **Given** a concurrent race between a receptionist mutating an appointment and the owner revoking that receptionist's membership, **When** both operations execute simultaneously, **Then** either revocation commits first and the receptionist's mutation is rejected with zero changes/events, or the mutation commits first and revocation commits immediately afterward so every subsequent request is denied.
4. **Given** the workspace's `owner` membership, **When** the owner (or a credential with staff write scope) attempts to revoke the owner membership, **Then** the operation is rejected as an invalid state transition and the owner membership remains `active` with zero events recorded.
5. **Given** a revoked staff member is later re-invited by the owner and accepts the new invitation, **When** acceptance commits, **Then** their membership in that workspace becomes `active` again with the newly invited role while preserving uniqueness of one membership per user per workspace.

---

### User Story 4 — Enforce Role Permissions, Dual-Channel Access, and Tenant Isolation (Priority: P2)

Authorized operational staff (`receptionist` and `provider`) can perform their permitted workspace operations (appointments, customers as permitted by role, and catalog/schedule reads), while administrative surfaces (workspace settings, staff management, credentials, webhooks, profile publishing, onboarding, plan access, and audit history) remain strictly owner-only. Authorized external integrations with explicit membership scopes can list/invite/revoke team members under the exact same domain rules. Cross-tenant requests always fail indistinguishably as not found.

**Why this priority**: Inviting staff only creates real value when active roles receive least-privilege operational authority and administrative boundaries stay airtight.

**Independent Test**: Verify an active `receptionist` can read/write appointments and customers and read locations/services/providers/schedules, is denied workspace settings and team management, and receives uniform `404` responses for another workspace's IDs; verify a Bearer credential with `memberships:read` / `memberships:write` works within its workspace and is denied without scope or across tenants.

**Acceptance Scenarios**:

1. **Given** an active `receptionist` membership, **When** the receptionist reads or updates appointments or customers, or reads locations, services, providers, schedules, or booking policies in their workspace, **Then** access is permitted (subject to workspace module entitlements).
2. **Given** an active `provider` membership, **When** the provider reads or updates appointments, or reads customers, locations, services, providers, schedules, or booking policies in their workspace, **Then** access is permitted, while writing customers or managing workspace settings, team, credentials, webhooks, or profile publishing is denied.
3. **Given** an active `receptionist` or `provider`, **When** they attempt to read or modify workspace settings, invite/revoke staff, list workspace memberships, manage API credentials or webhooks, or inspect audit history, **Then** access is denied without exposing administrative records.
4. **Given** an external API credential bound to Workspace A with `memberships:read` and `memberships:write` scopes, **When** it lists memberships/invitations, invites staff, revokes a pending invitation, or revokes an active non-owner membership in Workspace A, **Then** the exact same invariants, idempotency, rate limits, audit capture, and outbox events apply; when it targets a membership or invitation ID from Workspace B, it receives `404 not_found`.
5. **Given** an external API credential without `memberships:write` (or attempting to call invitation acceptance), **When** it invokes a write endpoint or acceptance endpoint, **Then** it is rejected with `403 permission_denied`.

---

### User Story 5 — Bilingual Arabic/English RTL/LTR Team Management and Acceptance UI (Priority: P2)

Workspace owners manage their team directly from the dashboard in Arabic (RTL) or English (LTR) on both desktop and mobile viewports (down to 320px), and invited staff can accept invitations seamlessly in either language with bidirectional-safe email/code display and immediate UI concealment on session or authority loss.

**Why this priority**: Every Modora product capability must work end-to-end in both Arabic and English across desktop and mobile without layout breakage or leaked state.

**Independent Test**: Using Playwright in English (LTR) and Arabic (RTL, 320px mobile and desktop), an owner invites a receptionist, sees the pending invitation, revokes an invitation, an invitee completes the acceptance page flow (including sign-in return), and the owner revokes the active receptionist while verifying immediate concealment on authority loss.

**Acceptance Scenarios**:

1. **Given** a signed-in workspace owner viewing the workspace dashboard in English or Arabic, **When** they open the Team section, **Then** they can submit a staff invitation (email + role), view paginated pending invitations with delivery status and expiry, revoke a pending invitation via an accessible confirmation dialog, view paginated memberships with role/status badges, and revoke an active non-owner member (while owner rows display no revoke action).
2. **Given** an invited user opens `/accept-invitation` with a client-side token fragment or enters their code manually in Arabic (RTL) or English (LTR), **When** they are signed out, **Then** the page keeps the token out of server URLs, displays clear localized instructions to sign in or register, and returns them safely to `/accept-invitation` after authentication.
3. **Given** an active `receptionist` or `provider` signed into the dashboard, **When** they visit their account or workspace page, **Then** they can select and open their accessible workspace to view operational panels permitted for their role, and if their membership is revoked, the UI immediately conceals workspace data upon revalidation or authority loss.

---

### Edge Cases

- **Case and Unicode/IDNA email variants**: Inviting `Staff@Example.COM` when `staff@example.com` already has an active membership or pending invitation is treated as the same canonical email and rejected as a conflict.
- **Expired pending invitation re-invite**: If a pending invitation for `staff@example.com` has passed its 7-day expiry, inviting `staff@example.com` again automatically marks the stale invitation `expired` (wiping any remaining encrypted token) and issues a fresh pending invitation.
- **Concurrent duplicate invitations**: Two simultaneous `POST /v1/staff_invitations` requests with different retry keys for the same email in the same workspace serialize under the workspace lock and partial unique constraint; exactly one succeeds (`201`) and the other receives `409 conflict`.
- **Concurrent invitation acceptance and revocation**: If the owner revokes a pending invitation at the exact moment the invitee attempts to accept it, both acquire the workspace and invitation locks in deterministic order; exactly one succeeds and the loser receives `409 invalid_state_transition` with zero partial state or duplicate events.
- **Concurrent double acceptance**: Two simultaneous acceptance requests for the same token with different retry keys serialize; at most one succeeds and the second receives `409 invalid_state_transition`.
- **SMTP outage or Celery broker outage during invite**: The invitation creation transaction commits cleanly without waiting on SMTP; if the Celery broker is temporarily unreachable at commit time, the periodic sweep delivers the pending invitation once connectivity recovers. Transient SMTP errors retry with bounded exponential backoff up to 5 attempts and then mark delivery `exhausted` while clearing the encrypted token.
- **Revoked or expired invitation during SMTP flight**: If an invitation is revoked or accepted before the worker claims it, delivery is suppressed and zero email is sent; if revoked during an in-flight failed SMTP attempt, no further retry is scheduled.
- **Stale ETag on revocation**: If a caller supplies `If-Match` when revoking a membership or invitation and the resource changed concurrently, the operation fails with `412 precondition_failed` and leaves state unchanged.
- **Owner self-invite**: An owner submitting their own email address receives `409 conflict` because they already hold an active membership.
- **Cross-tenant ID probing**: Supplying a valid membership ID or invitation ID belonging to Workspace B while authenticated for Workspace A always returns `404 not_found` with the identical error shape as a nonexistent UUID.
- **Idempotency key reuse with different payload**: Reusing an `Idempotency-Key` with a different email, role, or target resource fails with `409 idempotency_key_reused` without mutating state.
- **Rate limit store unavailable**: When Redis rate limiting is unavailable, rate-limited invitation/revocation/acceptance mutations fail closed with `503 service_unavailable`.

## Functional Requirements

- **FR-001 (Staff Role Preset Vocabulary & RBAC)**: Support `owner` (non-invitable, protected) and invitable non-owner roles `receptionist` and `provider`. Grant `memberships:read` and `memberships:write` exclusively to `owner`. Grant operational permissions to active `receptionist` (`appointments:read`, `appointments:write`, `customers:read`, `customers:write`, `locations:read`, `services:read`, `providers:read`, `schedules:read`, `booking_policy:read`) and active `provider` (`appointments:read`, `appointments:write`, `customers:read`, `locations:read`, `services:read`, `providers:read`, `schedules:read`, `booking_policy:read`). Keep workspace settings, profile management/publishing, catalog/schedule writes, onboarding, credentials, webhooks, plan access, and audit reads owner-only.
- **FR-002 (Authority Resolution Without Owner Spoofing)**: Resolve workspace authorization against active memberships whose role grants the requested permission. Retain the strict invariant that a membership with `role="owner"` grants authority ONLY when `workspace.owner_id == account_id`. Any non-active status (`revoked`, etc.) grants zero authority across every endpoint.
- **FR-003 (Create Staff Invitation)**: Allow workspace owners (session + CSRF) and `memberships:write` API credentials to create a `StaffInvitation` for a valid email address and non-owner role (`receptionist` | `provider`) with a required durable `Idempotency-Key`, 7-day expiry, and optional invitation email locale (`ar` | `en`, defaulting to the workspace's `default_locale`). Enforce at most one live `pending` invitation per `(workspace, canonical_email)` and reject emails that already have an `active` membership in the workspace with `409 conflict`.
- **FR-004 (Cryptographic Single-Use Invitation Token Protection)**: Generate a 256-bit cryptographically random invitation token (`msi_<43 base64url chars>`). Persist only its SHA-256 hex digest for lookup and a Fernet-encrypted copy strictly while email delivery is pending/in-flight for a pending invitation. Clear the encrypted token immediately upon email delivery, exhaustion, suppression, acceptance, revocation, or expiry. Never return, log, or embed the plaintext token in API responses, audit records, webhook events, or server-logged query strings.
- **FR-005 (Lock-Free Transactional Invitation Email Delivery & Sweep)**: Persist email delivery state atomically with `StaffInvitation` creation and enqueue a background delivery task on transaction commit carrying only the invitation UUID. Execute SMTP delivery strictly outside database transactions and locks using a two-phase claim/outcome pattern (`select_for_update(skip_locked=True)`), bounded exponential backoff (5 max attempts: 60s, 300s, 1800s, 7200s), stale-sending recovery (120s), and a periodic sweep task (batch max 100). Suppress unsent emails automatically if the invitation is revoked, accepted, or expired.
- **FR-006 (List and Revoke Pending Invitations)**: Provide cursor-paginated listing of workspace invitations (filterable by `status`: `pending`, `accepted`, `revoked`, `expired`) for owners and `memberships:read` credentials, returning privacy-safe metadata (no token or token digest) and `ETag`. Provide atomic revocation of a `pending` invitation (with required `Idempotency-Key` and optional `If-Match`) for owners and `memberships:write` credentials, transitioning `pending -> revoked`, clearing `encrypted_token`, and rejecting non-pending/expired invitations with `409 invalid_state_transition`.
- **FR-007 (Accept Staff Invitation)**: Provide an authenticated session-only acceptance endpoint (with CSRF and required `Idempotency-Key`) accepting `{"token": "..."}` in the JSON body. Require a live verified account whose canonical email matches the invitation's canonical email. Return uniform `404 not_found` for unknown tokens or email mismatches, and `409 invalid_state_transition` for matching-email expired/revoked/already-accepted invitations (except durable idempotent replays). Atomically consume the invitation and create or reactivate the user's `Membership` in the workspace with the invited role.
- **FR-008 (List Workspace Memberships & Detail)**: Provide cursor-paginated listing of workspace memberships (filterable by `status`: `active`, `revoked`) and single-membership detail with `ETag` for owners and `memberships:read` credentials. Exclude password hashes, session tokens, and cross-tenant data; include member display email, role, status, and timestamps.
- **FR-009 (Accessible Workspaces Discovery)**: Provide a cursor-paginated account-scoped endpoint for any authenticated verified user listing all workspaces where they hold an `active` membership (including owned and staff workspaces) with role and membership metadata, without altering `/v1/workspaces/owned` behavior. Immediately exclude any workspace after membership revocation.
- **FR-010 (Atomic Staff Revocation & Owner Protection)**: Provide atomic revocation of an active non-owner membership (with required `Idempotency-Key` and optional `If-Match`) for owners and `memberships:write` credentials. Lock the workspace row and target membership row in deterministic order (`Workspace -> Membership`), reject attempts to revoke the `owner` membership or an already-revoked membership with `409 invalid_state_transition`, set `status="revoked"` and `revoked_at=now`, and deny all subsequent workspace requests from the revoked member's session immediately without revoking their platform session or ownership of other workspaces.
- **FR-011 (Transactional Audit Entries & Outbox Events)**: Record a `WorkspaceAuditEntry` and an immutable `integrations.Event` inside the same database transaction for every committed staff transition: `membership.invited`, `membership.invitation_revoked`, `membership.accepted`, and `membership.revoked`. Event payloads and audit `changed_fields` MUST be minimal and strictly exclude emails, tokens, and secrets. Rollbacks MUST persist zero audit entries and zero events. Allow webhook endpoints to subscribe to all four new event types.
- **FR-012 (API Credential Scopes & Rate Limiting)**: Register `memberships:read` and `memberships:write` API credential scopes, enforce shared Redis rate limits on list, invite, revoke, and accept operations (failing closed with `503` when Redis is unavailable and returning `429` with `Retry-After` when exceeded), and enforce strict `Cache-Control: no-store` and `404 not_found` cross-tenant isolation across all new endpoints.
- **FR-013 (OpenAPI 3.1.0 & Staging Proxy Contract)**: Publish all 7 new paths / 8 operations and their schemas in `/v1/openapi.json` (updating totals from `76` paths / `99` operations to `83` paths / `107` operations) and route the new paths in `deploy/staging/nginx.conf` behind staging basic auth with strict proxy header sanitization.
- **FR-014 (Bilingual Dashboard Team UI & Staff Access)**: Build a bilingual Arabic (RTL) / English (LTR) Team management section in the workspace dashboard (invite form, pending invitations table/cards with revoke dialog, memberships list with owner protection and revoke dialog, pagination, and authority-loss concealment) and allow invited staff to discover and open their authorized workspace from the dashboard.
- **FR-015 (Bilingual Invitation Acceptance Flow & Safe Auth Return)**: Build a dedicated bilingual `/accept-invitation` page that extracts `#token=...` client-side and strips it immediately from the browser URL, supports manual code paste, routes unauthenticated visitors through safe allow-listed `/sign-in?next=%2Faccept-invitation` and `/register?next=%2Faccept-invitation` return flows, and handles all acceptance outcomes with accessible localized feedback.

## Key Entities

- **Membership (`workspaces.Membership`)**: Links a `PlatformAccount` to a `Workspace` with `role` (`owner`, `receptionist`, `provider`), `status` (`active`, `revoked`), `revoked_at` (nullable), `created_at`, and `updated_at`. Enforces unique `(workspace, user)` and unique active/single `owner` per workspace.
- **StaffInvitation (`workspaces.StaffInvitation`)**: Workspace-scoped single-use invitation targeting a `canonical_email` with non-owner `role` (`receptionist`, `provider`), `locale` (`ar`, `en`), `status` (`pending`, `accepted`, `revoked`, `expired`), cryptographic `token_digest` (unique SHA-256), ephemeral `encrypted_token`, `expires_at`, lifecycle timestamps (`accepted_at`, `revoked_at`), actor/result references (`invited_by_membership_id` / `invited_by_credential_id`, `accepted_by_user`, `membership`), and email delivery tracking (`delivery_state`, `delivery_attempt_count`, `next_delivery_at`, `last_delivery_attempt_at`, `sent_at`, `last_delivery_error_code`).
- **WorkspaceAuditEntry (`workspaces.WorkspaceAuditEntry`)**: Extended with actions `membership.invited`, `membership.invitation_revoked`, `membership.accepted`, and `membership.revoked`.
- **Event (`integrations.Event`) & Webhook Subscriptions**: Extended with minimal privacy-safe outbox events `membership.invited`, `membership.invitation_revoked`, `membership.accepted`, and `membership.revoked`.
- **ApiCredential (`integrations.ApiCredential`)**: Extended with `memberships:read` and `memberships:write` scope bits.

## Success Criteria

- **SC-001 (End-to-End Invitation & Acceptance)**: An owner can invite a `receptionist` or `provider` by email, deliver the bilingual email without holding database locks during SMTP, accept the invitation as the matching verified user (including a user who already owns another workspace), and verify active operational access with `membership.invited` and `membership.accepted` events and audit entries recorded atomically.
- **SC-002 (Immediate Revocation Under Contention)**: On real PostgreSQL, revoking an active receptionist during concurrent appointment activity serializes cleanly with zero split-brain mutations, denies the very next request from the receptionist's session immediately (`404 not_found`), records one `membership.revoked` event and audit entry, leaves the receptionist's separate owned workspace intact, and blocks any attempt to revoke the workspace owner (`409 invalid_state_transition`).
- **SC-003 (Security & Privacy Guarantees)**: Zero plaintext invitation tokens appear in API responses, database logs, audit entries, webhook events, or server URLs; wrong-account or unknown-token acceptance returns uniform `404 not_found`; cross-tenant membership/invitation IDs return uniform `404 not_found`; Redis rate limits and durable idempotency prevent abuse and duplicate side effects.
- **SC-004 (Transactional Integrity & Delivery Resilience)**: Failed/rolled-back invitation, acceptance, or revocation transactions leave zero partial rows, zero audit entries, zero webhook events, and zero emails; transient SMTP failures retry with bounded backoff up to 5 attempts without holding DB locks; revoking an unsent invitation suppresses email delivery.
- **SC-005 (Contract & Quality Gates)**: OpenAPI contract (`83` paths / `107` operations), staging Nginx contract, backend PostgreSQL suite (`bash scripts/verify-backend.sh`), Ruff lint/format, Gitleaks secret scan, frontend typecheck/lint/format/build, and Playwright E2E tests in English (LTR) and Arabic (RTL, 320px and desktop) all pass.

## Assumptions & Scope Boundaries

- **Included in P6.01**: Workspace-wide staff invitations (`receptionist`, `provider`), single-use token lifecycle, lock-free bilingual invitation email delivery, verified-account acceptance, staff membership listing and immediate revocation, owner protection, role permission enforcement for `receptionist` and `provider`, dual-channel session + API credential support, transactional audit & outbox events, and bilingual dashboard/acceptance UI.
- **Deferred to P6.02**: Branch and department entities and scoping memberships/roles/records to specific branches or departments.
- **Deferred to P6.03**: Multi-location schedule coordination across authorized locations and shared-provider conflict detection across workspaces.
- **Out of Scope**: Workspace ownership transfer, custom user-defined roles, per-plan staff seat quotas (no commercial limit exists in `WorkspaceEntitlement` yet; staff invitations require no extra entitlement module in P6.01), and automatic provider-record creation on invitation acceptance (providers remain managed explicitly in `catalog`).
