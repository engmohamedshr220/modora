# HTTP & Event Contracts: Reserve Quantities with Expiring Holds (P8.02)

**Feature**: `055-capacity-holds`  
**OpenAPI Version**: `3.1.0`  
**OpenAPI Delta**: `+2` paths (`100 -> 102`), `+3` operations (`133 -> 136`)

All responses include `Modora-Request-Id`, `Cache-Control: no-store`, and `Vary: Cookie, Accept-Language, Authorization, Modora-Workspace`. All error responses use RFC 9457 `application/problem+json` with bilingual `title`/`detail` according to `Accept-Language` (`en`, `ar`).

---

## 1. Schemas

### `CapacityBooking`
```json
{
  "id": "9b2c0000-0000-4000-8000-000000000001",
  "workspace_id": "a7d40000-0000-4000-8000-000000000001",
  "occurrence_id": "8a1b0000-0000-4000-8000-000000000001",
  "service_id": "3d4e0000-0000-4000-8000-000000000001",
  "service_name": {"en": "Desert Safari Departure", "ar": "رحلة سفاري صحراوية"},
  "location_id": "2c3d0000-0000-4000-8000-000000000001",
  "location_name": {"en": "Cairo Hub", "ar": "مركز القاهرة"},
  "customer_id": "5c6d0000-0000-4000-8000-000000000001",
  "customer_name": "Nadia Mansour",
  "quantity": 3,
  "status": "held",
  "source": "dashboard",
  "hold_expires_at": "2027-02-10T07:15:00Z",
  "confirmed_at": null,
  "cancelled_at": null,
  "expired_at": null,
  "occurrence_starts_at": "2027-02-10T09:00:00Z",
  "occurrence_ends_at": "2027-02-10T12:00:00Z",
  "occurrence_local_starts_at": "2027-02-10T11:00:00+02:00",
  "occurrence_local_ends_at": "2027-02-10T14:00:00+02:00",
  "occurrence_time_zone": "Africa/Cairo",
  "occurrence_status": "scheduled",
  "occurrence_total_capacity": 25,
  "occurrence_reserved_quantity": 3,
  "occurrence_remaining_capacity": 22,
  "branch_id": null,
  "department_id": null,
  "version": 1,
  "created_at": "2027-02-10T07:00:00Z",
  "updated_at": "2027-02-10T07:00:00Z"
}
```
- `ETag` format: `"v<version>"` (for example `"v1"`).
- `status` enum: `"held"`, `"confirmed"`, `"expired"`, `"cancelled"` (P8.02 creates `"held"`; P8.03 adds transitions).
- `source` enum: `"dashboard"`, `"api"`, `"public"`.
- `occurrence_remaining_capacity` is always derived server-side as `occurrence_total_capacity - occurrence_reserved_quantity`.
- `branch_id` and `department_id` reflect the parent `Occurrence`'s scope.

### `CapacityBookingCreateRequest`
Strict allowed keys (max payload 8192 bytes):
```json
{
  "occurrence_id": "8a1b0000-0000-4000-8000-000000000001",
  "customer_id": "5c6d0000-0000-4000-8000-000000000001",
  "quantity": 3,
  "hold_ttl_minutes": 15
}
```
- Required:
  - `occurrence_id`: canonical UUID of an in-scope `scheduled` future occurrence.
  - `customer_id`: canonical UUID of an active same-workspace customer.
  - `quantity`: strict integer (`1..100000`, booleans rejected).
- Optional:
  - `hold_ttl_minutes`: strict integer (`1..1440`, booleans rejected; defaults to `15` when omitted). Server computes `hold_expires_at = min(now + timedelta(minutes=hold_ttl_minutes), occurrence.starts_at)`.

### `CapacityBookingPage`
```json
{
  "next": "https://api.example/v1/capacity_bookings?limit=25&cursor=...",
  "previous": null,
  "results": [ { "...CapacityBooking..." } ]
}
```

---

## 2. Endpoints & Operations

### 2.1 `GET /v1/capacity_bookings` (`listCapacityBookings`)
- **Auth**:
  - Session (`Modora-Workspace`, `capacity_bookings:read` — `owner`, `receptionist`, `provider`), OR
  - Bearer (`capacity:read`).
- **Entitlement**: `capacity_booking` (`403 entitlement_required` if disabled).
- **Query Params** (all optional, single-valued; unknown or repeated keys -> `400 validation_error`):
  - `limit`: integer `1..100` (default `25`)
  - `cursor`: opaque signed cursor (`SignedCursorCodec("booking.capacity_bookings.cursor")`, max 1024 chars)
  - `occurrence_id`: canonical UUID
  - `customer_id`: canonical UUID
  - `status`: `"held" | "confirmed" | "expired" | "cancelled"`
- **Order**: Default `(created_at ASC, id ASC)` per `docs/contract-conventions.md` §6.
- **Scope Filtering**: Filtered server-side via `scope_location_filter(actor_scope, prefix="occurrence__")`.
- **Query Bound**: O(1) query count (1 `CapacityBooking.select_related("occurrence")` query + at most 1 batched customer query + at most 3 batched catalog display queries regardless of page size).
- **Response `200`**: `CapacityBookingPage`.

### 2.2 `POST /v1/capacity_bookings` (`createCapacityBooking`)
- **Auth**:
  - Session (`Modora-Workspace`, CSRF, `Origin`, `capacity_bookings:write` — `owner`, `receptionist`, `provider` within `ActorScope`), OR
  - Bearer (`capacity:write`).
- **Entitlement**: `capacity_booking` (`403 entitlement_required` if disabled).
- **Headers**:
  - `Idempotency-Key`: **required** (non-empty string, max 255 chars; missing or invalid -> `400 validation_error`, field `"idempotency_key"`).
- **Idempotency Scope**: `operation="booking.capacity_bookings.hold"`, `method="POST"`, `route="/v1/capacity_bookings"`, canonical payload `{"occurrence_id", "customer_id", "quantity", "hold_ttl_minutes"}` (normalized with resolved default `15` when omitted).
- **Body**: `CapacityBookingCreateRequest`.
- **Behavior**:
  - Pre-transaction admission checks authority (including session write rate limiting) and `capacity_booking` entitlement BEFORE `Idempotency-Key` or body validation.
  - Inside `transaction.atomic()`, acquires locks in deterministic order: `Workspace` -> `Membership`/`ApiCredential` -> `IdempotencyRecord` -> `Occurrence` (`SELECT ... FOR UPDATE`).
  - Verifies `occurrence` exists in workspace and is allowed by `ActorScope` (`404 not_found` otherwise).
  - Verifies `customer_id` is an active same-workspace customer (`400 validation_error`, field `"customer_id"` otherwise).
  - Verifies `occurrence.status == "scheduled"` and `occurrence.starts_at > now` (`409 invalid_state_transition` otherwise).
  - Atomically increments `Occurrence.reserved_quantity += quantity` and `Occurrence.version += 1` only if `reserved_quantity + quantity <= total_capacity` (`409 capacity_exhausted` otherwise).
  - Inserts `CapacityBooking` in `status="held"`, `source="dashboard"|"api"`, `hold_expires_at = min(now + ttl, occurrence.starts_at)`, `version=1`, and records `capacity_booking.held` event + audit entry atomically.
- **Response `201`**: `CapacityBooking` + `ETag: "v1"` (replays return original `201`, body, `ETag`, and `Idempotent-Replayed: true`).

### 2.3 `GET /v1/capacity_bookings/{id}` (`getCapacityBooking`)
- **Auth**: Same as `GET /v1/capacity_bookings`.
- **Entitlement**: `capacity_booking`.
- **Scope**: Out-of-scope, cross-tenant, or nonexistent `id` -> uniform `404 not_found`.
- **Response `200`**: `CapacityBooking` + `ETag: "v<version>"`.

---

## 3. Webhook Event Schema (Minimal, PII-Free)

Registered in `apps/integrations/domain/webhooks.py` (`ALLOWED_EVENT_TYPES`):
- `capacity_booking.held` (version `1`)

Envelope follows `docs/contract-conventions.md` Part B §3 (`id`, `type`, `version: 1`, `occurred_at`, `workspace_id`, `request_id`, `actor: {"type": "member"|"api_credential", "id": "<uuid>"}`, `data`). Customer PII (`customer_name`, `email`, `phone`, `notes`) and occurrence free-text `title` are strictly excluded.

### `capacity_booking.held` `data`
```json
{
  "object": "capacity_booking",
  "id": "9b2c0000-0000-4000-8000-000000000001",
  "occurrence_id": "8a1b0000-0000-4000-8000-000000000001",
  "service_id": "3d4e0000-0000-4000-8000-000000000001",
  "location_id": "2c3d0000-0000-4000-8000-000000000001",
  "customer_id": "5c6d0000-0000-4000-8000-000000000001",
  "quantity": 3,
  "status": "held",
  "source": "dashboard",
  "hold_expires_at": "2027-02-10T07:15:00Z",
  "occurrence_total_capacity": 25,
  "occurrence_reserved_quantity": 3,
  "occurrence_remaining_capacity": 22,
  "branch_id": null,
  "department_id": null,
  "updated_at": "2027-02-10T07:00:00Z"
}
```

---

## 4. Error Mapping (`application/problem+json`)

| Condition | HTTP | `code` | Bilingual Detail (EN / AR) |
| --- | --- | --- | --- |
| Invalid JSON, unknown/missing fields, invalid UUID/`quantity`/`hold_ttl_minutes`, missing/invalid `Idempotency-Key`, inactive/foreign `customer_id`, bad cursor/query | `400` | `validation_error` | Check the submitted fields. / تحقق من الحقول المدخلة. |
| Missing/expired/revoked session or Bearer token | `401` | `authentication_required` | Please sign in again. / يرجى تسجيل الدخول مجدداً. |
| Missing CSRF/Origin, mixed auth headers, missing Bearer scope (`capacity:read`/`capacity:write`) | `403` | `permission_denied` | This request is not permitted. / هذا الطلب غير مسموح. |
| `capacity_booking` entitlement disabled | `403` | `entitlement_required` | This module is not enabled for the workspace. / هذه الوحدة غير مفعلة لمساحة العمل. |
| Missing, foreign-workspace, out-of-scope occurrence or booking, or archived staff org scope | `404` | `not_found` | Capacity booking or occurrence not found. / حجز السعة أو الجلسة المجدولة غير موجودة. |
| Unsupported HTTP method | `405` | `method_not_allowed` | This method is not allowed. / طريقة الطلب غير مسموحة. |
| Insufficient remaining capacity (`reserved_quantity + quantity > total_capacity`) | `409` | `capacity_exhausted` | Not enough seats remain for this occurrence. / لا توجد مقاعد كافية متاحة لهذه الجلسة. |
| Occurrence is `closed`, `cancelled`, or has already started (`starts_at <= now`) | `409` | `invalid_state_transition` | This occurrence is no longer open for holds. / هذه الجلسة لم تعد متاحة للحجز المؤقت. |
| Same `Idempotency-Key` with different payload | `409` | `idempotency_key_reused` | This attempt has different details. / تختلف تفاصيل هذه المحاولة. |
| Same `Idempotency-Key` currently running | `409` | `idempotency_in_progress` | This attempt is in progress. / هذه المحاولة قيد التنفيذ. |
| Body exceeds 8192 bytes | `413` | `payload_too_large` | The request is too large. / حجم الطلب كبير جداً. |
| Non-JSON `Content-Type` on write | `415` | `unsupported_media_type` | Send JSON for this action. / أرسل الطلب بصيغة JSON. |
| Rate limit exceeded | `429` | `rate_limited` | Please wait before trying again. / يرجى الانتظار قبل المحاولة مجدداً. |
| Redis/DB lock outage | `503` | `service_unavailable` | Booking service is temporarily unavailable. / خدمة الحجز غير متاحة مؤقتاً. |
