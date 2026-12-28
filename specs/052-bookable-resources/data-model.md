# Data Model: Register Bookable Resources (P7.01)

**Feature**: `052-bookable-resources`  
**Owner Modules**: `apps/catalog` (`BookableResource`), `apps/workspaces` (`WorkspaceEntitlement`, `WorkspaceAuditEntry`), `apps/integrations` (webhook `ALLOWED_EVENT_TYPES`; zero schema change to `ApiCredential`)

## 1. New Entity in `apps/catalog/models.py`

### 1.1 `BookableResource` (Migration `apps/catalog/migrations/0009_bookable_resource.py`)

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)` | Opaque UUID |
| `workspace` | `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="bookable_resources")` | Owning tenant workspace |
| `location` | `ForeignKey("catalog.Location", on_delete=models.PROTECT, related_name="bookable_resources")` | Same-workspace `Location` where the exclusive asset operates (Invariant I3) |
| `name` | `JSONField()` | Bilingual object `{"ar": ..., "en": ...}` (at least 1 non-empty value, max 120 chars/locale, no newlines/control chars) |
| `code` | `CharField(max_length=32)` | Lowercase normalized `^[a-z0-9][a-z0-9_-]{0,31}$`, unique within `(workspace, location)` |
| `resource_type` | `CharField(max_length=24, choices=RESOURCE_TYPE_CHOICES)` | One of `"room"`, `"court"`, `"equipment"`, `"chair"`, `"bay"`, `"table"`, `"other"` |
| `description` | `JSONField(default=dict, blank=True)` | Optional bilingual object `{"ar": ..., "en": ...}` (max 500 chars/locale, newlines allowed) |
| `status` | `CharField(max_length=16, choices=STATUS_CHOICES, default="active")` | `"active"`, `"inactive"`, or `"archived"` |
| `branch_id` | `UUIDField(null=True, blank=True)` | Strict DDD UUID reference to `workspaces.Branch` (no cross-app FK; validated via `validate_active_org_scope`) |
| `department_id` | `UUIDField(null=True, blank=True)` | Strict DDD UUID reference to `workspaces.Department` (no cross-app FK; requires `branch_id`) |
| `version` | `PositiveIntegerField(default=1)` | Monotonic integer driving `ETag: "v<version>"` |
| `created_at` | `DateTimeField()` | UTC creation instant |
| `updated_at` | `DateTimeField()` | UTC monotonic update instant (`>= created_at`) |

**PostgreSQL Constraints:**
- `catalog_resource_unique_loc_code`: `UniqueConstraint(fields=["workspace", "location", "code"], name="catalog_resource_unique_loc_code")`
- `catalog_resource_valid_type`:
  ```python
  models.CheckConstraint(
      condition=models.Q(
          resource_type__in=["room", "court", "equipment", "chair", "bay", "table", "other"]
      ),
      name="catalog_resource_valid_type",
  )
  ```
- `catalog_resource_valid_status`:
  ```python
  models.CheckConstraint(
      condition=models.Q(status__in=["active", "inactive", "archived"]),
      name="catalog_resource_valid_status",
  )
  ```
- `catalog_resource_positive_version`: `CheckConstraint(condition=Q(version__gte=1), name="catalog_resource_positive_version")`
- `catalog_resource_valid_timestamps`: `CheckConstraint(condition=Q(updated_at__gte=F("created_at")), name="catalog_resource_valid_timestamps")`
- `catalog_resource_scope_hierarchy`: `CheckConstraint(condition=Q(department_id__isnull=True) | Q(branch_id__isnull=False), name="catalog_resource_scope_hierarchy")`

**PostgreSQL Indexes:**
- `catalog_res_ws_cursor_idx`: `Index(fields=["workspace", "created_at", "id"], name="catalog_res_ws_cursor_idx")`
- `catalog_res_ws_loc_status_idx`: `Index(fields=["workspace", "location", "status", "created_at", "id"], name="catalog_res_ws_loc_status_idx")`
- `catalog_res_ws_scope_idx`: `Index(fields=["workspace", "branch_id", "department_id"], name="catalog_res_ws_scope_idx")`
- `catalog_res_ws_type_status_idx`: `Index(fields=["workspace", "resource_type", "status"], name="catalog_res_ws_type_status_idx")`

---

## 2. Entity Updates in `apps/workspaces/models.py`

### 2.1 `WorkspaceEntitlement` (Migration `apps/workspaces/migrations/0009_resource_management_entitlement_and_audit.py`)

Expand `workspace_entitlement_valid_module_limit` check constraint to include `"resource_management"` as a boolean (unlimited, `unit_limit IS NULL`) module:

```python
models.CheckConstraint(
    condition=(
        models.Q(
            module_code__in=(
                "professional_profile",
                "appointment_booking",
                "resource_management",
            ),
            unit_limit__isnull=True,
        )
        | models.Q(
            module_code="service_catalog",
            unit_limit__isnull=False,
            unit_limit__gte=0,
            unit_limit__lte=2147483647,
        )
    ),
    name="workspace_entitlement_valid_module_limit",
)
```

### 2.2 `WorkspaceAuditEntry` (Same Migration `0009_resource_management_entitlement_and_audit.py`)

Expand `workspace_audit_valid_action` check constraint to include the 5 new P7.01 resource audit actions (all `<= 32` chars):
- `resource.created` (16 chars)
- `resource.updated` (16 chars)
- `resource.activated` (18 chars)
- `resource.deactivated` (20 chars)
- `resource.archived` (17 chars)

**Audit `changed_fields` shapes (strictly PII-free; excludes `name` and `description`):**
- `resource.created` / `resource.updated`:
  ```json
  {
    "resource_id": "<uuid>",
    "location_id": "<uuid>",
    "resource_type": "court",
    "code": "pitch-1",
    "status": "active",
    "branch_id": "<uuid|null>",
    "department_id": "<uuid|null>",
    "actor_type": "member"
  }
  ```
- `resource.activated` / `resource.deactivated` / `resource.archived`:
  ```json
  {
    "resource_id": "<uuid>",
    "location_id": "<uuid>",
    "resource_type": "court",
    "code": "pitch-1",
    "previous_status": "active",
    "status": "inactive",
    "branch_id": "<uuid|null>",
    "department_id": "<uuid|null>",
    "actor_type": "member"
  }
  ```
- `actor_membership_id`: stores `actor_membership.pk` for session member calls and `credential_id` for Bearer credential calls (matching P6.01/P6.02).

---

## 3. State Machine & Domain Invariants

### 3.1 `BookableResource` Lifecycle

```mermaid
stateDiagram-v2
    [*] --> active : POST /v1/resources
    active --> inactive : POST /v1/resources/{id}/deactivate
    inactive --> active : POST /v1/resources/{id}/activate (requires active location + active org scope)
    active --> archived : POST /v1/resources/{id}/archive
    inactive --> archived : POST /v1/resources/{id}/archive
    archived --> [*]
```

| Current Status | `PATCH` | `deactivate` | `activate` | `archive` |
| --- | --- | --- | --- | --- |
| `active` | Allowed (increments `version` if changed) | `active -> inactive` | `409 invalid_state_transition` | `active -> archived` |
| `inactive` | Allowed (increments `version` if changed) | `409 invalid_state_transition` | `inactive -> active` (if location & org scope active; else `409 invalid_state_transition`) | `inactive -> archived` |
| `archived` | `409 invalid_state_transition` | `409 invalid_state_transition` | `409 invalid_state_transition` | `409 invalid_state_transition` |

### 3.2 Location & Organizational Scope Coherence Matrix

Let `(loc_branch, loc_dept)` be the target `Location`'s `(branch_id, department_id)` and `(res_branch, res_dept)` be the resource's resulting `(branch_id, department_id)`:

| Location Scope `(loc_branch, loc_dept)` | Default when omitted on Create (or on Location move with omitted scope) | Allowed Explicit `(res_branch, res_dept)` |
| --- | --- | --- |
| `(None, None)` (unscoped location) | `(None, None)` | `(None, None)`, `(B, None)`, or `(B, D)` for any active `B` / active `D in B` in workspace |
| `(B1, None)` (branch-scoped location) | `(B1, None)` | `(B1, None)` or `(B1, D)` for any active `D in B1` in workspace. `(None, None)` or `(B2, *)` rejected (`400 validation_error`). |
| `(B1, D1)` (department-scoped location) | `(B1, D1)` | ONLY `(B1, D1)`. Any other value rejected (`400 validation_error`). |

**`PATCH` resolution rule**:
- **Same location (`location_id` omitted or unchanged)**: `next_branch = explicit_branch_id if "branch_id" in patch else current.branch_id` and `next_dept = explicit_department_id if "department_id" in patch else current.department_id`. Validate hierarchy (`next_dept is not None` requires `next_branch is not None`), `validate_active_org_scope`, and coherence with the location's `(loc_branch, loc_dept)`.
- **Location moved (`location_id` changed to a different active workspace location)**: if neither `"branch_id"` nor `"department_id"` is present in the patch, inherit the new location's `(loc_branch, loc_dept)`. If only `"department_id"` is present and `loc_branch is not None`, default `next_branch = loc_branch`. If only `"branch_id"` is present, default `next_dept = None`. Validate hierarchy, `validate_active_org_scope`, and coherence with the new location's `(loc_branch, loc_dept)`.

### 3.3 `ActorScope` Visibility Matrix (P6.02 Reuse)

Evaluated via `apps/workspaces/application/permissions.py`: `resolve_membership_scope`, `scope_location_filter(scope)` (matching `branch_id` and `department_id` directly on `BookableResource`), and `scope_allows_target(scope, branch_id=res.branch_id, department_id=res.department_id)`:

| Actor | `GET /v1/resources` | `GET /v1/resources/{id}` | Writes (`POST`/`PATCH`/transitions) |
| --- | --- | --- | --- |
| `owner` (active) | All workspace resources | Any workspace resource | Allowed (`resources:write`) |
| Unscoped `receptionist` / `provider` (`None, None`) | All workspace resources | Any workspace resource | Denied (`404 not_found`) |
| Branch-scoped staff (`B1, None`) | Resources with `branch_id == B1` | `branch_id == B1` -> `200`; else `404` | Denied (`404 not_found`) |
| Dept-scoped staff (`B1, D1`) | Resources with `branch_id == B1, department_id == D1` | Exact match -> `200`; else `404` | Denied (`404 not_found`) |
| Staff whose branch/dept is `archived` | Fail-closed `404 not_found` | Fail-closed `404 not_found` | Denied (`404 not_found`) |
| Bearer (`catalog:read`) | All workspace resources | Any workspace resource | `403 permission_denied` |
| Bearer (`catalog:write`) | `403 permission_denied` (needs `catalog:read`) | `403 permission_denied` | Allowed |

---

## 4. Deterministic Locking & Authority Ordering

1. **Authority before entitlement**: Authenticate session or Bearer token -> check workspace membership/RBAC or credential scope -> admit rate limit (session) -> check `require_module_access(workspace_id, RESOURCE_MANAGEMENT)`. Foreign or unauthenticated callers never observe `403 entitlement_required`.
2. **Write transaction lock order** (prevents deadlocks across concurrent requests):
   1. `PostgresLocks().set_timeout()` (`SET LOCAL lock_timeout`)
   2. Session: `locked_account_id(token)` + `owner_membership_for(account_id, workspace_id, WRITE_RESOURCES, lock=True)` (locks `Workspace` then `Membership`); Bearer: `lock_workspace(workspace_id)` + `require_active_credential(credential_id, workspace_id, "catalog:write", lock=True)` (locks `Workspace` then `ApiCredential`)
   3. `require_module_access(workspace_id, RESOURCE_MANAGEMENT)`
   4. Fetch/validate `Location(pk=location_id, workspace_id=workspace_id)`
   5. Update/Transition: `BookableResource.objects.select_for_update().filter(pk=resource_id, workspace_id=workspace_id).first()`
   6. Persist `BookableResource` (mapping `IntegrityError` on `catalog_resource_unique_loc_code` to `ResourceConflict` -> `409 conflict`)
   7. `record_resource_event(...)` + `record_resource_audit(...)` inside the same `transaction.atomic(durable=True)` block.

---

## 5. Cross-Module Read Contract for P7.02 (`apps/booking`)

In `apps/catalog/application/resources.py`, provide a frozen dataclass DTO and public read function so P7.02 never imports `apps/catalog/models.py`:

```python
@dataclass(frozen=True)
class BookableResourceInfo:
    id: UUID
    workspace_id: UUID
    location_id: UUID
    resource_type: str
    code: str
    name: dict[str, str]
    status: str
    branch_id: UUID | None
    department_id: UUID | None


def get_active_resources_for_booking(
    workspace_id: UUID,
    location_id: UUID,
    resource_ids: Sequence[UUID],
) -> tuple[BookableResourceInfo, ...]:
    """Return active BookableResourceInfo rows matching workspace_id, location_id, and resource_ids, ordered by id."""
```
