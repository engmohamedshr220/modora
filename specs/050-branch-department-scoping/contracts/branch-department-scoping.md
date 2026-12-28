# HTTP & Event Contracts: Scope Roles by Branch and Department (P6.02)

**Feature**: `050-branch-department-scoping`  
**OpenAPI Version**: `3.1.0`  
**OpenAPI Delta**: `+6` paths (`83 -> 89`), `+11` operations (`107 -> 118`)

All responses include `Modora-Request-Id` and `Cache-Control: no-store`. All errors use RFC 9457 `application/problem+json` with bilingual `title`/`detail` per `Accept-Language` (`en`, `ar`).

---

## 1. New & Extended Schemas

### `Branch` (New)
```json
{
  "id": "1a2b0000-0000-4000-8000-000000000001",
  "workspace_id": "a7d40000-0000-4000-8000-000000000001",
  "name": {"en": "Cairo Branch", "ar": "فرع القاهرة"},
  "code": "cairo",
  "status": "active",
  "version": 1,
  "created_at": "2027-01-10T08:30:00Z",
  "updated_at": "2027-01-10T08:30:00Z"
}
```
- `ETag` format: `"v<version>"` (e.g., `"v1"`), matching `Location` / `Service` / `Provider`.

### `Department` (New)
```json
{
  "id": "3c4d0000-0000-4000-8000-000000000002",
  "workspace_id": "a7d40000-0000-4000-8000-000000000001",
  "branch_id": "1a2b0000-0000-4000-8000-000000000001",
  "name": {"en": "Dental", "ar": "الأسنان"},
  "code": "dental",
  "status": "active",
  "version": 1,
  "created_at": "2027-01-10T08:35:00Z",
  "updated_at": "2027-01-10T08:35:00Z"
}
```
- `ETag` format: `"v<version>"`.

### Extended Existing Schemas (Additive, Backward-Compatible)
- **`Membership`**: adds `"branch_id": "<uuid|null>"`, `"department_id": "<uuid|null>"`.
- **`StaffInvitation`**: adds `"branch_id": "<uuid|null>"`, `"department_id": "<uuid|null>"`.
- **`StaffInvitationCreate`**: adds optional `"branch_id": "<uuid|null>"`, `"department_id": "<uuid|null>"`.
- **`AccessibleWorkspaceItem.membership`**: adds `"branch_id": "<uuid|null>"`, `"department_id": "<uuid|null>"`.
- **`Location` / `LocationCreate` / `LocationPatch`**: adds optional `"branch_id": "<uuid|null>"`, `"department_id": "<uuid|null>"`.
- **`MembershipScopePatch` (New)**:
  ```json
  {
    "branch_id": "1a2b0000-0000-4000-8000-000000000001",
    "department_id": "3c4d0000-0000-4000-8000-000000000002"
  }
  ```
  - Both keys optional (at least one required).
  - Setting `branch_id: null` with `department_id` omitted automatically requires `department_id` to be `null` (or if the membership currently has a `department_id`, requires `"department_id": null` explicitly or rejects with `400 validation_error` on `"department_id"` so callers never leave a dangling department!). Explicit rule: validate the *resulting* `(next_branch_id, next_department_id)` pair: if `next_department_id is not None` and `next_branch_id is None`, reject with `400 validation_error` (`("department_id", "invalid")`).

---

## 2. New Endpoints & Operations

### 2.1 `GET /v1/branches` (`listBranches`)
- **Auth**: Session (`Modora-Workspace`, `branches:read` — `owner`, `receptionist`, `provider`) OR Bearer (`branches:read`).
- **Scope filtering**: Owners, workspace-wide staff, and Bearer credentials see all workspace branches. Staff scoped to `branch_id=B1` see ONLY branch `B1`.
- **Query Params**: `status` (`active` | `archived`, optional), `limit` (1–100, default 25), `cursor` (`SignedCursorCodec("workspaces.branches.cursor.v1")`).
- **Order**: `(created_at ASC, id ASC)`.
- **Response `200`**: `{"next": "<url|null>", "previous": "<url|null>", "results": [Branch]}`.

### 2.2 `POST /v1/branches` (`createBranch`)
- **Auth**: Session (`Modora-Workspace`, CSRF, `branches:write` — `owner` only) OR Bearer (`branches:write`).
- **Headers**: `Idempotency-Key` (**required**).
- **Body** (max 2048 bytes, strict keys `{"name", "code"}`):
  ```json
  {"name": {"en": "Cairo Branch", "ar": "فرع القاهرة"}, "code": "cairo"}
  ```
- **Idempotency Scope**: `operation="workspaces.branches.create"`, route `"/v1/branches"`.
- **Behavior**: Normalizes `name` and lowercase `code`. Rejects duplicate `code` in workspace with `409 conflict`. Records `WorkspaceAuditEntry(action="branch.created")` and `branch.created` event atomically.
- **Response `201`**: `Branch` + `ETag` (and `Idempotent-Replayed: true` on replay).

### 2.3 `GET /v1/branches/{id}` (`getBranch`)
- **Auth**: Same as `GET /v1/branches`. Out-of-scope or cross-tenant ID -> `404 not_found`.
- **Response `200`**: `Branch` + `ETag`.

### 2.4 `PATCH /v1/branches/{id}` (`updateBranch`)
- **Auth**: Session (`Modora-Workspace`, CSRF, `branches:write`) OR Bearer (`branches:write`).
- **Headers**: `If-Match` (**required** -> `428 precondition_required` if missing, `412 precondition_failed` if stale), `Idempotency-Key` (optional).
- **Body** (max 2048 bytes, non-empty subset of `{"name", "code"}`): updates `name` and/or `code` on an `active` branch (`archived` -> `409 invalid_state_transition`; duplicate `code` -> `409 conflict`), increments `version`, records `branch.updated` audit + event.
- **Response `200`**: `Branch` + updated `ETag`.

### 2.5 `POST /v1/branches/{id}/archive` (`archiveBranch`)
- **Auth**: Session (`Modora-Workspace`, CSRF, `branches:write`) OR Bearer (`branches:write`).
- **Headers**: `Idempotency-Key` (**required**), `If-Match` (optional -> `412` if stale).
- **Body**: `{}` (max 2048 bytes).
- **Behavior**: Locks `Workspace` and `Branch`. If already `archived` -> `409 invalid_state_transition`. If any `Department(workspace_id=ws, branch_id=branch.id, status="active")` exists -> `409 conflict`. Sets `status="archived"`, increments `version`, records `branch.archived` audit + event.
- **Response `200`**: `Branch` + updated `ETag`.

### 2.6 `GET /v1/departments` (`listDepartments`)
- **Auth**: Session (`Modora-Workspace`, `departments:read` — `owner`, `receptionist`, `provider`) OR Bearer (`branches:read`).
- **Scope filtering**: Owners, workspace-wide staff, and Bearer credentials see all workspace departments. Branch-scoped staff (`B1`, `dept=None`) see ONLY departments in `B1`. Department-scoped staff (`B1`, `D1`) see ONLY department `D1`.
- **Query Params**: `branch_id` (UUID, optional), `status` (`active` | `archived`, optional), `limit` (1–100, default 25), `cursor` (`SignedCursorCodec("workspaces.departments.cursor.v1")`).
- **Response `200`**: `{"next": "<url|null>", "previous": "<url|null>", "results": [Department]}`.

### 2.7 `POST /v1/departments` (`createDepartment`)
- **Auth**: Session (`Modora-Workspace`, CSRF, `departments:write` — `owner` only) OR Bearer (`branches:write`).
- **Headers**: `Idempotency-Key` (**required**).
- **Body** (max 2048 bytes, strict keys `{"branch_id", "name", "code"}`):
  ```json
  {"branch_id": "1a2b0000-0000-4000-8000-000000000001", "name": {"en": "Dental", "ar": "الأسنان"}, "code": "dental"}
  ```
- **Behavior**: Validates `branch_id` belongs to workspace and is `active` (`400 validation_error`, field `"branch_id"` otherwise). Rejects duplicate `(workspace, branch, code)` with `409 conflict`. Records `department.created` audit + event.
- **Response `201`**: `Department` + `ETag`.

### 2.8 `GET /v1/departments/{id}` (`getDepartment`)
- **Auth**: Same as `GET /v1/departments`. Out-of-scope or cross-tenant ID -> `404 not_found`.
- **Response `200`**: `Department` + `ETag`.

### 2.9 `PATCH /v1/departments/{id}` (`updateDepartment`)
- **Auth**: Session (`Modora-Workspace`, CSRF, `departments:write`) OR Bearer (`branches:write`).
- **Headers**: `If-Match` (**required** -> `428`/`412`), `Idempotency-Key` (optional).
- **Body** (max 2048 bytes, non-empty subset of `{"name", "code"}`; `branch_id` is immutable): updates active department (`archived` -> `409 invalid_state_transition`; duplicate code in branch -> `409 conflict`), increments `version`, records `department.updated` audit + event.
- **Response `200`**: `Department` + updated `ETag`.

### 2.10 `POST /v1/departments/{id}/archive` (`archiveDepartment`)
- **Auth**: Session (`Modora-Workspace`, CSRF, `departments:write`) OR Bearer (`branches:write`).
- **Headers**: `Idempotency-Key` (**required**), `If-Match` (optional -> `412` if stale).
- **Body**: `{}` (max 2048 bytes).
- **Behavior**: Locks `Workspace`, `Branch`, and `Department`. Already `archived` -> `409 invalid_state_transition`. Sets `status="archived"`, increments `version`, records `department.archived` audit + event.
- **Response `200`**: `Department` + updated `ETag`.

### 2.11 `PATCH /v1/memberships/{id}` (`updateMembershipScope`)
- **Auth**: Session (`Modora-Workspace`, CSRF, `memberships:write`) OR Bearer (`memberships:write`).
- **Headers**: `If-Match` (**required** -> `428 precondition_required` if missing, `412 precondition_failed` if stale), `Idempotency-Key` (optional).
- **Body** (max 2048 bytes, non-empty subset of `{"branch_id", "department_id"}`):
  - `branch_id`: UUID string or `null`
  - `department_id`: UUID string or `null`
- **Behavior**:
  - Locks `Workspace`, actor membership (for session), and target `Membership`.
  - Missing or cross-tenant `id` -> `404 not_found`.
  - Target `role == "owner"` OR `target.user_id == workspace.owner_id` OR `target.status != "active"` -> `409 invalid_state_transition`.
  - Verifies exact `If-Match` against `membership_etag(target.pk, target.updated_at)` (`412 precondition_failed` if stale).
  - Resolves resulting `(next_branch_id, next_department_id)` and validates via `validate_active_org_scope` (`400 validation_error` if invalid, mismatched, archived, or cross-tenant).
  - If changed, updates `branch_id`, `department_id`, bumps `updated_at = max(now, updated_at + 1µs)`, records `WorkspaceAuditEntry(action="membership.scope_updated")` and `membership.scope_updated` event atomically.
- **Response `200`**: `Membership` + updated `ETag` (and `Idempotent-Replayed: true` on replay).

---

## 3. Outbound Webhook Events (`apps/integrations/domain/webhooks.py`)

All 7 new event types are registered in `ALLOWED_EVENT_TYPES` and emitted transactionally with `version=1` and strictly minimal PII-free `data`:

1. **`branch.created` / `branch.updated` / `branch.archived`**:
   ```json
   {
     "object": "branch",
     "id": "<branch_id>",
     "code": "cairo",
     "status": "active",
     "version": 1,
     "updated_at": "2027-01-10T08:30:00Z"
   }
   ```
2. **`department.created` / `department.updated` / `department.archived`**:
   ```json
   {
     "object": "department",
     "id": "<department_id>",
     "branch_id": "<branch_id>",
     "code": "dental",
     "status": "active",
     "version": 1,
     "updated_at": "2027-01-10T08:35:00Z"
   }
   ```
3. **`membership.scope_updated`**:
   ```json
   {
     "object": "membership",
     "id": "<membership_id>",
     "role": "receptionist",
     "previous_branch_id": null,
     "previous_department_id": null,
     "branch_id": "<branch_id>",
     "department_id": "<department_id>",
     "updated_at": "2027-01-10T09:00:00Z"
   }
   ```
4. **Additive fields on existing events**:
   - `membership.invited` / `membership.accepted`: include `"branch_id"` and `"department_id"` (nullable UUID strings).
   - `location.created` / `location.updated`: include `"branch_id"` and `"department_id"` (nullable UUID strings).

---

## 4. Rate Limits (`modora/settings.py`)

```python
WORKSPACE_ORG_RATE_NAMESPACE = "modora:workspaces:org:v1"
WORKSPACE_ORG_LIMITS = {
    "read": (("account_workspace", 60, 60), ("source", 120, 60)),
    "write": (("account_workspace", 30, 60), ("source", 60, 60)),
}
```
- `PATCH /v1/memberships/{id}` uses existing `StaffAdmission` bucket `"revoke"` (or `"write"` -> add `"write": (("account_workspace", 30, 60), ("source", 60, 60))` to `WORKSPACE_STAFF_LIMITS` for clarity!).

---

## 5. Session Transport & Staging Nginx

- **`apps/identity/api/session_transport.py`**:
  - Add `/v1/branches` and `/v1/departments` (exact and prefix `/`) to `is_workspace_path`, `Vary` (`Authorization`, `Modora-Workspace`), and `permitted()` (`Modora-Workspace` allowed + `PATCH` `Origin` check for `/v1/branches/`, `/v1/departments/`, and `/v1/memberships/`).
- **`deploy/staging/nginx.conf`**:
  - Include `branches|departments` in the private `/v1/...` regex location block behind `auth_basic "Modora staging";` with full header stripping (`Authorization ""`, `X-Forwarded-* ""`, `X-Modora-Source $remote_addr`).
