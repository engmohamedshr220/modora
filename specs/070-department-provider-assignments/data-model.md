# Data Model: Manage Departments and Provider Assignments (P13.01)

**Feature**: `070-department-provider-assignments`  
**Spec**: [spec.md](spec.md)

## Entities

### 1. `catalog.DepartmentProviderAssignment` *(New)*

Represents an explicit affiliation between a `catalog.Provider` and an organizational `(branch_id, department_id)` pair inside the same workspace. Strict DDD: `branch_id` and `department_id` are `UUIDField`s (no cross-app ORM FK to `apps.workspaces.models.Branch`/`Department`), validated via `apps/workspaces/application/permissions.py:validate_active_org_scope`.

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)` | Immutable PK |
| `workspace` | `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="department_provider_assignments")` | Tenant scope |
| `provider` | `ForeignKey("catalog.Provider", on_delete=models.PROTECT, related_name="department_assignments")` | Same-workspace provider |
| `branch_id` | `UUIDField()` | Active `workspaces.Branch.id` validated via application port |
| `department_id` | `UUIDField()` | Active `workspaces.Department.id` belonging to `branch_id` |
| `is_primary` | `BooleanField(default=False)` | At most one `True` per `(workspace, provider)` |
| `version` | `PositiveIntegerField(default=1)` | Monotonic optimistic-concurrency version (`ETag: W/"<version>"` or `"<version>"` matching `format_etag`) |
| `created_at` | `DateTimeField()` | UTC creation instant |
| `updated_at` | `DateTimeField()` | UTC last-updated instant (`>= created_at`) |

#### Database Constraints (`apps/catalog/migrations/0010_department_provider_assignment.py`)

- `UniqueConstraint(fields=["workspace", "provider", "department_id"], name="catalog_dept_prov_unique")`
- `UniqueConstraint(fields=["workspace", "provider"], condition=Q(is_primary=True), name="catalog_dept_prov_one_primary")`
- `CheckConstraint(condition=Q(version__gte=1), name="catalog_dept_prov_pos_version")`
- `CheckConstraint(condition=Q(updated_at__gte=F("created_at")), name="catalog_dept_prov_valid_ts")`

#### Database Indexes

- `Index(fields=["workspace", "created_at", "id"], name="catalog_dept_prov_ws_cur_idx")` — default cursor pagination
- `Index(fields=["workspace", "department_id", "created_at", "id"], name="catalog_dept_prov_dept_idx")` — department filtering & `ActorScope`
- `Index(fields=["workspace", "branch_id", "created_at", "id"], name="catalog_dept_prov_branch_idx")` — branch filtering & `ActorScope`
- `Index(fields=["workspace", "provider", "created_at", "id"], name="catalog_dept_prov_prov_idx")` — provider lookup & primary demotion

---

### 2. `workspaces.WorkspaceAuditEntry` *(Constraint Extension)*

Add `"assignment.changed"` to `workspace_audit_valid_action` check constraint via `apps/workspaces/migrations/0019_org_scheduling_audit.py` (and `apps/workspaces/domain/audit.py` + `apps/workspaces/models.py`).

#### Allowed PII-Free Audit `changed_fields` Metadata for `assignment.changed`

```json
{
  "assignment_id": "<uuid>",
  "provider_id": "<uuid>",
  "branch_id": "<uuid>",
  "department_id": "<uuid>",
  "action": "assigned | updated | unassigned",
  "is_primary": true,
  "version": 1,
  "actor_type": "member | api_credential"
}
```

Forbidden keys (rejected by `record_org_assignment_audit`): `name`, `display_name`, `description`, `email`, `phone`, `token`.

---

## Global Lock Ordering

All mutations on `DepartmentProviderAssignment` MUST acquire locks strictly in this deterministic order inside `transaction.atomic(durable=True)`:

1. `Workspace` (`select_for_update` via `owner_membership_for(..., lock=True)` or `lock_workspace(workspace_id)`)
2. `Membership` (`select_for_update` for session callers via `owner_membership_for(..., lock=True)`)
3. `IdempotencyRecord` (when `Idempotency-Key` is supplied, via `IdempotencyService().run_atomic(...)`)
4. `Provider` (`Provider.objects.select_for_update().filter(pk=provider_id, workspace_id=workspace_id)`) — **serializes all primary-department promotions for the same provider with zero deadlocks!**
5. `DepartmentProviderAssignment` (`select_for_update` on the target row and/or current primary row)

Because step 4 locks the parent `Provider` row BEFORE touching any `DepartmentProviderAssignment` rows, two concurrent requests promoting different departments for the same provider serialize cleanly on the `Provider` row and NEVER deadlock or violate `catalog_dept_prov_one_primary`.

---

## Query Bounds & Deduplication

- **`GET /v1/providers`** with `ActorScope` and/or `branch_id`/`department_id` filters:
  - Uses `Exists(DepartmentProviderAssignment.objects.filter(workspace_id=workspace_id, provider_id=OuterRef("pk"), ...))` OR `Exists(ProviderAssignment.objects.filter(workspace_id=workspace_id, provider_id=OuterRef("pk"), ...))` subqueries!
  - Why `Exists` instead of JOIN + `distinct()`? `Exists` guarantees **zero duplicate rows**, preserves exact index-backed `(created_at, id)` cursor pagination ordering, and executes in a **single SQL query** (O(1) query count regardless of number of providers or assignments).
- **`GET /v1/provider_assignments`** with `ActorScope` and/or `branch_id`/`department_id` filters:
  - Filters directly on `location__branch_id` / `location__department_id` (single query, zero N+1).
- **`GET /v1/department_provider_assignments`**:
  - Filters directly on `DepartmentProviderAssignment` indexed columns (`workspace_id`, `provider_id`, `branch_id`, `department_id`, `is_primary`) with `SignedCursorCodec("catalog.dept_assignments.cursor")`. Single SQL query (O(1)).
