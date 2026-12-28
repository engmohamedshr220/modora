# HTTP & Event Contracts: Confirm, Expire or Release Seats Atomically (P8.03)

**Feature**: `056-capacity-hold-lifecycle`  
**OpenAPI Version**: `3.1.0`  
**OpenAPI Delta**: `+2` paths (`102 -> 104`), `+2` operations (`136 -> 138`)

All responses include `Modora-Request-Id`, `Cache-Control: no-store`, and `Vary: Cookie, Accept-Language, Authorization, Modora-Workspace`. All error responses use RFC 9457 `application/problem+json` with bilingual `title`/`detail` according to `Accept-Language` (`en`, `ar`).

---

## 1. Endpoints & Operations

### 1.1 `POST /v1/capacity_bookings/{id}/confirm` (`confirmCapacityBooking`)
- **Auth**:
  - Session (`Modora-Workspace`, CSRF, `Origin`, `capacity_bookings:write` — `owner`, `receptionist`, `provider` within P6.02 `ActorScope`), OR
  - Bearer (`capacity:write`).
- **Entitlement**: `capacity_booking` (`403 entitlement_required` if disabled).
- **Headers**:
  - `If-Match`: optional exact `"v<version>"` (checked under lock -> `412 precondition_failed` if stale, `400 validation_error` field `"if_match"` if malformed or `"*"`).
  - `Idempotency-Key`: optional (max 255 chars; `operation="booking.capacity_bookings.confirm"`, `method="POST"`, `route=f"/v1/capacity_bookings/{booking_id}/confirm"`, payload `{"action": "confirm", "if_match": expected_etag}`).
- **Body**: `{}` (`Content-Type: application/json`, max 8192 bytes; extra keys rejected with `400 validation_error`).
- **Behavior**:
  - Enforces pre-transaction `_admit_write` (auth, RBAC/scope, Redis session write rate limiting, `capacity_booking` entitlement) BEFORE `If-Match` or body validation.
  - Inside `transaction.atomic()`, locks `Workspace` -> `Membership`/`ApiCredential` -> optional `IdempotencyRecord` -> `Occurrence` -> checks `ActorScope` (`404`) -> locks `CapacityBooking`.
  - Allowed ONLY when `status == "held"` AND `hold_expires_at > now`; otherwise fails with `409 invalid_state_transition` (leaving zero state changes or events).
  - Sets `status = "confirmed"`, `confirmed_at = now`, increments `CapacityBooking.version`, advances `updated_at`, leaves `Occurrence.reserved_quantity` unchanged, and atomically records `capacity_booking.confirmed` event + audit entry.
- **Response `200`**: `CapacityBooking` + updated `ETag: "v<version>"` (`Idempotent-Replayed: true` on replay).

### 1.2 `POST /v1/capacity_bookings/{id}/cancel` (`cancelCapacityBooking`)
- **Auth**: Same as `confirmCapacityBooking`.
- **Entitlement**: `capacity_booking`.
- **Headers**:
  - `If-Match`: optional exact `"v<version>"`.
  - `Idempotency-Key`: optional (`operation="booking.capacity_bookings.cancel"`, `method="POST"`, `route=f"/v1/capacity_bookings/{booking_id}/cancel"`, payload `{"action": "cancel", "if_match": expected_etag}`).
- **Body**: `{}` (`Content-Type: application/json`, max 8192 bytes; extra keys rejected with `400 validation_error`).
- **Behavior**:
  - Enforces pre-transaction `_admit_write` BEFORE `If-Match` or body validation.
  - Inside `transaction.atomic()`, locks `Workspace` -> `Membership`/`ApiCredential` -> optional `IdempotencyRecord` -> `Occurrence` -> checks `ActorScope` (`404`) -> locks `CapacityBooking`.
  - Allowed ONLY when `(status == "held" and hold_expires_at > now)` OR `status == "confirmed"`; otherwise fails with `409 invalid_state_transition`.
  - Atomically transitions `CapacityBooking` to `status = "cancelled"`, `cancelled_at = now`, `version += 1`, decrements `Occurrence.reserved_quantity -= booking.quantity` and increments `Occurrence.version += 1`, and records `capacity_booking.cancelled` (`previous_status: "held"|"confirmed"`) event + audit entry.
- **Response `200`**: `CapacityBooking` + updated `ETag: "v<version>"` (showing updated `occurrence_reserved_quantity` and `occurrence_remaining_capacity`; `Idempotent-Replayed: true` on replay).

---

## 2. Webhook Event Schemas (Minimal, PII-Free)

Added to `apps/integrations/domain/webhooks.py` (`ALLOWED_EVENT_TYPES`), completing the Capacity event family:
- `capacity_booking.confirmed` (version `1`)
- `capacity_booking.cancelled` (version `1`)
- `capacity_booking.expired` (version `1`)

All envelopes strictly exclude customer PII (`customer_name`, `email`, `phone`, `notes`) and occurrence free-text `title`.

### `capacity_booking.confirmed` `data`
```json
{
  "object": "capacity_booking",
  "id": "9b2c0000-0000-4000-8000-000000000001",
  "occurrence_id": "8a1b0000-0000-4000-8000-000000000001",
  "service_id": "3d4e0000-0000-4000-8000-000000000001",
  "location_id": "2c3d0000-0000-4000-8000-000000000001",
  "customer_id": "5c6d0000-0000-4000-8000-000000000001",
  "quantity": 3,
  "previous_status": "held",
  "status": "confirmed",
  "source": "dashboard",
  "hold_expires_at": "2027-02-10T07:15:00Z",
  "confirmed_at": "2027-02-10T07:05:00Z",
  "occurrence_total_capacity": 25,
  "occurrence_reserved_quantity": 3,
  "occurrence_remaining_capacity": 22,
  "branch_id": null,
  "department_id": null,
  "updated_at": "2027-02-10T07:05:00Z"
}
```

### `capacity_booking.cancelled` `data`
Same fields with `"previous_status": "held" | "confirmed"`, `"status": "cancelled"`, `"cancelled_at": "<utc_iso>"`, and decremented `occurrence_reserved_quantity` / incremented `occurrence_remaining_capacity`.

### `capacity_booking.expired` `data`
Emitted with `actor: {"type": "system", "id": "00000000-0000-0000-0000-000000000000"}` and `request_id: null`. Same `data` fields with `"previous_status": "held"`, `"status": "expired"`, `"expired_at": "<utc_iso>"`, and decremented `occurrence_reserved_quantity` / incremented `occurrence_remaining_capacity`.

---

## 3. Error Mapping (`application/problem+json`)

Extends [P8.02 error mapping](../055-capacity-holds/contracts/capacity-holds.md#4-error-mapping-applicationproblemjson) with:

| Condition | HTTP | `code` | Bilingual Detail (EN / AR) |
| --- | --- | --- | --- |
| Malformed or `"*"` `If-Match` header, non-empty JSON body on action, invalid `Idempotency-Key` | `400` | `validation_error` | Check the submitted fields. / تحقق من الحقول المدخلة. |
| Missing/expired/revoked session or Bearer token | `401` | `authentication_required` | Please sign in again. / يرجى تسجيل الدخول مجدداً. |
| Missing CSRF/Origin, mixed auth headers, missing `capacity:write` Bearer scope | `403` | `permission_denied` | This request is not permitted. / هذا الطلب غير مسموح. |
| `capacity_booking` entitlement disabled | `403` | `entitlement_required` | This module is not enabled for the workspace. / هذه الوحدة غير مفعلة لمساحة العمل. |
| Missing, foreign-workspace, out-of-scope booking, or archived staff org scope | `404` | `not_found` | Capacity booking or occurrence not found. / حجز السعة أو الجلسة المجدولة غير موجودة. |
| Confirming expired/confirmed/cancelled booking OR cancelling expired/already-cancelled/past-due booking | `409` | `invalid_state_transition` | This capacity booking cannot transition from its current status. / لا يمكن تغيير حالة حجز السعة هذا من حالته الحالية. |
| Stale `If-Match` version | `412` | `precondition_failed` | Reload and review the latest capacity booking. / أعد تحميل حجز السعة الأخير وراجعه. |
| Same `Idempotency-Key` with different payload | `409` | `idempotency_key_reused` | This attempt has different details. / تختلف تفاصيل هذه المحاولة. |
| Same `Idempotency-Key` currently running | `409` | `idempotency_in_progress` | This attempt is in progress. / هذه المحاولة قيد التنفيذ. |
| Rate limit exceeded | `429` | `rate_limited` | Please wait before trying again. / يرجى الانتظار قبل المحاولة مجدداً. |
| Redis/DB lock outage | `503` | `service_unavailable` | Booking service is temporarily unavailable. / خدمة الحجز غير متاحة مؤقتاً. |
