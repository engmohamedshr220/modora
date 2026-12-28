# Data Model: Scope Roles by Branch and Department (P6.02)

**Feature**: `050-branch-department-scoping`  
**Owner Modules**: `apps/workspaces` (`Branch`, `Department`, `Membership`, `StaffInvitation`, `WorkspaceAuditEntry`), `apps/catalog` (`Location`), `apps/integrations` (`ApiCredential` scope mask)

## 1. Entity Changes in `apps/workspaces/models.py`

### 1.1 `Branch` (New Model)

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField(primary_key=True, default=uuid4, editable=False)` | Opaque UUID |
| `workspace` | `ForeignKey(Workspace, on_delete=PROTECT, related_name="branches")` | Owning tenant workspace |
| `name` | `JSONField()` | Bilingual object `{"ar": ..., "en": ...}` (at least 1 non-empty value, max 120 chars/locale) |
| `code` | `CharField(max_length=32)` | Lowercase normalized `^[a-z0-9][a-z0-9_-]{0,31}$` |
| `status` | `CharField(max_length=16, default="active")` | `"active"` or `"archived"` |
| `version` | `PositiveIntegerField(default=1)` | Monotonic integer driving `ETag: "v<version>"` |
| `created_at` | `DateTimeField()` | UTC creation instant |
| `updated_at` | `DateTimeField()` | UTC monotonic update instant (`>= created_at`) |

**PostgreSQL Constraints & Indexes:**
- `ws_branch_unique_code`: `UniqueConstraint(fields=["workspace", "code"])`
- `ws_branch_valid_status`: `CheckConstraint(condition=Q(status__in=["active", "archived"]))`
- `ws_branch_positive_version`: `CheckConstraint(condition=Q(version__gte=1))`
- `ws_branch_valid_timestamps`: `CheckConstraint(condition=Q(updated_at__gte=F("created_at")))`
- `ws_branch_ws_order_idx`: `Index(fields=["workspace", "created_at", "id"])`

---

### 1.2 `Department` (New Model)

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField(primary_key=True, default=uuid4, editable=False)` | Opaque UUID |
| `workspace` | `ForeignKey(Workspace, on_delete=PROTECT, related_name="departments")` | Owning tenant workspace |
| `branch` | `ForeignKey(Branch, on_delete=PROTECT, related_name="departments")` | Parent branch (must share `workspace_id` — Invariant I4) |
| `name` | `JSONField()` | Bilingual object `{"ar": ..., "en": ...}` (max 120 chars/locale) |
| `code` | `CharField(max_length=32)` | Lowercase normalized `^[a-z0-9][a-z0-9_-]{0,31}$`, unique within `(workspace, branch)` |
| `status` | `CharField(max_length=16, default="active")` | `"active"` or `"archived"` |
| `version` | `PositiveIntegerField(default=1)` | Monotonic integer driving `ETag: "v<version>"` |
| `created_at` | `DateTimeField()` | UTC creation instant |
| `updated_at` | `DateTimeField()` | UTC monotonic update instant (`>= created_at`) |

**PostgreSQL Constraints & Indexes:**
- `ws_dept_unique_code`: `UniqueConstraint(fields=["workspace", "branch", "code"])`
- `ws_dept_valid_status`: `CheckConstraint(condition=Q(status__in=["active", "archived"]))`
- `ws_dept_positive_version`: `CheckConstraint(condition=Q(version__gte=1))`
- `ws_dept_valid_timestamps`: `CheckConstraint(condition=Q(updated_at__gte=F("created_at")))`
- `ws_dept_ws_order_idx`: `Index(fields=["workspace", "created_at", "id"])`
- `ws_dept_branch_order_idx`: `Index(fields=["workspace", "branch", "created_at", "id"])`

---

### 1.3 `Membership` (Updated)

Additive nullable scope FKs (100% compatible with existing solo-workspace and P6.01 rows):

| New Field | Type | Notes |
| --- | --- | --- |
| `branch` | `ForeignKey(Branch, on_delete=PROTECT, null=True, blank=True, related_name="memberships")` | Null = workspace-wide |
| `department` | `ForeignKey(Department, on_delete=PROTECT, null=True, blank=True, related_name="memberships")` | Null = branch-wide (if `branch` set) or workspace-wide |

**New PostgreSQL Constraint & Index:**
- `ws_membership_scope_hierarchy`:
  ```python
  models.CheckConstraint(
      condition=(
          (models.Q(department__isnull=True) | models.Q(branch__isnull=False))
          & (~models.Q(role="owner") | models.Q(branch__isnull=True, department__isnull=True))
      ),
      name="ws_membership_scope_hierarchy",
  )
  ```
- `ws_membership_ws_scope_idx`: `Index(fields=["workspace", "branch", "department"])`

---

### 1.4 `StaffInvitation` (Updated)

Additive nullable scope FKs:

| New Field | Type | Notes |
| --- | --- | --- |
| `branch` | `ForeignKey(Branch, on_delete=PROTECT, null=True, blank=True, related_name="staff_invitations")` | Optional target branch copied to `Membership` on accept |
| `department` | `ForeignKey(Department, on_delete=PROTECT, null=True, blank=True, related_name="staff_invitations")` | Optional target department copied to `Membership` on accept |

**New PostgreSQL Constraint:**
- `staff_inv_scope_hierarchy`: `CheckConstraint(condition=Q(department__isnull=True) | Q(branch__isnull=False))`

---

### 1.5 `WorkspaceAuditEntry` (Updated Constraint)

Expand `workspace_audit_valid_action` check constraint to include the 7 new P6.02 audit actions (all `<= 32` chars):
- Existing: `workspace.created`, `workspace.settings_updated`, `workspace.support_inspected`, `membership.invited`, `membership.invitation_revoked`, `membership.accepted`, `membership.revoked`
- **New**:
  - `branch.created`
  - `branch.updated`
  - `branch.archived`
  - `department.created`
  - `department.updated`
  - `department.archived`
  - `membership.scope_updated`

**Audit `changed_fields` shapes (strictly PII-free):**
- `branch.created` / `branch.updated` / `branch.archived`: `{"branch_id": "<uuid>", "code": "<code>", "status": "<status>", "actor_type": "member"|"api_credential"}`
- `department.created` / `department.updated` / `department.archived`: `{"department_id": "<uuid>", "branch_id": "<uuid>", "code": "<code>", "status": "<status>", "actor_type": "member"|"api_credential"}`
- `membership.scope_updated`: `{"membership_id": "<uuid>", "role": "<role>", "previous_branch_id": "<uuid|null>", "previous_department_id": "<uuid|null>", "branch_id": "<uuid|null>", "department_id": "<uuid|null>", "actor_type": "member"|"api_credential"}`
- `actor_membership_id`: stores `actor_membership.pk` for session member calls and `credential_id` for Bearer credential calls.

---

## 2. Entity Changes in `apps/catalog/models.py`

### 2.1 `Location` (Updated — Strict DDD Cross-Module Link)

Matches `catalog.Provider.membership_id` (no cross-app ForeignKey; validated strictly via `apps.workspaces.application.permissions.validate_active_org_scope`):

| New Field | Type | Notes |
| --- | --- | --- |
| `branch_id` | `UUIDField(null=True, blank=True)` | Optional `workspaces.Branch` UUID |
| `department_id` | `UUIDField(null=True, blank=True)` | Optional `workspaces.Department` UUID (requires `branch_id`) |

**New PostgreSQL Constraint & Index:**
- `catalog_location_scope_hierarchy`: `CheckConstraint(condition=Q(department_id__isnull=True) | Q(branch_id__isnull=False))`
- `catalog_loc_ws_scope_idx`: `Index(fields=["workspace", "branch_id", "department_id"])`

---

## 3. Entity Changes in `apps/integrations/models.py`

- Update `ApiCredential` `api_cred_valid_scopes` check constraint from `scope_mask__lte=4095` to `scope_mask__lte=16383` (fits safely inside `PositiveSmallIntegerField`, max `32767`) to support:
  - `branches:read` = `4096`
  - `branches:write` = `8192`

---

## 4. Migrations Plan

1. `apps/workspaces/migrations/0008_branches_departments_and_scopes.py` (depends on `("workspaces", "0007_staff_invitations_and_audit")`):
   - Create `Branch` and `Department` with all constraints and indexes.
   - Add nullable `branch` and `department` FKs + constraints/index to `Membership` and `StaffInvitation`.
   - Replace `workspace_audit_valid_action` constraint on `WorkspaceAuditEntry`.
2. `apps/catalog/migrations/0007_location_branch_department.py` (depends on `("catalog", "0006_schedule_exceptions")`):
   - Add nullable `branch_id` and `department_id` UUIDFields + `catalog_location_scope_hierarchy` constraint + `catalog_loc_ws_scope_idx` index to `Location`.
3. `apps/integrations/migrations/0013_branch_credential_scopes.py` (depends on `("integrations", "0012_membership_credential_scopes")`):
   - Replace `api_cred_valid_scopes` constraint on `ApiCredential` (`1..16383`).

---

## 5. State Machines & Scope Evaluation

### 5.1 `Branch` / `Department` Lifecycle

```mermaid
stateDiagram-v2
    [*] --> active : create
    active --> active : update (name / code with If-Match)
    active --> archived : archive (branch requires 0 active departments)
    archived --> [*]
```

### 5.2 Deterministic Lock Ordering (Zero Deadlocks)

1. `auth_user` (session writes via `locked_account_id`)
2. `integrations_idempotencyrecord` (via `IdempotencyService.run_atomic`)
3. `workspaces_workspace` (`select_for_update()`)
4. `workspaces_membership` (actor membership, then target membership if different)
5. `workspaces_branch` -> `workspaces_department` (always parent branch before child department)
6. Domain resource (`catalog_location`, `booking_appointment`, `workspaces_staffinvitation`)
7. Child inserts (`WorkspaceAuditEntry`, `integrations.Event`, `integrations.WebhookDelivery`)

### 5.3 Effective Scope Matrix (`scope_allows_target`)

| Actor Scope | Target `(branch_id=None, dept_id=None)` | Target `(branch_id=B1, dept_id=None)` | Target `(branch_id=B1, dept_id=D1)` | Target `(branch_id=B1, dept_id=D2)` | Target `(branch_id=B2, dept_id=D3)` |
| --- | --- | --- | --- | --- | --- |
| Owner / Unscoped Staff / API Credential | Allow | Allow | Allow | Allow | Allow |
| Staff scoped to `B1` (`dept=None`) | Deny (`404`) | Allow | Allow | Allow | Deny (`404`) |
| Staff scoped to `B1` / `D1` | Deny (`404`) | Deny (`404`) | Allow | Deny (`404`) | Deny (`404`) |
| Staff whose assigned `B1` or `D1` is `archived` | Deny (`404`) | Deny (`404`) | Deny (`404`) | Deny (`404`) | Deny (`404`) |
