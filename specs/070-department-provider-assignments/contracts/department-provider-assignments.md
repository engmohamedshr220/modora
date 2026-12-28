# API & Event Contract: Manage Departments and Provider Assignments (P13.01)

**Feature**: `070-department-provider-assignments`  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md)  
**Shared Contract**: Both Backend and Frontend implement against this exact contract.

## Authentication, Authorization & Headers

- **Dual-channel parity**: Every endpoint supports:
  - **Session**: Authenticated session cookie + `Modora-Workspace: <workspace_id>` header (plus CSRF/same-origin header on mutating methods).
    - Reads require `READ_PROVIDERS` (`owner`, `receptionist`, `provider`) with fail-closed `ActorScope` enforcement.
    - Writes require `WRITE_PROVIDERS` (`owner` only; non-owners receive uniform `404 not_found`).
  - **Bearer API credential**: `Authorization: Bearer mdc_...`
    - Reads require `catalog:read` scope (missing scope -> `403 permission_denied`).
    - Writes require `catalog:write` scope (missing scope -> `403 permission_denied`).
- **Response headers**: `Cache-Control: no-store`, `Vary: Cookie, Authorization, Modora-Workspace, Accept-Language` (matching existing `/v1/providers` and `/v1/provider_assignments`).
- **Concurrency & Idempotency**:
  - `POST /v1/department_provider_assignments`: optional `Idempotency-Key` (replays return `201` + `Idempotent-Replayed: true`; mismatched fingerprint returns `409 idempotency_key_reused`; invalid key returns `400 validation_error`).
  - `PATCH /v1/department_provider_assignments/{id}`: required `If-Match` (`428 precondition_required` if missing; `412 precondition_failed` if stale; `400 validation_error` if malformed or `*`), optional `Idempotency-Key`.
  - `DELETE /v1/department_provider_assignments/{id}`: returns `204 No Content` (empty body).

---

## 1. `GET /v1/department_provider_assignments`

List department-provider assignments in the workspace with signed cursor pagination.

- **Query parameters** (unknown or repeated keys -> `400 validation_error`):
  - `limit`: integer `1..100` (default `25`)
  - `cursor`: opaque signed cursor string (max 512 chars)
  - `provider_id`: canonical UUID (optional)
  - `branch_id`: canonical UUID (optional)
  - `department_id`: canonical UUID (optional)
  - `is_primary`: `"true"` or `"false"` (optional)
- **ActorScope enforcement**:
  - For branch/department-scoped staff:
    - If `branch_id` query param is provided and `branch_id != scope.branch_id` -> `404 not_found`.
    - If `department_id` query param is provided and `scope.department_id is not None and department_id != scope.department_id` -> `404 not_found`.
    - Results are strictly filtered by `scope.branch_id` (and `scope.department_id` if set).
- **Response (`200 OK`)**:
```json
{
  "results": [
    {
      "id": "00000000-0000-4000-8000-000000000010",
      "workspace_id": "00000000-0000-4000-8000-000000000001",
      "provider_id": "00000000-0000-4000-8000-000000000002",
      "branch_id": "00000000-0000-4000-8000-000000000003",
      "department_id": "00000000-0000-4000-8000-000000000004",
      "is_primary": true,
      "version": 1,
      "created_at": "2026-12-27T10:00:00Z",
      "updated_at": "2026-12-27T10:00:00Z"
    }
  ],
  "next": null,
  "previous": null
}
```

---

## 2. `POST /v1/department_provider_assignments`

Assign an active provider to an active `(branch_id, department_id)` pair.

- **Request body** (unknown keys -> `400 validation_error`):
```json
{
  "provider_id": "00000000-0000-4000-8000-000000000002",
  "branch_id": "00000000-0000-4000-8000-000000000003",
  "department_id": "00000000-0000-4000-8000-000000000004",
  "is_primary": true
}
```
  - `provider_id`: required canonical UUID
  - `branch_id`: required canonical UUID
  - `department_id`: required canonical UUID
  - `is_primary`: optional boolean (default `false`)
- **Validation & error outcomes**:
  - Missing/invalid field -> `400 validation_error`
  - `(branch_id, department_id)` not an active pair in this workspace (archived, mismatched branch, nonexistent, or cross-tenant) -> `400 validation_error` (`fields: [("department_id", "invalid")]`)
  - `provider_id` not found in this workspace -> `404 not_found`
  - `provider.is_active == False` -> `409 conflict`
  - Duplicate `(workspace, provider_id, department_id)` -> `409 conflict`
- **Primary promotion**: If `is_primary` is `true`, any existing primary `DepartmentProviderAssignment` for `(workspace, provider_id)` is atomically updated to `is_primary=False`, `version += 1`, `updated_at = max(now, updated_at + 1us)` inside the same transaction (holding the `Provider` row lock).
- **Response (`201 Created`)**:
  - Header: `ETag: "v<version>"` (via `format_etag(assignment.version)`), `Idempotent-Replayed: true` on replay.
  - Body: `DepartmentProviderAssignment` object (same shape as item in `GET` above).

---

## 3. `PATCH /v1/department_provider_assignments/{id}`

Update `is_primary` on an existing department-provider assignment.

- **Headers**: Required `If-Match: "<version>"`; optional `Idempotency-Key`.
- **Request body** (empty object or unknown keys -> `400 validation_error`):
```json
{
  "is_primary": true
}
```
- **Validation & error outcomes**:
  - Missing `If-Match` -> `428 precondition_required`
  - Malformed or `*` `If-Match` -> `400 validation_error`
  - Stale `If-Match` -> `412 precondition_failed`
  - Nonexistent or cross-tenant `{id}` -> `404 not_found`
  - No-op (`is_primary` already equals requested value) -> `200 OK` with unchanged `version`/`ETag` and zero events/audit entries.
  - Promoting `false -> true`: atomically demotes any other primary assignment for the same provider under `Provider` row lock.
- **Response (`200 OK`)**:
  - Header: `ETag: "<version>"`
  - Body: updated `DepartmentProviderAssignment` object.

---

## 4. `DELETE /v1/department_provider_assignments/{id}`

Remove a department-provider assignment.

- **Request body**: Must be empty (`400 validation_error` if non-empty, matching `DELETE /v1/provider_assignments/{id}`).
- **Response (`204 No Content`)**: Empty body.
- **Error outcomes**: Nonexistent or cross-tenant `{id}` -> `404 not_found`.

---

## 5. Additive Extensions to Existing Endpoints

### `GET /v1/providers`
- **New optional query parameters**: `branch_id` (canonical UUID), `department_id` (canonical UUID).
- **ActorScope enforcement**:
  - Scoped staff (`resolve_membership_scope(..., READ_PROVIDERS)` returns non-workspace-wide `ActorScope`):
    - Out-of-scope `branch_id` or `department_id` query filter -> `404 not_found`.
    - Only returns providers having at least one `DepartmentProviderAssignment` matching `ActorScope` OR at least one `ProviderAssignment` whose `location` matches `ActorScope`.
  - Filtering by `branch_id` / `department_id` uses `Exists` subqueries so each matching provider appears **at most once** in cursor pagination.
  - Pagination links (`next`, `previous`) preserve `branch_id` and `department_id` query params.

### `GET /v1/providers/{id}`
- **ActorScope enforcement**:
  - Scoped staff can read `{id}` only if the provider matches their `ActorScope` (via `DepartmentProviderAssignment` or `ProviderAssignment.location`); otherwise uniform `404 not_found`.

### `GET /v1/provider_assignments`
- **New optional query parameters**: `branch_id` (canonical UUID), `department_id` (canonical UUID), filtering on `location__branch_id` and `location__department_id`.
- **ActorScope enforcement**:
  - Scoped staff receive only assignments whose `location` matches `ActorScope`; out-of-scope `branch_id`/`department_id` filter -> `404 not_found`.
  - Pagination links (`next`, `previous`) preserve `branch_id` and `department_id` query params.

---

## 6. Outbound Webhook Event & Audit Payload (`assignment.changed`)

Recorded atomically in the same transaction on `POST`, changed `PATCH`, and `DELETE`:

- **Event type**: `"assignment.changed"` (version `1`, added to `ALLOWED_EVENT_TYPES`)
- **PII-free `data` payload**:
```json
{
  "object": "department_provider_assignment",
  "action": "assigned",
  "id": "00000000-0000-4000-8000-000000000010",
  "provider_id": "00000000-0000-4000-8000-000000000002",
  "branch_id": "00000000-0000-4000-8000-000000000003",
  "department_id": "00000000-0000-4000-8000-000000000004",
  "is_primary": true,
  "version": 1,
  "updated_at": "2026-12-27T10:00:00Z"
}
```
  - `action` is `"assigned"` on `POST`, `"updated"` on `PATCH` (when changed), and `"unassigned"` on `DELETE`.
  - Strictly zero PII (`display_name`, email, phone, tokens).
- **Transactional Audit (`WorkspaceAuditEntry`)**: `action="assignment.changed"` via `apps/workspaces/application/audit.py:record_org_assignment_audit`.

---

## 7. OpenAPI 3.1.0 & Staging Proxy Deltas

- **New OpenAPI paths (`+2` -> `170` total paths, `+4` -> `226` total operations)**:
  - `/v1/department_provider_assignments`: `get`, `post`
  - `/v1/department_provider_assignments/{id}`: `patch`, `delete`
- **Updated OpenAPI query parameters**:
  - `GET /v1/providers`: optional `branch_id`, `department_id`
  - `GET /v1/provider_assignments`: optional `branch_id`, `department_id`
- **Session transport (`apps/identity/api/session_transport.py`)**:
  - Add `/v1/department_provider_assignments` and `/v1/department_provider_assignments/` to `is_workspace_path` (which covers `Vary`, `Modora-Workspace`, and CSRF/origin enforcement).
- **Staging Nginx (`deploy/staging/nginx.conf`)**:
  - Add `department_provider_assignments` to the `/v1/...` workspace-authenticated regex location block.
