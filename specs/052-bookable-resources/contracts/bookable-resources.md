# HTTP & Event Contracts: Register Bookable Resources (P7.01)

**Feature**: `052-bookable-resources`  
**OpenAPI Version**: `3.1.0`  
**OpenAPI Delta**: `+5` paths (`90 -> 95`), `+7` operations (`119 -> 126`)

All responses include `Modora-Request-Id`, `Cache-Control: no-store`, and `Vary: Cookie, Accept-Language, Authorization, Modora-Workspace`. All error responses use RFC 9457 `application/problem+json` with bilingual `title`/`detail` according to `Accept-Language` (`en`, `ar`).

---

## 1. Schemas

### `BookableResource`
```json
{
  "id": "5f6a0000-0000-4000-8000-000000000001",
  "workspace_id": "a7d40000-0000-4000-8000-000000000001",
  "location_id": "2c3d0000-0000-4000-8000-000000000001",
  "name": {"en": "Pitch 1", "ar": "ملعب 1"},
  "code": "pitch-1",
  "resource_type": "court",
  "description": {"en": "Outdoor 5-a-side turf pitch", "ar": "ملعب خماسي خارجي"},
  "status": "active",
  "branch_id": null,
  "department_id": null,
  "version": 1,
  "created_at": "2027-01-10T08:30:00Z",
  "updated_at": "2027-01-10T08:30:00Z"
}
```
- `ETag` format: `"v<version>"` (for example `"v1"`), matching `Location`, `Service`, `Provider`, `Branch`, and `Department`.
- `resource_type` enum: `"room"`, `"court"`, `"equipment"`, `"chair"`, `"bay"`, `"table"`, `"other"` (extensible lowercase `snake_case`).
- `status` enum: `"active"`, `"inactive"`, `"archived"`.

### `BookableResourceCreateRequest`
Strict allowed keys (max payload 8192 bytes):
```json
{
  "location_id": "2c3d0000-0000-4000-8000-000000000001",
  "name": {"en": "Pitch 1", "ar": "ملعب 1"},
  "code": "pitch-1",
  "resource_type": "court",
  "description": {"en": "Outdoor 5-a-side turf pitch", "ar": "ملعب خماسي خارجي"},
  "branch_id": null,
  "department_id": null
}
```
- Required: `location_id`, `name`, `code`, `resource_type`.
- Optional: `description` (defaults to `{}`), `branch_id`, `department_id` (both default to the target location's `(branch_id, department_id)` when omitted).

### `BookableResourcePatchRequest`
Non-empty subset of `{"location_id", "name", "code", "resource_type", "description", "branch_id", "department_id"}` (max payload 8192 bytes). `status` is strictly rejected (`400 validation_error`, field `"body"`).

### `BookableResourcePage`
```json
{
  "next": "https://api.example/v1/resources?limit=25&cursor=...",
  "previous": null,
  "results": [ { "...BookableResource..." } ]
}
```

### `WorkspacePlanAccess` (Additive)
`modules[]` now includes `"resource_management"` with label `{"en": "Resource Management", "ar": "إدارة الموارد"}` and `unit_limit: null` (disabled by default until granted/enabled via `PATCH /v1/workspace_plan_access` or `grant_resource_management`).

---

## 2. Endpoints & Operations

### 2.1 `GET /v1/resources` (`listResources`)
- **Auth**:
  - Session (`Modora-Workspace`, `resources:read` — `owner`, `receptionist`, `provider`), OR
  - Bearer (`catalog:read`).
- **Entitlement**: `resource_management` (`403 entitlement_required` if disabled).
- **Query Params** (all optional, single-valued; unknown or repeated keys -> `400 validation_error`):
  - `limit`: integer `1..100` (default `25`)
  - `cursor`: opaque cursor (`SignedCursorCodec("catalog.resources.cursor")`, max 1024 chars)
  - `location_id`: canonical UUID string
  - `resource_type`: one of `room|court|equipment|chair|bay|table|other`
  - `status`: one of `active|inactive|archived`
  - `branch_id`: canonical UUID string
  - `department_id`: canonical UUID string
- **Order**: `(created_at ASC, id ASC)`.
- **Scope Filtering**: Filtered server-side via `scope_location_filter(actor_scope)` on `BookableResource.(branch_id, department_id)`.
- **Response `200`**: `BookableResourcePage`.

### 2.2 `POST /v1/resources` (`createResource`)
- **Auth**:
  - Session (`Modora-Workspace`, CSRF, `Origin`, `resources:write` — `owner` only), OR
  - Bearer (`catalog:write`).
- **Entitlement**: `resource_management` (`403 entitlement_required` if disabled).
- **Headers**: `Idempotency-Key` (optional, max 255 chars).
- **Idempotency Scope**: `operation="catalog.resources.create"`, `method="POST"`, `route="/v1/resources"`.
- **Body**: `BookableResourceCreateRequest`.
- **Behavior**:
  - Validates `location_id` is an `is_active=True` location in the same workspace (`400 validation_error`, field `"location_id"` otherwise).
  - Resolves scope defaults and enforces location-scope coherence + `validate_active_org_scope` (`400 validation_error`, field `"branch_id"` or `"department_id"`).
  - Enforces unique `(workspace, location, code)` (`409 conflict` on duplicate).
  - Creates `BookableResource` in `status="active"`, `version=1`, and records `resource.created` event + `resource.created` audit entry atomically.
- **Response `201`**: `BookableResource` + `ETag: "v1"` (replays return original `201` status, body, `ETag`, and `Idempotent-Replayed: true`).

### 2.3 `GET /v1/resources/{id}` (`getResource`)
- **Auth**: Same as `GET /v1/resources`.
- **Entitlement**: `resource_management`.
- **Scope**: Out-of-scope, cross-tenant, or nonexistent `id` -> uniform `404 not_found`.
- **Response `200`**: `BookableResource` + `ETag: "v<version>"`.

### 2.4 `PATCH /v1/resources/{id}` (`updateResource`)
- **Auth**: Same as `POST /v1/resources`.
- **Entitlement**: `resource_management`.
- **Headers**:
  - `If-Match`: **required** (exact `"v<version>"`; missing -> `428 precondition_required`; malformed or `"*"` -> `400 validation_error` field `if_match`; stale -> `412 precondition_failed`).
  - `Idempotency-Key`: optional (`operation="catalog.resources.update"`, `method="PATCH"`, `route=f"/v1/resources/{resource_id}"`, fingerprint includes normalized values and `if_match`).
- **Body**: `BookableResourcePatchRequest`.
- **Behavior**:
  - Rejects `archived` resources with `409 invalid_state_transition`.
  - Re-validates `location_id` (if changed, must be same workspace & `is_active=True`), org scope coherence, and `(workspace, location, code)` uniqueness (`409 conflict`).
  - If no field actually changed, returns `200` with unchanged `version`/`ETag` and zero events/audit entries.
  - Otherwise increments `version`, advances monotonic `updated_at`, and records `resource.updated` event + audit entry atomically.
- **Response `200`**: `BookableResource` + updated `ETag` (`Idempotent-Replayed: true` on replay).

### 2.5 `POST /v1/resources/{id}/deactivate` (`deactivateResource`)
- **Auth**: Same as `POST /v1/resources`.
- **Entitlement**: `resource_management`.
- **Headers**: `If-Match` (optional; exact `"v<version>"` checked under lock -> `412` if stale, `400` if malformed/`"*"`), `Idempotency-Key` (optional, `operation="catalog.resources.deactivate"`).
- **Body**: `{}` (`Content-Type: application/json`, max 8192 bytes; extra keys rejected with `400 validation_error`).
- **Behavior**:
  - Allowed only from `status="active"`; from `inactive` or `archived` -> `409 invalid_state_transition` with current status in `detail`.
  - Sets `status="inactive"`, increments `version`, advances `updated_at`, and atomically records `resource.deactivated` event + audit entry.
- **Response `200`**: `BookableResource` + updated `ETag` (`Idempotent-Replayed: true` on replay).

### 2.6 `POST /v1/resources/{id}/activate` (`activateResource`)
- **Auth**: Same as `POST /v1/resources`.
- **Entitlement**: `resource_management`.
- **Headers & Body**: Same as `deactivateResource` (`operation="catalog.resources.activate"`).
- **Behavior**:
  - Allowed only from `status="inactive"` AND only while `resource.location.is_active is True` AND `validate_active_org_scope(workspace_id, resource.branch_id, resource.department_id) is True`; otherwise `409 invalid_state_transition`.
  - Sets `status="active"`, increments `version`, advances `updated_at`, and atomically records `resource.activated` event + audit entry.
- **Response `200`**: `BookableResource` + updated `ETag`.

### 2.7 `POST /v1/resources/{id}/archive` (`archiveResource`)
- **Auth**: Same as `POST /v1/resources`.
- **Entitlement**: `resource_management`.
- **Headers & Body**: Same as `deactivateResource` (`operation="catalog.resources.archive"`).
- **Behavior**:
  - Allowed from `status="active"` or `status="inactive"`; from `archived` -> `409 invalid_state_transition`.
  - Sets `status="archived"`, increments `version`, advances `updated_at`, and atomically records `resource.archived` event + audit entry.
- **Response `200`**: `BookableResource` + updated `ETag`.

---

## 3. Webhook Event Schemas (Minimal, PII-Free)

Registered in `apps/integrations/domain/webhooks.py` (`ALLOWED_EVENT_TYPES`):
1. `resource.created` (version `1`)
2. `resource.updated` (version `1`)
3. `resource.deactivated` (version `1`)
4. `resource.activated` (version `1`)
5. `resource.archived` (version `1`)

Envelope follows `docs/contract-conventions.md` Part B §3 (`id`, `type`, `version: 1`, `occurred_at`, `workspace_id`, `request_id`, `actor: {"type": "member"|"api_credential", "id": "<uuid>"}`, `data`):

### `resource.created` / `resource.updated` `data`
```json
{
  "object": "resource",
  "id": "5f6a0000-0000-4000-8000-000000000001",
  "location_id": "2c3d0000-0000-4000-8000-000000000001",
  "resource_type": "court",
  "code": "pitch-1",
  "status": "active",
  "branch_id": null,
  "department_id": null,
  "updated_at": "2027-01-10T08:30:00Z"
}
```

### `resource.deactivated` / `resource.activated` / `resource.archived` `data`
```json
{
  "object": "resource",
  "id": "5f6a0000-0000-4000-8000-000000000001",
  "location_id": "2c3d0000-0000-4000-8000-000000000001",
  "resource_type": "court",
  "code": "pitch-1",
  "previous_status": "active",
  "status": "inactive",
  "branch_id": null,
  "department_id": null,
  "updated_at": "2027-01-10T08:35:00Z"
}
```

---

## 4. Error Mapping (`application/problem+json`)

| Condition | HTTP | `code` | Bilingual Detail (EN / AR) |
| --- | --- | --- | --- |
| Invalid JSON, unknown/missing fields, bad UUID/type/code/cursor/If-Match | `400` | `validation_error` | Check the submitted fields. / تحقق من الحقول المدخلة. |
| Missing/expired/revoked session or Bearer token | `401` | `authentication_required` | Please sign in again. / يرجى تسجيل الدخول مجدداً. |
| Missing CSRF/Origin, mixed auth headers, missing Bearer scope | `403` | `permission_denied` | This request is not permitted. / هذا الطلب غير مسموح. |
| `resource_management` entitlement disabled | `403` | `entitlement_required` | This module is not enabled for the workspace. / هذه الوحدة غير مفعلة لمساحة العمل. |
| Missing, foreign-workspace, out-of-scope, or non-owner write target | `404` | `not_found` | Bookable resource not found. / المورد القابل للحجز غير موجود. |
| Unsupported HTTP method | `405` | `method_not_allowed` | This method is not allowed. / طريقة الطلب غير مسموحة. |
| Duplicate `(workspace, location, code)` | `409` | `conflict` | A bookable resource with this code already exists at this location. / يوجد مورد قابل للحجز بهذا الرمز بالفعل في هذا الموقع. |
| Disallowed lifecycle transition, edit on archived, or activate on inactive location/archived scope | `409` | `invalid_state_transition` | This bookable resource cannot transition from its current status. / لا يمكن تغيير حالة هذا المورد من حالته الحالية. |
| Same `Idempotency-Key` with different payload | `409` | `idempotency_key_reused` | This attempt has different details. / تختلف تفاصيل هذه المحاولة. |
| Same `Idempotency-Key` currently running | `409` | `idempotency_in_progress` | This attempt is in progress. / هذه المحاولة قيد التنفيذ. |
| Stale `If-Match` version | `412` | `precondition_failed` | Reload and review the latest bookable resource. / أعد تحميل المورد الأخير وراجعه. |
| Body exceeds 8192 bytes | `413` | `payload_too_large` | The request is too large. / حجم الطلب كبير جداً. |
| Non-JSON `Content-Type` on write | `415` | `unsupported_media_type` | Send JSON for this action. / أرسل الطلب بصيغة JSON. |
| Missing `If-Match` on `PATCH` | `428` | `precondition_required` | Read the current bookable resource and retry with its ETag. / اقرأ المورد الحالي وأعد المحاولة باستخدام وسمه. |
| Rate limit exceeded | `429` | `rate_limited` | Please wait before trying again. / يرجى الانتظار قبل المحاولة مجدداً. |
| Redis/DB lock outage | `503` | `service_unavailable` | Catalog service is temporarily unavailable. / خدمة الدليل غير متاحة مؤقتاً. |
