# Data Model: Confirm, Expire or Release Seats Atomically (P8.03)

**Feature**: `056-capacity-hold-lifecycle`  
**Owner Modules**: `apps/booking` (occurrence release cutoff and hold expiry index), `apps/workspaces` (`WorkspaceAuditEntry` action constraint), `apps/integrations` (webhook `ALLOWED_EVENT_TYPES`)

---

## 1. Booking schema

P8.02 already defined the full P8.03-ready schema on `CapacityBooking` (`apps/booking/migrations/0012_capacity_booking.py`):
- `status`: `"held"`, `"confirmed"`, `"expired"`, `"cancelled"`
- `hold_expires_at`, `confirmed_at`, `cancelled_at`, `expired_at`
- `booking_cap_status_shape`: enforces exact timestamp invariants for all 4 statuses:
  - `confirmed`: `confirmed_at IS NOT NULL`, `cancelled_at IS NULL`, `expired_at IS NULL`
  - `cancelled`: `cancelled_at IS NOT NULL`, `expired_at IS NULL`
  - `expired`: `expired_at IS NOT NULL`, `confirmed_at IS NULL`, `cancelled_at IS NULL`
- `booking_cap_due_expiry_idx`: partial index `(status, hold_expires_at, id) WHERE status = 'held'` backing the 30s Celery Beat sweep.

Migration `0015_capacity_release_watermark` adds the nullable `Occurrence.capacity_released_through` and the partial `booking_cap_occ_expiry_idx` on `(workspace, occurrence, hold_expires_at, id)` for held rows. Existing occurrences start with a null cutoff. While a cutoff exists, each confirmed booking and each held booking expiring after the cutoff consumes seats. The occurrence row lock protects the counter and cutoff together.

---

## 2. Entity Update in `apps/workspaces/models.py`

### 2.1 `WorkspaceAuditEntry` (Migration `apps/workspaces/migrations/0012_capacity_booking_lifecycle_audit.py`)

Expand `workspace_audit_valid_action` check constraint to include the 3 new lifecycle audit actions (all `<= 32` chars):
- `capacity_booking.confirmed` (26 chars)
- `capacity_booking.cancelled` (26 chars)
- `capacity_booking.expired` (24 chars)

**Audit `changed_fields` shapes (strictly PII-free; excludes `full_name`, `customer_name`, `title`, `name`, `email`, `phone`, `notes`, `token`):**
```json
{
  "capacity_booking_id": "<uuid>",
  "occurrence_id": "<uuid>",
  "service_id": "<uuid>",
  "location_id": "<uuid>",
  "customer_id": "<uuid>",
  "quantity": 3,
  "previous_status": "held",
  "status": "confirmed",
  "source": "dashboard",
  "hold_expires_at": "2027-02-10T07:15:00Z",
  "confirmed_at": "2027-02-10T07:05:00Z",
  "cancelled_at": null,
  "expired_at": null,
  "occurrence_total_capacity": 25,
  "occurrence_reserved_quantity": 3,
  "branch_id": null,
  "department_id": null,
  "actor_type": "member"
}
```
- `actor_membership_id`:
  - `member` -> `scope.membership_id`
  - `api_credential` -> `credential_id`
  - `system` (expiry) -> `UUID("00000000-0000-0000-0000-000000000000")` (`SYSTEM_ACTOR_ID`)

---

## 3. Complete `CapacityBooking` State Machine & Capacity Effects

```mermaid
stateDiagram-v2
    [*] --> held : P8.02 POST /v1/capacity_bookings (Occurrence.reserved_quantity += qty)
    held --> confirmed : P8.03 POST /confirm (requires hold_expires_at > now; reserved_quantity unchanged)
    held --> cancelled : P8.03 POST /cancel (requires hold_expires_at > now; reserved_quantity -= qty ONCE)
    held --> expired : P8.03 lazy expiry or Celery sweep (requires hold_expires_at <= now; reserved_quantity -= qty ONCE)
    confirmed --> cancelled : P8.03 POST /cancel (reserved_quantity -= qty ONCE)
    cancelled --> [*]
    expired --> [*]
```

| Current State | `confirm` | `cancel` | `expire` (lazy / sweep) |
| --- | --- | --- | --- |
| `held` (`hold_expires_at > now`) | `held -> confirmed` (`confirmed_at=now`, `booking.version+=1`, `Occurrence.reserved_quantity` unchanged) | `held -> cancelled` (`cancelled_at=now`, `booking.version+=1`, `Occurrence.reserved_quantity -= qty`, `Occurrence.version+=1`) | Not due (skipped) |
| `held` (`hold_expires_at <= now`) | `409 invalid_state_transition` | `409 invalid_state_transition` | `held -> expired` (`expired_at=now`, `booking.version+=1`, `Occurrence.reserved_quantity -= qty`, `Occurrence.version+=1`) |
| `confirmed` | `409 invalid_state_transition` | `confirmed -> cancelled` (`cancelled_at=now`, `booking.version+=1`, `Occurrence.reserved_quantity -= qty`, `Occurrence.version+=1`) | Never expired (skipped) |
| `cancelled` | `409 invalid_state_transition` | `409 invalid_state_transition` | Terminal (skipped) |
| `expired` | `409 invalid_state_transition` | `409 invalid_state_transition` | Terminal (skipped) |

Notice that at any instant `now`, the preconditions for `confirm`/`cancel` (`hold_expires_at > now`) and `expire` (`hold_expires_at <= now`) on a `held` booking are **strictly mutually exclusive**.

---

## 4. Global Deadlock-Free Lock Ordering

Every mutating capacity transaction across `OccurrenceService`, `CapacityBookingService`, and `CapacityHoldExpiryService` acquires PostgreSQL row locks in the **exact same strict partial order**:

1. `SET LOCAL lock_timeout` (`PostgresLocks.set_timeout()`)
2. `Workspace` (`lock_workspace` / `authorize_scoped(..., lock=True)`) *(for authenticated API calls)*
3. `Membership` or `ApiCredential` (`authorize_scoped(..., lock=True)`) *(for authenticated API calls; always BEFORE `IdempotencyRecord` so revoked callers cannot replay!)*
4. `IdempotencyRecord` (`IdempotencyService.run_atomic`) *(when `Idempotency-Key` is provided)*
5. `Occurrence` (`lock_occurrence_for_capacity(workspace_id, occurrence_id)` — `SELECT ... FOR UPDATE`)
6. `CapacityBooking` (`SELECT ... FOR UPDATE ORDER BY id ASC`)

### Guarded Conditional Updates (Defense-in-Depth)

- **`confirm`**:
  ```python
  updated = CapacityBooking.objects.filter(
      pk=booking.pk,
      workspace_id=workspace_id,
      status=CapacityBooking.Status.HELD,
      hold_expires_at__gt=now,
      version=booking.version,
  ).update(
      status=CapacityBooking.Status.CONFIRMED,
      confirmed_at=now,
      version=F("version") + 1,
      updated_at=next_updated_at,
  )
  ```
- **`cancel`**:
  ```python
  updated_booking = CapacityBooking.objects.filter(
      pk=booking.pk,
      workspace_id=workspace_id,
      status=previous_status,
      version=booking.version,
  ).update(
      status=CapacityBooking.Status.CANCELLED,
      cancelled_at=now,
      version=F("version") + 1,
      updated_at=next_booking_updated_at,
  )
  updated_occ = Occurrence.objects.filter(
      pk=occurrence.pk,
      workspace_id=workspace_id,
      reserved_quantity__gte=booking.quantity,
  ).update(
      reserved_quantity=F("reserved_quantity") - booking.quantity,
      version=F("version") + 1,
      updated_at=next_occ_updated_at,
  )
  ```
- **`expire_due_holds_for_occurrence`**:
  - Locks up to `batch_size + 1` due rows ordered by expiry and ID under the already-held `Occurrence` lock. The extra row identifies a backlog.
  - Guarded update on each due `CapacityBooking` (`status="held", hold_expires_at__lte=now, version=row.version` -> `status="expired", expired_at=now, version=F("version")+1, updated_at=next_updated_at`).
  - A backlog triggers one indexed sum over newly due rows. The sum reads at most `reserved_quantity + 1` rows because every unaccounted hold consumes at least one seat. A guarded `Occurrence` update releases their seats and saves the cutoff atomically. The cutoff is cleared when no due rows remain.
  - Emits one `capacity_booking.expired` event + one `capacity_booking.expired` audit entry per expired booking inside the same transaction (`actor_type="system"`, `actor_id=SYSTEM_ACTOR_ID`, `request_id=None`).

---

## 5. Bounded Celery Beat Expiry Sweep

- **Task name**: `booking.sweep_expired_capacity_holds` (`apps/booking/tasks.py`)
- **Schedule**: Every `30.0` seconds (`options: {"expires": 28}`) in `modora/settings.py` (`CELERY_BEAT_SCHEDULE["booking-capacity-hold-expiry-sweep"]`).
- **Execution pattern**:
  - Reads up to `batch_size = 50` due `(workspace_id, occurrence_id)` rows using partial index `booking_cap_due_expiry_idx`, deduplicates occurrence IDs, and processes **each occurrence in its own short `transaction.atomic()`** via `lock_occurrence_for_capacity` + `expire_due_holds_for_occurrence`.
  - Repeats up to `max_batches = 10` per sweep invocation (bounded memory & wall time; never holds long cross-occurrence locks).
  - Returns total expired booking count (for testability and observability).
