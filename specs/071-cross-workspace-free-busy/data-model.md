# Data Model: Authorize Cross-Workspace Free/Busy Sharing (P13.02)

**Feature**: `071-cross-workspace-free-busy`  
**Spec**: [spec.md](spec.md)

## Entities

### 1. `booking.FreeBusyGrant` *(New)*

Represents a bilateral authorization allowing `target_workspace` to read strictly opaque busy UTC intervals for one active `provider_id` or `resource_id` owned by `source_workspace`.

Strict DDD: `provider_id` and `resource_id` are `UUIDField(null=True, blank=True)` (no cross-app ORM FK to `apps.catalog.models`), validated via `apps/catalog/application/providers.py:active_provider_exists` and `apps/catalog/application/resources.py:active_resource_exists`.

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)` | Immutable PK |
| `source_workspace` | `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="outgoing_free_busy_grants")` | Grantor workspace |
| `target_workspace` | `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="incoming_free_busy_grants")` | Grantee workspace (`!= source_workspace`) |
| `provider_id` | `UUIDField(null=True, blank=True)` | Set iff `subject_type == "provider"` |
| `resource_id` | `UUIDField(null=True, blank=True)` | Set iff `subject_type == "resource"` |
| `status` | `CharField(max_length=16, choices=Status.choices, default="pending")` | `pending`, `active`, `revoked` |
| `expires_at` | `DateTimeField(null=True, blank=True)` | Optional UTC expiry (max 365 days from creation) |
| `version` | `PositiveIntegerField(default=1)` | Optimistic-concurrency version (`ETag: "v<version>"`) |
| `accepted_at` | `DateTimeField(null=True, blank=True)` | UTC instant when `target_workspace` accepted |
| `revoked_at` | `DateTimeField(null=True, blank=True)` | UTC instant when either workspace revoked |
| `revoked_by_workspace_id` | `UUIDField(null=True, blank=True)` | Acting workspace UUID on revocation |
| `created_at` | `DateTimeField()` | UTC creation instant |
| `updated_at` | `DateTimeField()` | UTC last-updated instant (`>= created_at`) |

#### Database Constraints (`apps/booking/migrations/0013_free_busy_grant.py`)

- `CheckConstraint(condition=~Q(source_workspace=F("target_workspace")), name="booking_fbg_distinct_ws")`
- `CheckConstraint(condition=(Q(provider_id__isnull=False, resource_id__isnull=True) | Q(provider_id__isnull=True, resource_id__isnull=False)), name="booking_fbg_subject_xor")`
- `CheckConstraint(condition=Q(status__in=["pending", "active", "revoked"]), name="booking_fbg_valid_status")`
- `CheckConstraint(condition=Q(version__gte=1), name="booking_fbg_pos_version")`
- `CheckConstraint(condition=Q(updated_at__gte=F("created_at")), name="booking_fbg_valid_ts")`
- `UniqueConstraint(fields=["source_workspace", "target_workspace", "provider_id"], condition=Q(provider_id__isnull=False, status__in=["pending", "active"]), name="booking_fbg_uniq_open_prov")`
- `UniqueConstraint(fields=["source_workspace", "target_workspace", "resource_id"], condition=Q(resource_id__isnull=False, status__in=["pending", "active"]), name="booking_fbg_uniq_open_res")`

#### Database Indexes

- `Index(fields=["source_workspace", "created_at", "id"], name="booking_fbg_src_cur_idx")`
- `Index(fields=["target_workspace", "created_at", "id"], name="booking_fbg_tgt_cur_idx")`
- `Index(fields=["target_workspace", "status", "id"], name="booking_fbg_tgt_status_idx")`

---

### 2. `workspaces.WorkspaceAuditEntry` *(Constraint Extension)*

Add `"free_busy_grant.created"`, `"free_busy_grant.accepted"`, and `"free_busy_grant.revoked"` to `workspace_audit_valid_action` via `apps/workspaces/migrations/0020_free_busy_grant_audit.py`.

#### Allowed PII-Free Audit Metadata

```json
{
  "grant_id": "<uuid>",
  "source_workspace_id": "<uuid>",
  "target_workspace_id": "<uuid>",
  "subject_type": "provider | resource",
  "subject_id": "<uuid>",
  "status": "pending | active | revoked",
  "version": 1,
  "actor_type": "member | api_credential"
}
```

Forbidden keys: `name`, `display_name`, `description`, `email`, `phone`, `token`, `customer_id`, `appointment_id`.

---

## Deadlock-Free Global Lock Ordering

1. Acting `Workspace` (`select_for_update` via `authority.lock_actor_workspace` / `lock_workspace(workspace_id)` — **NEVER** lock the partner workspace's `Workspace` row!)
2. Acting `Membership` (`select_for_update` for session callers)
3. `IdempotencyRecord` (when `Idempotency-Key` is provided)
4. `FreeBusyGrant` (`FreeBusyGrant.objects.select_for_update().filter(pk=grant_id)`)

Because Grantor locks `source_workspace` and Grantee locks `target_workspace` (strictly disjoint `Workspace` rows), and both then lock the same `FreeBusyGrant` row, concurrent `accept` vs `revoke` across workspaces can **never** deadlock.

---

## O(1) Query Bound for `GET /v1/cross_workspace_free_busy`

1. Auth + entitlement check (`<= 2` queries)
2. Fetch `FreeBusyGrant` by `(pk=grant_id, target_workspace_id=workspace_id, status="active")` (`1` query)
3. Occupancy query (`1` query for resource via `Appointment.objects.filter(active_status_q, workspace_id=grant.source_workspace_id, resource_links__resource_id=grant.resource_id, occupied_start__lt=env_end, occupied_end__gt=env_start).values_list("occupied_start", "occupied_end")`, or `1`–`2` queries for provider via `shared_provider_context` + `Appointment.objects.filter(active_status_q, provider_id__in=shared_ids, occupied_start__lt=env_end, occupied_end__gt=env_start).values_list("occupied_start", "occupied_end")`).
4. In-memory `merge_half_open_intervals` -> 3-key opaque list. Total SQL queries strictly O(1), independent of number of appointments!
