# API & Event Contract: Authorize Cross-Workspace Free/Busy Sharing (P13.02)

**Feature**: `071-cross-workspace-free-busy`  
**Spec**: [spec.md](spec.md) · **Data model**: [data-model.md](data-model.md)  
**Shared Contract**: Both Backend and Frontend implement strictly against this contract.

## Authentication, Authorization, Entitlements & Headers

- **Dual-channel parity**:
  - **Session**: Authenticated session cookie + `Modora-Workspace: <workspace_id>` (+ CSRF/same-origin on `POST`).
    - `GET /v1/free_busy_grants`, `GET /v1/free_busy_grants/{id}`: `READ_FREE_BUSY_GRANTS` (`owner`, `receptionist`, `provider`).
    - `POST /v1/free_busy_grants`, `POST /v1/free_busy_grants/{id}/accept`, `POST /v1/free_busy_grants/{id}/revoke`: `MANAGE_FREE_BUSY_GRANTS` (`owner` only; non-owners -> `404 not_found`).
    - `GET /v1/cross_workspace_free_busy`: `READ_APPOINTMENTS` (`owner`, `receptionist`, `provider`).
  - **Bearer API credential**: `Authorization: Bearer mdc_...`
    - Reads: `appointments:read` (`403 permission_denied` if missing).
    - Mutations: `appointments:write` (`403 permission_denied` if missing).
- **Entitlements** (always checked AFTER authority):
  - All endpoints require `appointment_booking` entitlement (`403 entitlement_required` if disabled).
  - Creating a `resource` grant (`subject_type: "resource"`) additionally requires `resource_management` entitlement in `source_workspace`.
- **Headers**:
  - `Cache-Control: no-store`, `Vary: Cookie, Authorization, Modora-Workspace, Accept-Language`.
  - `ETag: "v<version>"` on `GET /v1/free_busy_grants/{id}`, `POST /v1/free_busy_grants`, `/accept`, `/revoke`.
  - `If-Match: "v<version>"` required on `/accept` and `/revoke` (`428 precondition_required` if missing, `412 precondition_failed` if stale, `400 validation_error` if malformed or `*`).
  - Optional `Idempotency-Key` on `POST /v1/free_busy_grants`, `/accept`, `/revoke` (replays return original status + `Idempotent-Replayed: true`; mismatched fingerprint returns `409 idempotency_key_reused`).

---

## Grant Resource Representation (Zero Private Metadata)

```json
{
  "id": "00000000-0000-4000-8000-000000000050",
  "source_workspace_id": "00000000-0000-4000-8000-000000000001",
  "target_workspace_id": "00000000-0000-4000-8000-000000000002",
  "direction": "outgoing",
  "subject_type": "provider",
  "subject_id": "00000000-0000-4000-8000-000000000010",
  "status": "pending",
  "expires_at": "2027-03-01T00:00:00Z",
  "accepted_at": null,
  "revoked_at": null,
  "version": 1,
  "created_at": "2026-12-27T12:00:00Z",
  "updated_at": "2026-12-27T12:00:00Z"
}
```
- `direction`: `"outgoing"` when `source_workspace_id == current_workspace_id`, `"incoming"` when `target_workspace_id == current_workspace_id`.
- **NEVER** includes workspace names/slugs, provider display names, resource names/codes, or booking counts.

---

## 1. `GET /v1/free_busy_grants`

List grants where the current workspace is either `source_workspace` (`outgoing`) or `target_workspace` (`incoming`).

- **Query parameters** (unknown/repeated -> `400 validation_error`):
  - `limit`: `1..100` (default `25`)
  - `cursor`: signed cursor string (max 512 chars)
  - `direction`: `"outgoing"` | `"incoming"` (optional; omitted returns both)
  - `status`: `"pending"` | `"active"` | `"revoked"` (optional)
  - `subject_type`: `"provider"` | `"resource"` (optional)
- **Response (`200 OK`)**: `{ "results": [FreeBusyGrant, ...], "next": string | null, "previous": string | null }`.

---

## 2. `POST /v1/free_busy_grants`

Offer a new `pending` free/busy grant from the current workspace (`source_workspace`) to `target_workspace_id`.

- **Request body** (unknown keys -> `400 validation_error`):
```json
{
  "target_workspace_id": "00000000-0000-4000-8000-000000000002",
  "subject_type": "provider",
  "subject_id": "00000000-0000-4000-8000-000000000010",
  "expires_at": "2027-03-01T00:00:00Z"
}
```
  - `target_workspace_id`: required canonical UUID (`!= current_workspace_id`)
  - `subject_type`: required `"provider"` or `"resource"`
  - `subject_id`: required canonical UUID
  - `expires_at`: optional ISO-8601 UTC timestamp (`now < expires_at <= now + 365 days`) or `null`
- **Error outcomes**:
  - Invalid body/UUID, self-grant (`target == source`), past or `> 365d` `expires_at`, or nonexistent `target_workspace_id` -> `400 validation_error`
  - Missing `subject_id` in `source_workspace` -> `404 not_found`
  - Inactive/archived subject OR duplicate open (`pending`/`active`) grant for same `(source, target, subject)` -> `409 conflict`
- **Response (`201 Created`)**: `ETag: "v1"`, body = `FreeBusyGrant`.

---

## 3. `GET /v1/free_busy_grants/{id}`

Retrieve a single grant where the current workspace is `source_workspace` OR `target_workspace`.
- Unrelated workspace or nonexistent `{id}` -> `404 not_found`.
- **Response (`200 OK`)**: `ETag: "v<version>"`, body = `FreeBusyGrant`.

---

## 4. `POST /v1/free_busy_grants/{id}/accept`

Accept a `pending` incoming grant (`target_workspace` only).

- **Headers**: Required `If-Match: "v<version>"`; optional `Idempotency-Key`.
- **Request body**: Empty object `{}` or empty body (non-empty object -> `400 validation_error`).
- **Validation & error outcomes**:
  - Caller is not `target_workspace` (including `source_workspace`!) or `{id}` not found -> `404 not_found`
  - Missing `If-Match` -> `428 precondition_required`; stale `If-Match` -> `412 precondition_failed`
  - Grant status is not `pending` (already `active` or `revoked`) OR grant is already past `expires_at` -> `409 invalid_state_transition`
- **Response (`200 OK`)**: `ETag: "v<version>"`, body = updated `FreeBusyGrant` (`status: "active"`, `accepted_at` set).

---

## 5. `POST /v1/free_busy_grants/{id}/revoke`

Revoke a `pending` or `active` grant (allowed for EITHER `source_workspace` OR `target_workspace`).

- **Headers**: Required `If-Match: "v<version>"`; optional `Idempotency-Key`.
- **Request body**: Empty object `{}` or empty body.
- **Validation & error outcomes**:
  - Unrelated workspace or `{id}` not found -> `404 not_found`
  - Missing `If-Match` -> `428 precondition_required`; stale `If-Match` -> `412 precondition_failed`
  - Already `revoked` -> `409 invalid_state_transition`
- **Response (`200 OK`)**: `ETag: "v<version>"`, body = updated `FreeBusyGrant` (`status: "revoked"`, `revoked_at` set).

---

## 6. `GET /v1/cross_workspace_free_busy`

Query strictly opaque busy UTC intervals for an `active`, unexpired incoming grant.

- **Query parameters** (unknown/repeated/missing -> `400 validation_error`):
  - `grant_id`: required canonical UUID
  - `start_date`: required `YYYY-MM-DD`
  - `end_date`: required `YYYY-MM-DD` (`start_date <= end_date`, `(end_date - start_date).days < 7` -> max 7 days inclusive)
- **Authorization & Fail-Closed Rules**:
  - Requires `READ_APPOINTMENTS` (session) or `appointments:read` (Bearer), plus `appointment_booking` entitlement.
  - Grant must exist with `target_workspace_id == current_workspace_id`, `status == "active"`, and `(expires_at is None or expires_at > now)`; otherwise uniform `404 not_found`.
  - UTC query window: `[start_date 00:00:00Z, (end_date + 1 day) 00:00:00Z)`.
- **Response (`200 OK`)**:
```json
{
  "grant_id": "00000000-0000-4000-8000-000000000050",
  "subject_type": "provider",
  "subject_id": "00000000-0000-4000-8000-000000000010",
  "start_date": "2026-12-28",
  "end_date": "2026-12-30",
  "opaque_busy_intervals": [
    {
      "occupied_start": "2026-12-28T09:00:00Z",
      "occupied_end": "2026-12-28T10:30:00Z",
      "reason": "unavailable"
    }
  ]
}
```
- **Strict Privacy Invariant**: Every item in `opaque_busy_intervals` has **EXACTLY** 3 keys: `occupied_start`, `occupied_end`, `reason` (`"unavailable"`). Top-level response has **EXACTLY** 6 keys (`grant_id`, `subject_type`, `subject_id`, `start_date`, `end_date`, `opaque_busy_intervals`).

---

## 7. Outbound Webhook Events & Audit Actions (PII-Free, Acting Workspace Only)

- Event types & audit actions: `"free_busy_grant.created"`, `"free_busy_grant.accepted"`, `"free_busy_grant.revoked"`.
- Emitted strictly in the acting workspace's transaction (`source_workspace` on `created`, `target_workspace` on `accepted`, acting workspace on `revoked`).
- Payload (`data`):
```json
{
  "object": "free_busy_grant",
  "id": "...",
  "source_workspace_id": "...",
  "target_workspace_id": "...",
  "subject_type": "provider",
  "subject_id": "...",
  "status": "active",
  "expires_at": "2027-03-01T00:00:00Z",
  "version": 2,
  "updated_at": "2026-12-27T12:05:00Z"
}
```

---

## 8. OpenAPI 3.1.0, Session Transport & Staging Proxy Deltas

- **New OpenAPI paths (`+5` -> `175` total paths, `+6` -> `232` total operations)**:
  - `/v1/free_busy_grants`: `get`, `post`
  - `/v1/free_busy_grants/{id}`: `get`
  - `/v1/free_busy_grants/{id}/accept`: `post`
  - `/v1/free_busy_grants/{id}/revoke`: `post`
  - `/v1/cross_workspace_free_busy`: `get`
- **Session transport (`apps/identity/api/session_transport.py`)**: Add `/v1/free_busy_grants`, `/v1/free_busy_grants/`, and `/v1/cross_workspace_free_busy` to `is_workspace_path` (or `is_catalog_path` / booking workspace paths).
- **Staging Nginx (`deploy/staging/nginx.conf`)**: Add `free_busy_grants|cross_workspace_free_busy` to the `/v1/...` workspace-authenticated regex location.
