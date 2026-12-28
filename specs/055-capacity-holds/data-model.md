# Data Model: Reserve Quantities with Expiring Holds (P8.02)

**Feature**: `055-capacity-holds`  
**Owner Modules**: `apps/booking` (`CapacityBooking`, locking/updating `Occurrence`), `apps/workspaces` (`WorkspaceAuditEntry` action constraint; zero entitlement schema change), `apps/integrations` (webhook `ALLOWED_EVENT_TYPES`; zero `ApiCredential` schema change), `apps/customers` (read-only application DTO selectors; zero customer schema change)

---

## 1. New Entity in `apps/booking/models.py`

### 1.1 `CapacityBooking` (Migration `apps/booking/migrations/0012_capacity_booking.py`)

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField(primary_key=True, default=uuid4, editable=False)` | Opaque UUID |
| `workspace` | `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="capacity_bookings")` | Owning tenant workspace |
| `occurrence` | `ForeignKey(Occurrence, on_delete=models.PROTECT, related_name="capacity_bookings")` | Same-app FK to `booking.Occurrence` (same workspace enforced in application service) |
| `customer_id` | `UUIDField()` | Strict DDD UUID reference to active same-workspace `customers.Customer` (NO cross-app ORM FK; validated via `apps/customers/application/capacity_customers.py`) |
| `quantity` | `PositiveIntegerField()` | Reserved seats (`1 <= quantity <= 100000`) |
| `status` | `CharField(max_length=16, choices=Status, default=Status.HELD)` | `"held"`, `"confirmed"`, `"expired"`, `"cancelled"` (starts at `"held"` in P8.02; P8.03 transitions to `confirmed`/`expired`/`cancelled`) |
| `source` | `CharField(max_length=16, choices=Source)` | `"dashboard"`, `"api"`, or `"public"` |
| `hold_expires_at` | `DateTimeField(null=True, blank=True)` | UTC hold expiry instant (non-null & `> created_at` when `status == "held"`, clamped `<= occurrence.starts_at`) |
| `confirmed_at` | `DateTimeField(null=True, blank=True)` | UTC confirmation instant (null in P8.02; populated in P8.03) |
| `cancelled_at` | `DateTimeField(null=True, blank=True)` | UTC release/cancellation instant (null in P8.02; populated in P8.03) |
| `expired_at` | `DateTimeField(null=True, blank=True)` | UTC expiry instant (null in P8.02; populated in P8.03) |
| `version` | `PositiveIntegerField(default=1)` | Monotonic integer driving `ETag: "v<version>"` |
| `created_at` | `DateTimeField()` | UTC creation instant |
| `updated_at` | `DateTimeField()` | UTC monotonic update instant (`>= created_at`) |

**PostgreSQL Constraints:**
- `booking_cap_valid_status`:
  ```python
  models.CheckConstraint(
      condition=Q(status__in=("held", "confirmed", "expired", "cancelled")),
      name="booking_cap_valid_status",
  )
  ```
- `booking_cap_valid_source`:
  ```python
  models.CheckConstraint(
      condition=Q(source__in=("dashboard", "api", "public")),
      name="booking_cap_valid_source",
  )
  ```
- `booking_cap_positive_quantity`:
  ```python
  models.CheckConstraint(
      condition=Q(quantity__gte=1, quantity__lte=100000),
      name="booking_cap_positive_quantity",
  )
  ```
- `booking_cap_status_shape`:
  ```python
  models.CheckConstraint(
      condition=(
          Q(
              status="held",
              hold_expires_at__isnull=False,
              hold_expires_at__gt=F("created_at"),
              confirmed_at__isnull=True,
              cancelled_at__isnull=True,
              expired_at__isnull=True,
          )
          | Q(
              status="confirmed",
              confirmed_at__isnull=False,
              cancelled_at__isnull=True,
              expired_at__isnull=True,
          )
          | Q(
              status="cancelled",
              cancelled_at__isnull=False,
              expired_at__isnull=True,
          )
          | Q(
              status="expired",
              expired_at__isnull=False,
              confirmed_at__isnull=True,
              cancelled_at__isnull=True,
          )
      ),
      name="booking_cap_status_shape",
  )
  ```
- `booking_cap_positive_version`:
  ```python
  models.CheckConstraint(
      condition=Q(version__gte=1),
      name="booking_cap_positive_version",
  )
  ```
- `booking_cap_valid_timestamps`:
  ```python
  models.CheckConstraint(
      condition=Q(updated_at__gte=F("created_at")),
      name="booking_cap_valid_timestamps",
  )
  ```

**PostgreSQL Indexes:**
- `booking_cap_ws_cursor_idx`: `Index(fields=("workspace", "created_at", "id"), name="booking_cap_ws_cursor_idx")`
- `booking_cap_ws_occ_idx`: `Index(fields=("workspace", "occurrence", "status", "created_at", "id"), name="booking_cap_ws_occ_idx")`
- `booking_cap_ws_cust_idx`: `Index(fields=("workspace", "customer_id", "created_at", "id"), name="booking_cap_ws_cust_idx")`
- `booking_cap_due_expiry_idx`: `Index(fields=("status", "hold_expires_at", "id"), condition=Q(status="held"), name="booking_cap_due_expiry_idx")` *(partial index ready for P8.03 hold expiry sweep)*

**Migration Dependencies:** `("booking", "0011_capacity_occurrence")` and `("workspaces", "0011_capacity_booking_audit")`.

---

## 2. Entity Update in `apps/workspaces/models.py`

### 2.1 `WorkspaceAuditEntry` (Migration `apps/workspaces/migrations/0011_capacity_booking_audit.py`)

Expand `workspace_audit_valid_action` check constraint to add:
- `capacity_booking.held` (21 chars `<= 32` chars)

**Audit `changed_fields` shape (strictly PII-free; excludes `full_name`, `customer_name`, `title`, `name`, `email`, `phone`, `notes`, `token`):**
```json
{
  "capacity_booking_id": "<uuid>",
  "occurrence_id": "<uuid>",
  "service_id": "<uuid>",
  "location_id": "<uuid>",
  "customer_id": "<uuid>",
  "quantity": 3,
  "status": "held",
  "source": "dashboard",
  "hold_expires_at": "2027-02-10T07:15:00Z",
  "occurrence_total_capacity": 25,
  "occurrence_reserved_quantity": 3,
  "branch_id": null,
  "department_id": null,
  "actor_type": "member"
}
```
- `actor_membership_id`: stores `scope.membership_id` for session member calls and `credential_id` for Bearer credential calls.

---

## 3. State Machine & Capacity Invariants

### 3.1 `CapacityBooking` Lifecycle (P8.02 creates `held`; P8.03 adds transitions)

```mermaid
stateDiagram-v2
    [*] --> held : P8.02 POST /v1/capacity_bookings (consumes Occurrence.reserved_quantity += qty)
    held --> confirmed : P8.03 confirm before hold_expires_at
    held --> expired : P8.03 expiry sweep / lazy release (releases reserved_quantity -= qty once)
    held --> cancelled : P8.03 manual release (releases reserved_quantity -= qty once)
    confirmed --> cancelled : P8.03 cancel (releases reserved_quantity -= qty once)
    expired --> [*]
    cancelled --> [*]
```

### 3.2 Hold TTL & Expiry Clamping Rule

- `DEFAULT_HOLD_TTL_MINUTES = 15`, `MIN_HOLD_TTL_MINUTES = 1`, `MAX_HOLD_TTL_MINUTES = 1440`.
- Given transaction UTC timestamp `now`, `hold_ttl_minutes`, and `occurrence.starts_at`:
  - Require `occurrence.starts_at > now` (otherwise reject with `409 invalid_state_transition`).
  - Compute `hold_expires_at = min(now + timedelta(minutes=hold_ttl_minutes), occurrence.starts_at)`.
  - Guarantees `created_at < hold_expires_at <= occurrence.starts_at`.

### 3.3 `Occurrence` Capacity & Version Coupling

When a hold of `quantity` commits on `Occurrence`:
- `Occurrence.reserved_quantity` increases atomically by `quantity` (`reserved_quantity + quantity <= total_capacity`).
- `Occurrence.version` increments by `1` and `Occurrence.updated_at` advances monotonically (`max(now, previous + 1µs)`), ensuring concurrent `PATCH /v1/occurrences/{id}` callers holding a pre-hold `If-Match` receive `412 precondition_failed` rather than overwriting against stale seat counts.

---

## 4. `ActorScope` Visibility Matrix (P6.02 Reuse)

Evaluated via `apps/workspaces/application/permissions.py`: `resolve_membership_scope`, `scope_location_filter(scope, prefix="occurrence__")`, and `scope_allows_target(scope, branch_id=occ.branch_id, department_id=occ.department_id)`:

| Actor | `GET /v1/capacity_bookings` | `GET /v1/capacity_bookings/{id}` | `POST /v1/capacity_bookings` |
| --- | --- | --- | --- |
| `owner` (active) | All workspace bookings | Any workspace booking | Any in-workspace scheduled occurrence |
| Unscoped `receptionist` / `provider` (`None, None`) | All workspace bookings | Any workspace booking | Any in-workspace scheduled occurrence |
| Branch-scoped staff (`B1, None`) | Bookings where `occurrence.branch_id == B1` | `occurrence.branch_id == B1` -> `200`; else `404` | Only occurrences where `branch_id == B1`; else `404` |
| Dept-scoped staff (`B1, D1`) | Bookings where `occurrence.branch_id == B1, department_id == D1` | Exact match -> `200`; else `404` | Only occurrences where `(branch_id, department_id) == (B1, D1)`; else `404` |
| Staff whose branch/dept is `archived` | Fail-closed `404 not_found` | Fail-closed `404 not_found` | Fail-closed `404 not_found` |
| Bearer (`capacity:read`) | All workspace bookings | Any workspace booking | `403 permission_denied` |
| Bearer (`capacity:write`) | `403 permission_denied` | `403 permission_denied` | Allowed |
| Bearer (other scopes e.g. `appointments:write`) | `403 permission_denied` | `403 permission_denied` | `403 permission_denied` |

---

## 5. Deterministic Locking & Authority Ordering

1. **Pre-transaction admission (authority & entitlement BEFORE validation)**:
   - `self.authority.authorize_scoped(actor, workspace_id, WRITE_CAPACITY_BOOKINGS, write=True, lock=False, credential_scope=CAPACITY_WRITE)` (checks auth, active membership/RBAC or Bearer scope, AND Redis session write rate limiting).
   - `require_module_access(workspace_id, CAPACITY_BOOKING)` (`403 entitlement_required`).
   - Then validate `Idempotency-Key` presence/syntax and request body fields (`400 validation_error`).
2. **Atomic write transaction lock order** (deadlock-free with `OccurrenceService` and revocation-safe):
   1. `with transaction.atomic():`
   2. `self.locks.set_timeout()` (`SET LOCAL lock_timeout`)
   3. `self.authority.authorize_scoped(actor, workspace_id, WRITE_CAPACITY_BOOKINGS, write=True, lock=True, credential_scope=CAPACITY_WRITE)` — locks `Workspace`, then `Membership` (session) or `ApiCredential` (Bearer)
   4. `require_module_access(workspace_id, CAPACITY_BOOKING)`
   5. `self.idempotency.run_atomic(scope, idempotency_key, canonical_payload, _apply)` (revoked callers are rejected in step 3 BEFORE any replay!)
   6. Inside `_apply()`:
      - `occurrence = lock_occurrence_for_capacity(workspace_id, occurrence_id)` (`SELECT ... FOR UPDATE`)
      - Check `occurrence is not None` and `scope_allows_target(auth_scope, branch_id=occurrence.branch_id, department_id=occurrence.department_id)` -> else `404 not_found`
      - Validate `customer = get_active_capacity_customer(workspace_id, customer_id)` -> else `400 validation_error` (`customer_id`)
      - Check `occurrence.status == "scheduled"` and `occurrence.starts_at > now` -> else `409 invalid_state_transition`
      - Conditional atomic `Occurrence` update (`reserved_quantity <= total_capacity - quantity`, incrementing `reserved_quantity` and `version`) -> if `updated != 1`, raise `CapacityExhausted` (`409 capacity_exhausted`)
      - Create `CapacityBooking` (`status="held"`, `hold_expires_at = min(now + ttl, occurrence.starts_at)`)
      - Record `record_capacity_booking_event(...)` + `record_capacity_booking_audit(...)` inside the same transaction.

---

## 6. Strict-DDD Customer Read Contract (`apps/customers/application/capacity_customers.py`)

```python
@dataclass(frozen=True)
class CapacityCustomerInfo:
    id: UUID
    workspace_id: UUID
    full_name: str
    is_active: bool


def get_active_capacity_customer(
    workspace_id: UUID, customer_id: UUID
) -> CapacityCustomerInfo | None:
    """Return active customer info if customer belongs to workspace_id and is_active=True."""


def get_capacity_customer_map(
    workspace_id: UUID, customer_ids: Sequence[UUID]
) -> dict[UUID, CapacityCustomerInfo]:
    """O(1) single-query batched lookup for customer display names across a page of capacity bookings."""
```
