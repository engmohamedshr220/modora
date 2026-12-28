# HTTP & Event Contracts: Invite and Revoke Staff (P6.01)

**Feature**: `049-staff-invitations-revocation`  
**OpenAPI Version**: `3.1.0`  
**OpenAPI Delta**: `+7` paths (`76 -> 83`), `+8` operations (`99 -> 107`)

All responses include `Modora-Request-Id` and `Cache-Control: no-store`. All errors use RFC 9457 `application/problem+json` with bilingual `title`/`detail` per `Accept-Language` (`en`, `ar`). Secrets and tokens NEVER appear in URLs, query strings, logs, or API responses.

---

## 1. Schemas

### `Membership`
```json
{
  "id": "2f1c0000-0000-4000-8000-000000000010",
  "workspace_id": "a7d40000-0000-4000-8000-000000000001",
  "user_id": "9b2a0000-0000-4000-8000-000000000002",
  "user_email": "receptionist@example.com",
  "role": "receptionist",
  "status": "active",
  "revoked_at": null,
  "created_at": "2027-01-10T08:30:00Z",
  "updated_at": "2027-01-10T08:30:00Z"
}
```
- `ETag` format: `"membership-v1:<id>:<updated_at_rfc3339>"`
- `role`: `"owner" | "receptionist" | "provider"`
- `status`: `"active" | "revoked"`

### `StaffInvitation`
```json
{
  "id": "5d1e0000-0000-4000-8000-000000000020",
  "workspace_id": "a7d40000-0000-4000-8000-000000000001",
  "email": "receptionist@example.com",
  "role": "receptionist",
  "locale": "en",
  "status": "pending",
  "delivery_state": "pending",
  "delivery_attempt_count": 0,
  "sent_at": null,
  "expires_at": "2027-01-17T08:30:00Z",
  "accepted_at": null,
  "revoked_at": null,
  "membership_id": null,
  "created_at": "2027-01-10T08:30:00Z",
  "updated_at": "2027-01-10T08:30:00Z"
}
```
- `ETag` format: `"staff-invitation-v1:<id>:<updated_at_rfc3339>"`
- `role`: `"receptionist" | "provider"`
- `status`: `"pending" | "accepted" | "revoked" | "expired"` (derived as `"expired"` when stored `pending` and `now >= expires_at`)
- `delivery_state`: `"pending" | "sending" | "sent" | "exhausted" | "suppressed"`
- **NEVER includes `token`, `token_digest`, or `encrypted_token`.**

### `AccessibleWorkspaceItem`
```json
{
  "workspace": {
    "id": "a7d40000-0000-4000-8000-000000000001",
    "name": "Cairo Clinic",
    "default_locale": "ar",
    "currency": "EGP",
    "time_zone": "Africa/Cairo",
    "created_at": "2027-01-01T08:00:00Z",
    "updated_at": "2027-01-01T08:00:00Z"
  },
  "membership": {
    "id": "2f1c0000-0000-4000-8000-000000000010",
    "role": "receptionist",
    "status": "active",
    "created_at": "2027-01-10T08:30:00Z",
    "updated_at": "2027-01-10T08:30:00Z"
  }
}
```

### `AcceptedInvitation`
```json
{
  "membership": {
    "id": "2f1c0000-0000-4000-8000-000000000010",
    "workspace_id": "a7d40000-0000-4000-8000-000000000001",
    "user_id": "9b2a0000-0000-4000-8000-000000000002",
    "user_email": "receptionist@example.com",
    "role": "receptionist",
    "status": "active",
    "revoked_at": null,
    "created_at": "2027-01-10T08:30:00Z",
    "updated_at": "2027-01-10T08:30:00Z"
  },
  "workspace": {
    "id": "a7d40000-0000-4000-8000-000000000001",
    "name": "Cairo Clinic"
  }
}
```

---

## 2. Endpoints

### 2.1 `GET /v1/workspaces/accessible` (`listAccessibleWorkspaces`)
- **Auth**: Verified `PlatformSession` cookie only. Rejects `Authorization` header (`403 permission_denied`), rejects `Modora-Workspace` header (`400 validation_error`, field `"modora_workspace"`), and rejects unexpected query params or non-empty body (`400 validation_error`).
- **Query Params**: `limit` (1–100, default 25), `cursor` (account-scoped `SignedCursorCodec`, salt `"workspaces.accessible.cursor.v1"`).
- **Order**: `(membership.created_at ASC, membership.id ASC)`.
- **Filter**: Only `Membership` rows for the authenticated user with `status="active"` and valid role grant (if `role="owner"`, requires `workspace.owner_id == account_id`; if `role in ("receptionist", "provider")`, active membership suffices).
- **Response `200`**: `{"next": "<url|null>", "previous": "<url|null>", "results": [AccessibleWorkspaceItem]}`.
- **Errors**: `400 validation_error`, `401 authentication_required`, `403 permission_denied`, `405 method_not_allowed`, `429 rate_limited`, `500 internal_error`, `503 service_unavailable`.

### 2.2 `GET /v1/memberships` (`listMemberships`)
- **Auth**:
  - Session (`Modora-Workspace` + verified `PlatformSession` + owner role granting `memberships:read`)
  - Bearer (`Authorization: Bearer <secret>` with scope `memberships:read`; rejects session cookie and `Modora-Workspace` header with `403 permission_denied`)
- **Query Params**: `status` (`active` | `revoked`, optional), `limit` (1–100, default 25), `cursor` (workspace-scoped `SignedCursorCodec`, salt `"workspaces.memberships.cursor.v1"`).
- **Order**: `(created_at ASC, id ASC)`.
- **Response `200`**: `{"next": "<url|null>", "previous": "<url|null>", "results": [Membership]}` (single `select_related("user")` query; bounded N+1-free).
- **Errors**: `400`, `401`, `403`, `404` (non-owner or unknown workspace), `405`, `429`, `500`, `503`.

### 2.3 `GET /v1/memberships/{id}` (`getMembership`)
- **Auth**: Same as `GET /v1/memberships` (`memberships:read`).
- **Response `200`**: `Membership` with `ETag` header.
- **Errors**: `400`, `401`, `403`, `404` (unknown ID, cross-tenant ID, or non-owner caller), `405`, `429`, `500`, `503`.

### 2.4 `POST /v1/memberships/{id}/revoke` (`revokeMembership`)
- **Auth**:
  - Session (`Modora-Workspace` + CSRF + verified `PlatformSession` + `memberships:write`)
  - Bearer (`memberships:write`)
- **Headers**: `Idempotency-Key` (**required**, 1–255 ASCII printable chars), `If-Match` (optional; exact `ETag` match checked under lock -> `412 precondition_failed` if stale).
- **Body**: `{}` (JSON object, max 2048 bytes, no unknown keys).
- **Idempotency Scope**: `operation="workspaces.memberships.revoke"`, route `f"/v1/memberships/{membership_id}/revoke"`, fingerprint payload `{"membership_id": str(membership_id), "if_match": expected_etag}`.
- **Behavior**:
  - Locks `Workspace`, verifies actor authority, locks target `Membership(pk=id, workspace_id=workspace_id)`.
  - Missing or cross-tenant `id` -> `404 not_found`.
  - Target `role == "owner"` OR `target.user_id == workspace.owner_id` -> `409 invalid_state_transition` (owner protection invariant).
  - Target `status != "active"` -> `409 invalid_state_transition`.
  - Sets `status="revoked"`, `revoked_at=now`, `updated_at=max(now, updated_at + 1µs)`.
  - Writes `WorkspaceAuditEntry(action="membership.revoked")` and `integrations.Event(type="membership.revoked")` in the same transaction.
- **Response `200`**: `Membership` with updated `ETag` (and `Idempotent-Replayed: true` on replay).
- **Errors**: `400`, `401`, `403`, `404`, `405`, `409` (`invalid_state_transition`, `idempotency_key_reused`, `idempotency_in_progress`), `412 precondition_failed`, `413`, `415`, `429`, `500`, `503`.

### 2.5 `GET /v1/staff_invitations` (`listStaffInvitations`)
- **Auth**: Same as `GET /v1/memberships` (`memberships:read`).
- **Query Params**: `status` (`pending` | `accepted` | `revoked` | `expired`, optional), `limit` (1–100, default 25), `cursor` (workspace-scoped `SignedCursorCodec`, salt `"workspaces.staff_invitations.cursor.v1"`).
  - Filter semantics:
    - `status=pending` → `Q(status="pending", expires_at__gt=now)`
    - `status=expired` → `Q(status="expired") | Q(status="pending", expires_at__lte=now)`
    - `status=accepted` → `Q(status="accepted")`
    - `status=revoked` → `Q(status="revoked")`
- **Order**: `(created_at ASC, id ASC)`.
- **Response `200`**: `{"next": "<url|null>", "previous": "<url|null>", "results": [StaffInvitation]}`.

### 2.6 `POST /v1/staff_invitations` (`createStaffInvitation`)
- **Auth**: Same as `POST /v1/memberships/{id}/revoke` (`memberships:write`).
- **Headers**: `Idempotency-Key` (**required**).
- **Body** (max 2048 bytes, strict keys):
  ```json
  {
    "email": "receptionist@example.com",
    "role": "receptionist",
    "locale": "en"
  }
  ```
  - `email` (required): validated via `canonical_address` + Django `validate_email`.
  - `role` (required): `"receptionist"` or `"provider"` (`"owner"` or unknown -> `400 validation_error`, field `"role"`).
  - `locale` (optional): `"en"` or `"ar"`; defaults to `workspace.default_locale`.
- **Idempotency Scope**: `operation="workspaces.staff_invitations.create"`, route `"/v1/staff_invitations"`, fingerprint payload `{"canonical_email": canonical, "role": role, "locale": resolved_locale}`.
- **Behavior**:
  - Rate-limited via `StaffAdmission.admit_invite(...)`.
  - Under `Workspace` lock:
    - Reject if an active `Membership` exists for `(workspace_id, user__canonical_email=canonical)` -> `409 conflict`.
    - Materialize any expired `status="pending", expires_at__lte=now` invitations for `(workspace_id, canonical_email=canonical)` to `status="expired"`, `encrypted_token=""`, `delivery_state="suppressed"` (if `pending`), `next_delivery_at=None`.
    - Reject if a live `status="pending"` invitation still exists for `(workspace_id, canonical_email=canonical)` -> `409 conflict`.
    - Generate token `msi_<43 chars>`, compute SHA-256 `token_digest`, encrypt with Fernet (`StaffInvitationTokenCipher`), insert `StaffInvitation`, record `WorkspaceAuditEntry(action="membership.invited")` and `integrations.Event(type="membership.invited")`.
    - Register `transaction.on_commit(lambda: broker.enqueue(str(invitation.pk)))`.
- **Response `201`**: `StaffInvitation` + `ETag` (and `Idempotent-Replayed: true` on replay).

### 2.7 `POST /v1/staff_invitations/{id}/revoke` (`revokeStaffInvitation`)
- **Auth**: Same as `POST /v1/memberships/{id}/revoke` (`memberships:write`).
- **Headers**: `Idempotency-Key` (**required**), `If-Match` (optional -> `412 precondition_failed` if stale).
- **Body**: `{}` (max 2048 bytes).
- **Idempotency Scope**: `operation="workspaces.staff_invitations.revoke"`, route `f"/v1/staff_invitations/{invitation_id}/revoke"`, fingerprint payload `{"invitation_id": str(invitation_id), "if_match": expected_etag}`.
- **Behavior**:
  - Locks `Workspace`, locks `StaffInvitation(pk=id, workspace_id=workspace_id)`.
  - Missing or cross-tenant `id` -> `404 not_found`.
  - If `status != "pending"` OR `now >= expires_at` -> `409 invalid_state_transition`.
  - Sets `status="revoked"`, `revoked_at=now`, `encrypted_token=""`, `updated_at=max(...)`; if `delivery_state == "pending"`, sets `delivery_state="suppressed"`, `next_delivery_at=None`.
  - Records `WorkspaceAuditEntry(action="membership.invitation_revoked")` and `integrations.Event(type="membership.invitation_revoked")` in the same transaction.
- **Response `200`**: `StaffInvitation` + updated `ETag` (and `Idempotent-Replayed: true` on replay).

### 2.8 `POST /v1/staff_invitations/accept` (`acceptStaffInvitation`)
- **Auth**: Verified `PlatformSession` cookie + CSRF only. Rejects `Authorization` header (`403 permission_denied`) and rejects `Modora-Workspace` header (`400 validation_error`).
- **Headers**: `Idempotency-Key` (**required**).
- **Body** (max 2048 bytes, strict key `{"token"}`):
  ```json
  {
    "token": "msi_..."
  }
  ```
- **Behavior**:
  - Validates `token` format (`^msi_[A-Za-z0-9_-]{43}$` -> `400 validation_error` on malformed shape, without touching DB).
  - Resolves current verified `PlatformSession` (`401 authentication_required` if missing/expired/revoked).
  - Applies Redis rate limit `StaffAdmission.admit_accept(account.id, source)` (`429` / `503`).
  - Looks up `StaffInvitation` by `token_digest = sha256(token)`.
  - If no row exists OR `row.canonical_email != account.canonical_email` -> `404 not_found` (uniform privacy-safe response; zero existence or email disclosure).
  - Runs `IdempotencyService().run_atomic(...)` with `workspace_id=row.workspace_id`, `caller_type="public_account"`, `caller_id=account.id`, `operation="workspaces.staff_invitations.accept"`, route `"/v1/staff_invitations/accept"`, fingerprint `{"token_digest": token_digest}`:
    - Re-locks verified account (`locked_booking_account`), locks `Workspace`, locks `StaffInvitation`.
    - Re-checks `invitation.canonical_email == account.canonical_email` (`404`).
    - If `invitation.status != "pending"` or `now >= invitation.expires_at` -> `409 invalid_state_transition`.
    - Checks existing `Membership(workspace_id=ws.id, user_id=account.id)`:
      - If exists and `status == "active"` or `role == "owner"` -> `409 invalid_state_transition`.
      - If exists and `status == "revoked"` -> reactivates (`role=invitation.role`, `status="active"`, `revoked_at=None`, `updated_at=max(now, updated_at + 1µs)`).
      - Else -> creates `Membership(workspace=ws, user_id=account.id, role=invitation.role, status="active", created_at=now, updated_at=now)`.
    - Updates `invitation`: `status="accepted"`, `accepted_at=now`, `accepted_by_user_id=account.id`, `membership=member`, `encrypted_token=""`, `updated_at=max(...)`; if `delivery_state == "pending"`, sets `delivery_state="suppressed"`, `next_delivery_at=None`.
    - Records `WorkspaceAuditEntry(action="membership.accepted", actor_membership_id=member.pk)` and `integrations.Event(type="membership.accepted", actor_type="member", actor_id=member.pk)`.
- **Response `200`**: `AcceptedInvitation` (and `Idempotent-Replayed: true` on replay).

---

## 3. Outbound Webhook Events (`apps/integrations/domain/webhooks.py`)

All four event types are added to `ALLOWED_EVENT_TYPES` and emitted transactionally via `apps.integrations.application.events.record_event` with `version=1` and **strictly minimal non-PII `data` payloads** (zero email addresses, zero tokens):

1. **`membership.invited`**:
   ```json
   {
     "object": "staff_invitation",
     "id": "<invitation_id>",
     "role": "receptionist",
     "status": "pending",
     "expires_at": "2027-01-17T08:30:00Z",
     "updated_at": "2027-01-10T08:30:00Z"
   }
   ```
2. **`membership.invitation_revoked`**:
   ```json
   {
     "object": "staff_invitation",
     "id": "<invitation_id>",
     "role": "receptionist",
     "status": "revoked",
     "previous_status": "pending",
     "revoked_at": "2027-01-10T09:00:00Z",
     "updated_at": "2027-01-10T09:00:00Z"
   }
   ```
3. **`membership.accepted`**:
   ```json
   {
     "object": "membership",
     "id": "<membership_id>",
     "invitation_id": "<invitation_id>",
     "role": "receptionist",
     "status": "active",
     "updated_at": "2027-01-10T09:15:00Z"
   }
   ```
4. **`membership.revoked`**:
   ```json
   {
     "object": "membership",
     "id": "<membership_id>",
     "role": "receptionist",
     "status": "revoked",
     "previous_status": "active",
     "revoked_at": "2027-01-10T10:00:00Z",
     "updated_at": "2027-01-10T10:00:00Z"
   }
   ```

---

## 4. Rate Limits (`modora/settings.py`)

```python
WORKSPACE_STAFF_RATE_NAMESPACE = "modora:workspaces:staff:v1"
WORKSPACE_STAFF_LIMITS = {
    "accessible": (("account", 60, 60), ("source", 120, 60)),
    "list": (("account_workspace", 60, 60), ("source", 120, 60)),
    "invite": (("account_workspace", 10, 60), ("workspace", 30, 3600), ("source", 30, 60)),
    "revoke": (("account_workspace", 30, 60), ("source", 60, 60)),
    "accept": (("account", 10, 900), ("source", 20, 900)),
}
```
- `STAFF_INVITATION_LIFETIME_DAYS = 7`
- `STAFF_INVITATION_TOKEN_KEY = os.environ.get("STAFF_INVITATION_TOKEN_KEY", "")` (falls back to `REGISTRATION_CODE_KEY` in `bootstrap.py` when unset, matching existing local/CI/staging runtime configuration!).

---

## 5. Staging Nginx Proxy (`deploy/staging/nginx.conf`)

Extend the private staging Nginx config (behind `auth_basic "Modora staging";` with full `Authorization`/`X-Forwarded-*` header stripping and `X-Modora-Source $remote_addr`):
- Add `location = /v1/workspaces/accessible` (or include `workspaces/accessible` in regex)
- Add `memberships|staff_invitations` into the existing private `/v1/...` regex location block so `/v1/memberships`, `/v1/memberships/{id}`, `/v1/memberships/{id}/revoke`, `/v1/staff_invitations`, `/v1/staff_invitations/{id}/revoke`, and `/v1/staff_invitations/accept` are all proxied cleanly behind staging auth!
