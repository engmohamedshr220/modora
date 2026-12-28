# HTTP & Event Contracts: Define Departures or Session Occurrences (P8.01)

**Feature**: `054-capacity-occurrences`  
**OpenAPI Version**: `3.1.0`  
**OpenAPI Delta**: `+5` paths (`95 -> 100`), `+7` operations (`126 -> 133`)

All responses include `Modora-Request-Id`, `Cache-Control: no-store`, and `Vary: Cookie, Accept-Language, Authorization, Modora-Workspace`. All error responses use RFC 9457 `application/problem+json` with bilingual `title`/`detail` according to `Accept-Language` (`en`, `ar`).

---

## 1. Schemas

### `Occurrence`
```json
{
  "id": "8a1b0000-0000-4000-8000-000000000001",
  "workspace_id": "a7d40000-0000-4000-8000-000000000001",
  "service_id": "3d4e0000-0000-4000-8000-000000000001",
  "service_name": {"en": "Desert Safari Departure", "ar": "رحلة سفاري صحراوية"},
  "location_id": "2c3d0000-0000-4000-8000-000000000001",
  "location_name": {"en": "Cairo Hub", "ar": "مركز القاهرة"},
  "provider_id": "4e5f0000-0000-4000-8000-000000000001",
  "provider_name": {"en": "Omar Hassan", "ar": "عمر حسن"},
  "title": {"en": "Morning Group A", "ar": "المجموعة الصباحية أ"},
  "code": "safari-0900",
  "time_zone": "Africa/Cairo",
  "starts_at": "2027-02-10T07:00:00Z",
  "ends_at": "2027-02-10T10:00:00Z",
  "local_starts_at": "2027-02-10T09:00:00+02:00",
  "local_ends_at": "2027-02-10T12:00:00+02:00",
  "total_capacity": 25,
  "reserved_quantity": 0,
  "remaining_capacity": 25,
  "status": "scheduled",
  "is_public": true,
  "branch_id": null,
  "department_id": null,
  "version": 1,
  "created_at": "2027-01-10T08:30:00Z",
  "updated_at": "2027-01-10T08:30:00Z"
}
```
- `ETag` format: `"v<version>"` (for example `"v1"`).
- `provider_id` and `provider_name` are both `null` when no provider is assigned.
- `title` is `{}` when no override title is set.
- `code` is `null` when no code is set.
- `remaining_capacity` is always derived server-side as `total_capacity - reserved_quantity`.
- `status` enum: `"scheduled"`, `"closed"`, `"cancelled"`.

### `OccurrenceCreateRequest`
Strict allowed keys (max payload 8192 bytes):
```json
{
  "service_id": "3d4e0000-0000-4000-8000-000000000001",
  "location_id": "2c3d0000-0000-4000-8000-000000000001",
  "provider_id": "4e5f0000-0000-4000-8000-000000000001",
  "title": {"en": "Morning Group A", "ar": "المجموعة الصباحية أ"},
  "code": "safari-0900",
  "starts_at": "2027-02-10T09:00:00+02:00",
  "ends_at": "2027-02-10T12:00:00+02:00",
  "total_capacity": 25,
  "is_public": true,
  "branch_id": null,
  "department_id": null
}
```
- Required: `service_id`, `location_id`, `starts_at`, `total_capacity`.
- Optional:
  - `ends_at`: if omitted (or `null`), defaults to `starts_at + timedelta(minutes=service.duration_minutes)`. When provided, must be RFC 3339 with offset/`Z` (no non-zero fractional seconds), strictly after `starts_at`, and `1 minute <= ends_at - starts_at <= 30 days`.
  - `provider_id`: canonical UUID or `null` (defaults to `null`).
  - `title`: bilingual object `{ar?, en?}` or `{}` (defaults to `{}`; max 120 chars/locale, no newlines/control chars).
  - `code`: string (`^[a-z0-9][a-z0-9_-]{0,31}$`, case-insensitive trimmed/lowercased) or `null` (defaults to `null`).
  - `is_public`: boolean (defaults to `true`).
  - `branch_id`, `department_id`: default to target location's `(branch_id, department_id)` when omitted.

### `OccurrencePatchRequest`
Non-empty subset of `{"location_id", "provider_id", "title", "code", "starts_at", "ends_at", "total_capacity", "is_public", "branch_id", "department_id"}` (max payload 8192 bytes).
- `status`, `service_id`, and `reserved_quantity` are strictly rejected (`400 validation_error`, field `"body"`).

### `OccurrencePage`
```json
{
  "next": "https://api.example/v1/occurrences?limit=25&cursor=...",
  "previous": null,
  "results": [ { "...Occurrence..." } ]
}
```

### `WorkspacePlanAccess` (Additive)
`modules[]` now includes `"capacity_booking"` with label `{"en": "Capacity Booking", "ar": "حجز السعة والرحلات"}` and `unit_limit: null` (disabled by default until granted/enabled via `PATCH /v1/workspace_plan_access` or `grant_capacity_booking`).

### `ApiCredential` Scopes (Additive)
Supported scopes now include `"capacity:read"` and `"capacity:write"`.

---

## 2. Endpoints & Operations

### 2.1 `GET /v1/occurrences` (`listOccurrences`)
- **Auth**:
  - Session (`Modora-Workspace`, `occurrences:read` — `owner`, `receptionist`, `provider`), OR
  - Bearer (`capacity:read`).
- **Entitlement**: `capacity_booking` (`403 entitlement_required` if disabled).
- **Query Params** (all optional, single-valued; unknown or repeated keys -> `400 validation_error`):
  - `limit`: integer `1..100` (default `25`)
  - `cursor`: opaque signed cursor (`SignedCursorCodec("booking.occurrences.cursor")`, max 1024 chars)
  - `service_id`: canonical UUID
  - `location_id`: canonical UUID
  - `provider_id`: canonical UUID
  - `status`: `"scheduled" | "closed" | "cancelled"`
  - `branch_id`: canonical UUID
  - `department_id`: canonical UUID
  - `starts_from`, `starts_to`: paired RFC 3339 timestamps with offset/`Z` (no non-zero fractional seconds), `starts_to > starts_from`, max span **93 days** (supplying only one returns `400 validation_error`, field `"starts_range"`). Filter matches `starts_at >= starts_from AND starts_at < starts_to`.
- **Order**: Declared chronological order `(starts_at ASC, id ASC)`.
- **Scope Filtering**: Filtered server-side via `scope_location_filter(actor_scope)` on `Occurrence.(branch_id, department_id)`.
- **Query Bound**: O(1) query count (1 paginated `Occurrence` query + at most 3 batched `get_capacity_display_maps` queries regardless of page size).
- **Response `200`**: `OccurrencePage`.

### 2.2 `POST /v1/occurrences` (`createOccurrence`)
- **Auth**:
  - Session (`Modora-Workspace`, CSRF, `Origin`, `occurrences:write` — `owner` only), OR
  - Bearer (`capacity:write`).
- **Entitlement**: `capacity_booking` (`403 entitlement_required` if disabled).
- **Headers**: `Idempotency-Key` (optional, max 255 chars).
- **Idempotency Scope**: `operation="booking.occurrences.create"`, `method="POST"`, `route="/v1/occurrences"`.
- **Body**: `OccurrenceCreateRequest`.
- **Behavior**:
  - Validates `service_id` is an active same-workspace `catalog.Service` with `booking_model="capacity"` (`400 validation_error`, field `"service_id"` otherwise).
  - Validates `location_id` is an active same-workspace `catalog.Location` (`400 validation_error`, field `"location_id"` otherwise).
  - Validates `provider_id` (when non-null) is an active same-workspace `catalog.Provider` (`400 validation_error`, field `"provider_id"` otherwise).
  - Validates `starts_at > now`, computes `ends_at` if omitted, and validates `1 min <= ends_at - starts_at <= 30 days`.
  - Validates `1 <= total_capacity <= 100000`.
  - Resolves scope defaults and enforces location-scope coherence + `validate_active_org_scope` (`400 validation_error`, field `"branch_id"` or `"department_id"`).
  - Enforces unique `(workspace, code)` when `code` is non-null (`409 conflict` on duplicate).
  - Creates `Occurrence` in `status="scheduled"`, `reserved_quantity=0`, `version=1`, snapshotting `location.time_zone`, and atomically records `occurrence.created` event + audit entry.
- **Response `201`**: `Occurrence` + `ETag: "v1"` (replays return original `201`, body, `ETag`, and `Idempotent-Replayed: true`).

### 2.3 `GET /v1/occurrences/{id}` (`getOccurrence`)
- **Auth**: Same as `GET /v1/occurrences`.
- **Entitlement**: `capacity_booking`.
- **Scope**: Out-of-scope, cross-tenant, or nonexistent `id` -> uniform `404 not_found`.
- **Response `200`**: `Occurrence` + `ETag: "v<version>"`.

### 2.4 `PATCH /v1/occurrences/{id}` (`updateOccurrence`)
- **Auth**: Same as `POST /v1/occurrences`.
- **Entitlement**: `capacity_booking`.
- **Headers**:
  - `If-Match`: **required** (exact `"v<version>"`; missing -> `428 precondition_required`; malformed or `"*"` -> `400 validation_error` field `if_match`; stale -> `412 precondition_failed`).
  - `Idempotency-Key`: optional (`operation="booking.occurrences.update"`, `method="PATCH"`, `route=f"/v1/occurrences/{occurrence_id}"`, fingerprint includes normalized values and `if_match`).
- **Body**: `OccurrencePatchRequest`.
- **Behavior**:
  - Rejects `cancelled` occurrences with `409 invalid_state_transition`.
  - Re-validates `location_id` (if changed, must be active same-workspace location; refreshes `time_zone`), `provider_id` (if non-null and changed, must be active same-workspace provider), org scope coherence, timing bounds (`starts_at > now` when `starts_at` or `ends_at` is modified), and `(workspace, code)` uniqueness (`409 conflict`).
  - Rejects `total_capacity < reserved_quantity` with `409 conflict`.
  - No-op `PATCH` returns `200` with unchanged `version`/`ETag` and zero events/audit entries.
  - On real change: increments `version`, advances monotonic `updated_at`, and records:
    - `occurrence.capacity_changed` event + audit entry when `total_capacity` changed;
    - `occurrence.updated` event + audit entry when any non-capacity field changed;
    - BOTH atomically in the same transaction when both capacity and non-capacity fields changed together.
- **Response `200`**: `Occurrence` + updated `ETag` (`Idempotent-Replayed: true` on replay).

### 2.5 `POST /v1/occurrences/{id}/close` (`closeOccurrence`)
- **Auth**: Same as `POST /v1/occurrences`.
- **Entitlement**: `capacity_booking`.
- **Headers**: `If-Match` (optional; exact `"v<version>"` checked under lock -> `412` if stale, `400` if malformed/`"*"`), `Idempotency-Key` (optional, `operation="booking.occurrences.close"`).
- **Body**: `{}` (`Content-Type: application/json`, max 8192 bytes; extra keys rejected with `400 validation_error`).
- **Behavior**:
  - Allowed only from `status="scheduled"`; from `closed` or `cancelled` -> `409 invalid_state_transition`.
  - Sets `status="closed"`, increments `version`, advances `updated_at`, and atomically records `occurrence.closed` event + audit entry.
- **Response `200`**: `Occurrence` + updated `ETag`.

### 2.6 `POST /v1/occurrences/{id}/reopen` (`reopenOccurrence`)
- **Auth**: Same as `POST /v1/occurrences`.
- **Entitlement**: `capacity_booking`.
- **Headers & Body**: Same as `closeOccurrence` (`operation="booking.occurrences.reopen"`).
- **Behavior**:
  - Allowed only from `status="closed"` AND only while the linked capacity `Service` is active with `booking_model="capacity"`, the linked `Location` is active, the linked `Provider` (if non-null) is active, and `validate_active_org_scope(workspace_id, occ.branch_id, occ.department_id)` is true; otherwise `409 invalid_state_transition`.
  - Sets `status="scheduled"`, increments `version`, advances `updated_at`, and atomically records `occurrence.reopened` event + audit entry.
- **Response `200`**: `Occurrence` + updated `ETag`.

### 2.7 `POST /v1/occurrences/{id}/cancel` (`cancelOccurrence`)
- **Auth**: Same as `POST /v1/occurrences`.
- **Entitlement**: `capacity_booking`.
- **Headers & Body**: Same as `closeOccurrence` (`operation="booking.occurrences.cancel"`).
- **Behavior**:
  - Allowed from `status="scheduled"` or `status="closed"` ONLY when `reserved_quantity == 0` (in P8.01); from `cancelled` or when `reserved_quantity > 0` -> `409 invalid_state_transition`.
  - Sets `status="cancelled"`, increments `version`, advances `updated_at`, and atomically records `occurrence.cancelled` event + audit entry.
- **Response `200`**: `Occurrence` + updated `ETag`.

---

## 3. Webhook Event Schemas (Minimal, PII-Free)

Registered in `apps/integrations/domain/webhooks.py` (`ALLOWED_EVENT_TYPES`):
1. `occurrence.created` (version `1`)
2. `occurrence.updated` (version `1`)
3. `occurrence.capacity_changed` (version `1`)
4. `occurrence.closed` (version `1`)
5. `occurrence.reopened` (version `1`)
6. `occurrence.cancelled` (version `1`)

Envelope follows `docs/contract-conventions.md` Part B §3 (`id`, `type`, `version: 1`, `occurred_at`, `workspace_id`, `request_id`, `actor: {"type": "member"|"api_credential", "id": "<uuid>"}`, `data`). Free-text `title` and display names are strictly excluded.

### `occurrence.created` / `occurrence.updated` `data`
```json
{
  "object": "occurrence",
  "id": "8a1b0000-0000-4000-8000-000000000001",
  "service_id": "3d4e0000-0000-4000-8000-000000000001",
  "location_id": "2c3d0000-0000-4000-8000-000000000001",
  "provider_id": "4e5f0000-0000-4000-8000-000000000001",
  "code": "safari-0900",
  "time_zone": "Africa/Cairo",
  "starts_at": "2027-02-10T07:00:00Z",
  "ends_at": "2027-02-10T10:00:00Z",
  "total_capacity": 25,
  "reserved_quantity": 0,
  "remaining_capacity": 25,
  "status": "scheduled",
  "is_public": true,
  "branch_id": null,
  "department_id": null,
  "updated_at": "2027-01-10T08:30:00Z"
}
```

### `occurrence.capacity_changed` `data`
Same fields as above, plus `"previous_total_capacity": 25` (with `"total_capacity": 30`, `"remaining_capacity": 30`).

### `occurrence.closed` / `occurrence.reopened` / `occurrence.cancelled` `data`
Same fields as `occurrence.created`, plus `"previous_status": "scheduled"` (or `"closed"`).

---

## 4. Error Mapping (`application/problem+json`)

| Condition | HTTP | `code` | Bilingual Detail (EN / AR) |
| --- | --- | --- | --- |
| Invalid JSON, unknown/forbidden/missing fields, non-capacity service, inactive/foreign service/location/provider, bad timestamps/capacity/code/cursor/If-Match/range | `400` | `validation_error` | Check the submitted fields. / تحقق من الحقول المدخلة. |
| Missing/expired/revoked session or Bearer token | `401` | `authentication_required` | Please sign in again. / يرجى تسجيل الدخول مجدداً. |
| Missing CSRF/Origin, mixed auth headers, missing Bearer scope (`capacity:read`/`capacity:write`) | `403` | `permission_denied` | This request is not permitted. / هذا الطلب غير مسموح. |
| `capacity_booking` entitlement disabled | `403` | `entitlement_required` | This module is not enabled for the workspace. / هذه الوحدة غير مفعلة لمساحة العمل. |
| Missing, foreign-workspace, out-of-scope, or non-owner write target | `404` | `not_found` | Capacity occurrence not found. / الجلسة المجدولة غير موجودة. |
| Unsupported HTTP method | `405` | `method_not_allowed` | This method is not allowed. / طريقة الطلب غير مسموحة. |
| Duplicate `(workspace, code)` OR `total_capacity < reserved_quantity` | `409` | `conflict` | This occurrence conflicts with an existing code or reserved seat count. / تتعارض هذه الجلسة مع رمز موجود أو مع عدد المقاعد المحجوزة. |
| Disallowed lifecycle transition, edit on `cancelled`, `reopen` with inactive service/location/provider or archived org scope, or `cancel` with `reserved_quantity > 0` | `409` | `invalid_state_transition` | This occurrence cannot transition from its current status. / لا يمكن تغيير حالة هذه الجلسة من حالتها الحالية. |
| Same `Idempotency-Key` with different payload | `409` | `idempotency_key_reused` | This attempt has different details. / تختلف تفاصيل هذه المحاولة. |
| Same `Idempotency-Key` currently running | `409` | `idempotency_in_progress` | This attempt is in progress. / هذه المحاولة قيد التنفيذ. |
| Stale `If-Match` version | `412` | `precondition_failed` | Reload and review the latest occurrence. / أعد تحميل الجلسة الأخيرة وراجعها. |
| Body exceeds 8192 bytes | `413` | `payload_too_large` | The request is too large. / حجم الطلب كبير جداً. |
| Non-JSON `Content-Type` on write | `415` | `unsupported_media_type` | Send JSON for this action. / أرسل الطلب بصيغة JSON. |
| Missing `If-Match` on `PATCH` | `428` | `precondition_required` | Read the current occurrence and retry with its ETag. / اقرأ الجلسة الحالية وأعد المحاولة باستخدام وسمها. |
| Rate limit exceeded | `429` | `rate_limited` | Please wait before trying again. / يرجى الانتظار قبل المحاولة مجدداً. |
| Redis/DB lock outage | `503` | `service_unavailable` | Booking service is temporarily unavailable. / خدمة الحجز غير متاحة مؤقتاً. |
