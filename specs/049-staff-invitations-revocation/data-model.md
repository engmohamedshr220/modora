# Data Model: Invite and Revoke Staff (P6.01)

**Feature**: `049-staff-invitations-revocation`  
**Owner Module**: `apps/workspaces` (plus additive scope bitmask & webhook event catalog updates in `apps/integrations`)

## 1. Entity Changes in `apps/workspaces/models.py`

### 1.1 `Membership` (Updated)

Adds `revoked_at` and database check constraints for role/status validity plus a composite workspace pagination index.

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField(primary_key=True, default=uuid4, editable=False)` | Existing |
| `workspace` | `ForeignKey(Workspace, on_delete=PROTECT)` | Existing |
| `user` | `ForeignKey("identity.PlatformAccount", on_delete=PROTECT)` | Existing |
| `role` | `CharField(max_length=32)` | Existing; valid values in P6.01: `owner`, `receptionist`, `provider` (note: do NOT add a strict DB check constraint breaking legacy P1 test fixtures that insert synthetic `"member"`/`"unknown"` rows directly via ORM; enforce invitable roles in domain/service and `StaffInvitation` constraints!) |
| `status` | `CharField(max_length=32)` | Existing; active values: `active`, `revoked` (likewise keep existing `Membership.status` compatible with legacy P1 negative tests in `test_membership_permissions.py` that directly `.update(status="inactive" / "unknown")`) |
| `revoked_at` | `DateTimeField(null=True, blank=True)` | **New.** Null when `active`; non-null UTC timestamp when revoked via service. |
| `created_at` | `DateTimeField(default=timezone.now)` | Existing |
| `updated_at` | `DateTimeField(default=timezone.now)` | Existing |

**Constraints (preserved + new):**
- Existing `membership_unique_user`: `UniqueConstraint(fields=["workspace", "user"])`
- Existing `membership_unique_owner`: `UniqueConstraint(fields=["workspace"], condition=Q(role="owner"))`
- **New index `ws_membership_ws_order_idx`**: `Index(fields=["workspace", "created_at", "id"])` (supports cursor-paginated `GET /v1/memberships` and `status` filtering without table scans)
- **New index `ws_membership_user_active_idx`**: `Index(fields=["user", "status", "created_at", "id"])` (supports cursor-paginated `GET /v1/workspaces/accessible`)

> **Compatibility Note**: `apps/workspaces/tests/test_membership_permissions.py` explicitly runs `Membership.objects.create(..., role="member", status="active")` and `Membership.objects.filter(...).update(role="unknown", status="inactive")` to verify fail-closed authorization against unexpected DB states. Leaving `Membership.role` / `Membership.status` free of a restrictive CheckConstraint while enforcing strict validation in `domain/staff.py` and `StaffInvitation` constraints preserves 100% backward compatibility with P1.06 tests!

---

### 1.2 `StaffInvitation` (New Model)

Represents one workspace-scoped, single-use staff invitation and its transactional email delivery outbox state.

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField(primary_key=True, default=uuid4, editable=False)` | Public UUID identifier |
| `workspace` | `ForeignKey(Workspace, on_delete=PROTECT, related_name="staff_invitations")` | Owning tenant workspace |
| `email` | `EmailField(max_length=254)` | Normalized recipient email (preserved display case for local part, ASCII IDNA lowercase domain) |
| `canonical_email` | `CharField(max_length=254)` | Lowercase canonical email matching `PlatformAccount.canonical_email` |
| `role` | `CharField(max_length=32)` | `"receptionist"` or `"provider"` (never `"owner"`) |
| `locale` | `CharField(max_length=2)` | `"en"` or `"ar"` |
| `status` | `CharField(max_length=16)` | `"pending"`, `"accepted"`, `"revoked"`, `"expired"` |
| `token_digest` | `CharField(max_length=64, unique=True, editable=False)` | SHA-256 hex digest of single-use token `msi_<43 chars>` |
| `encrypted_token` | `TextField(blank=True, default="")` | Fernet-encrypted JSON `[invitation_id, canonical_email, token]`. Populated ONLY while `status="pending"` and `delivery_state in ("pending", "sending")`; cleared to `""` on sent/exhausted/suppressed/accepted/revoked/expired. |
| `invited_by_actor_type` | `CharField(max_length=32)` | `"member"` or `"api_credential"` |
| `invited_by_actor_id` | `UUIDField()` | Acting owner membership UUID or API credential UUID |
| `accepted_by_user` | `ForeignKey("identity.PlatformAccount", on_delete=PROTECT, null=True, blank=True, related_name="+")` | Set when `status="accepted"` |
| `membership` | `ForeignKey(Membership, on_delete=PROTECT, null=True, blank=True, related_name="source_invitations")` | Resulting active membership when `status="accepted"` |
| `expires_at` | `DateTimeField()` | Strictly `> created_at` (`created_at + 7 days` default) |
| `accepted_at` | `DateTimeField(null=True, blank=True)` | Non-null iff `status="accepted"` |
| `revoked_at` | `DateTimeField(null=True, blank=True)` | Non-null iff `status="revoked"` |
| `delivery_state` | `CharField(max_length=16, default="pending")` | `"pending"`, `"sending"`, `"sent"`, `"exhausted"`, `"suppressed"` |
| `delivery_attempt_count` | `PositiveSmallIntegerField(default=0)` | `0 <= count <= 5` |
| `next_delivery_at` | `DateTimeField(null=True, blank=True)` | Non-null iff `delivery_state="pending"` |
| `last_delivery_attempt_at` | `DateTimeField(null=True, blank=True)` | Last claim/attempt timestamp |
| `sent_at` | `DateTimeField(null=True, blank=True)` | Non-null iff `delivery_state="sent"` |
| `last_delivery_error_code` | `CharField(max_length=64, null=True, blank=True)` | Safe code (`"smtp_unavailable"`, `"mail_disabled"`, `"token_unavailable"`); never raw traceback |
| `created_at` | `DateTimeField()` | UTC creation instant |
| `updated_at` | `DateTimeField()` | UTC monotonic update instant (`>= created_at`) |

**PostgreSQL Constraints on `StaffInvitation`:**
1. `staff_inv_valid_role`: `CheckConstraint(condition=Q(role__in=["receptionist", "provider"]))`
2. `staff_inv_valid_locale`: `CheckConstraint(condition=Q(locale__in=["ar", "en"]))`
3. `staff_inv_valid_status`: `CheckConstraint(condition=Q(status__in=["pending", "accepted", "revoked", "expired"]))`
4. `staff_inv_valid_actor_type`: `CheckConstraint(condition=Q(invited_by_actor_type__in=["member", "api_credential"]))`
5. `staff_inv_expiry_after_create`: `CheckConstraint(condition=Q(expires_at__gt=F("created_at")))`
6. `staff_inv_updated_order`: `CheckConstraint(condition=Q(updated_at__gte=F("created_at")))`
7. `staff_inv_status_shape`:
   - `Q(status="pending", accepted_at__isnull=True, revoked_at__isnull=True, accepted_by_user__isnull=True, membership__isnull=True)`
   - `| Q(status="accepted", accepted_at__isnull=False, revoked_at__isnull=True, accepted_by_user__isnull=False, membership__isnull=False, encrypted_token="")`
   - `| Q(status="revoked", revoked_at__isnull=False, accepted_at__isnull=True, encrypted_token="")`
   - `| Q(status="expired", accepted_at__isnull=True, revoked_at__isnull=True, encrypted_token="")`
8. `staff_inv_delivery_state`: `CheckConstraint(condition=Q(delivery_state__in=["pending", "sending", "sent", "exhausted", "suppressed"]))`
9. `staff_inv_attempt_bound`: `CheckConstraint(condition=Q(delivery_attempt_count__lte=5))`
10. `staff_inv_delivery_shape`:
    - `Q(delivery_state="pending", next_delivery_at__isnull=False, sent_at__isnull=True)`
    - `| Q(delivery_state="sending", last_delivery_attempt_at__isnull=False, sent_at__isnull=True)`
    - `| Q(delivery_state="sent", sent_at__isnull=False, next_delivery_at__isnull=True, encrypted_token="")`
    - `| Q(delivery_state="exhausted", next_delivery_at__isnull=True, sent_at__isnull=True, encrypted_token="")`
    - `| Q(delivery_state="suppressed", next_delivery_at__isnull=True, sent_at__isnull=True, encrypted_token="")`
11. `staff_inv_unique_pending_email`: `UniqueConstraint(fields=["workspace", "canonical_email"], condition=Q(status="pending"))`

**Indexes on `StaffInvitation`:**
1. `ws_staff_inv_ws_order_idx`: `Index(fields=["workspace", "created_at", "id"])` (cursor-paginated list per workspace)
2. `ws_staff_inv_due_idx`: `Index(fields=["delivery_state", "next_delivery_at", "id"])` (bounded periodic delivery sweep)
3. `ws_staff_inv_stale_idx`: `Index(fields=["delivery_state", "last_delivery_attempt_at", "id"])` (stale-sending recovery)

---

### 1.3 `WorkspaceAuditEntry` (Updated Constraint)

Expand `workspace_audit_valid_action` check constraint to allow the four new staff audit actions (all <= 32 chars):
- `"workspace.created"`
- `"workspace.settings_updated"`
- `"workspace.support_inspected"`
- `"membership.invited"`
- `"membership.invitation_revoked"`
- `"membership.accepted"`
- `"membership.revoked"`

**Audit `changed_fields` shapes (strictly PII-free and secret-free):**
- `actor_membership_id` column: stores `actor_membership.pk` when triggered by a workspace member session (`membership.invited`, `membership.invitation_revoked`, `membership.revoked`), `accepted_membership.pk` on `membership.accepted`, and `credential_id` when triggered by a Bearer `api_credential` (distinguished by `changed_fields["actor_type"] = "api_credential"`).
- `membership.invited`: `{"invitation_id": "<uuid>", "role": "<role>", "actor_type": "member"|"api_credential"}`
- `membership.invitation_revoked`: `{"invitation_id": "<uuid>", "role": "<role>", "actor_type": "member"|"api_credential"}`
- `membership.accepted`: `{"invitation_id": "<uuid>", "membership_id": "<uuid>", "role": "<role>"}`
- `membership.revoked`: `{"membership_id": "<uuid>", "role": "<role>", "previous_status": "active", "status": "revoked", "actor_type": "member"|"api_credential"}`

---

### 1.4 `apps/integrations/models.py` (`ApiCredential` Scope Constraint Update)

Update `api_cred_valid_scopes` check constraint on `ApiCredential` from `scope_mask__lte=1023` to `scope_mask__lte=4095` to support:
- `memberships:read` = `1024`
- `memberships:write` = `2048`

---

## 2. Migrations Plan

1. `apps/workspaces/migrations/0007_staff_invitations_and_audit.py` (depends on `("workspaces", "0006_waitlist_and_support_audit")` and `("identity", "0001_initial")`):
   - Add `Membership.revoked_at` (`DateTimeField(null=True, blank=True)` — additive, zero-downtime safe).
   - Add indexes `ws_membership_ws_order_idx` and `ws_membership_user_active_idx`.
   - Create `StaffInvitation` with all constraints and indexes.
   - Replace `workspace_audit_valid_action` constraint on `WorkspaceAuditEntry` to include the 4 new staff audit actions.
2. `apps/integrations/migrations/0012_membership_credential_scopes.py` (depends on `("integrations", "0011_public_booking_idempotency")`):
   - Replace `api_cred_valid_scopes` constraint on `ApiCredential` with `scope_mask__gte=1, scope_mask__lte=4095`.

---

## 3. State Machines

### 3.1 `StaffInvitation` State Machine

```mermaid
stateDiagram-v2
    [*] --> pending : invite (owner / memberships:write)
    pending --> accepted : accept (matching verified account, now < expires_at)
    pending --> revoked : revoke (owner / memberships:write, now < expires_at)
    pending --> expired : expires_at <= now (derived on read; materialized on re-invite)
    accepted --> [*]
    revoked --> [*]
    expired --> [*]
```

- Effective read status: if `row.status == "pending"` and `now >= row.expires_at`, API responses report `"status": "expired"`.
- Accepting or revoking a `pending` row whose `expires_at <= now` fails with `409 invalid_state_transition` (or `404 not_found` on wrong-email acceptance).

### 3.2 `Membership` State Machine

```mermaid
stateDiagram-v2
    [*] --> active : workspace provisioned (owner) or invitation accepted (receptionist/provider)
    active --> revoked : revoke (non-owner only; owner protected)
    revoked --> active : new invitation accepted (same user, new role)
```

---

## 4. Deterministic Lock Ordering (Deadlock Prevention)

To guarantee zero deadlocks across concurrent sessions, appointments, credentials, invitations, and revocations:

1. **Identity Credential Lock (session writes only)**: `auth_user` (`locked_account_id` / `locked_booking_account`)
2. **Idempotency Record Lock**: `integrations_idempotencyrecord` (acquired by `IdempotencyService.run_atomic`)
3. **Workspace Row Lock**: `workspaces_workspace` (`select_for_update()`)
4. **Actor Membership Lock (session writes)**: `workspaces_membership` (`select_for_update(of=("self",))`)
5. **Target Resource Lock**: `workspaces_membership` (target staff row) or `workspaces_staffinvitation` (`select_for_update()`)
6. **Child Inserts**: `WorkspaceAuditEntry`, `integrations.Event`, `integrations.WebhookDelivery`

This matches the existing `auth_user -> Workspace -> Membership -> domain row` lock order used in `SettingsService`, `BookingAuthority`, `Catalog`, and `Customers`, guaranteeing linearizable serialization between:
- Owner revoking a receptionist (`Workspace -> Membership(target)`)
- Receptionist mutating an appointment (`auth_user -> Workspace -> Membership(actor) -> Provider/Appointment`)
- Owner revoking a pending invitation vs. Invitee accepting it (`Workspace -> StaffInvitation -> Membership`)
