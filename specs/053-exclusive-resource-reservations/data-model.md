# Data Model: Reserve Rooms, Courts or Equipment with Required Providers (P7.02)

**Feature**: `053-exclusive-resource-reservations`  
**Owner Modules**: `apps/booking` (`AppointmentResource`, `Appointment` occupancy index), `apps/catalog` (read-only batched selector `get_resources_by_ids` in `application/resources.py` — zero catalog schema changes)

## 1. Persistence Changes in `apps/booking/models.py`

**Migration**: `apps/booking/migrations/0010_appointment_resources.py`

### 1.1 `AppointmentResource` (New Model)

Strict-DDD join entity owned by `apps/booking`. References `catalog.BookableResource` strictly by `UUIDField` (`resource_id`) — zero cross-app ORM ForeignKey or `BookableResource` import inside `apps/booking`.

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField(primary_key=True, default=uuid4, editable=False)` | Opaque UUID |
| `workspace` | `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)` | Owning tenant workspace (must equal `appointment.workspace_id`) |
| `appointment` | `ForeignKey(Appointment, on_delete=models.PROTECT, related_name="resource_links")` | Owning `Appointment` |
| `resource_id` | `UUIDField()` | Opaque UUID of an active same-workspace, same-location `catalog.BookableResource` validated via `get_active_resources_for_booking` |

**PostgreSQL Constraints & Indexes:**
- `booking_appt_res_unique`: `UniqueConstraint(fields=("appointment", "resource_id"), name="booking_appt_res_unique")`
- `booking_appt_res_ws_res_idx`: `Index(fields=("workspace", "resource_id", "appointment"), name="booking_appt_res_ws_res_idx")`

### 1.2 `Appointment` (New Composite Index)

Add one composite index on `Appointment` so workspace-scoped resource occupancy joins scan only the active time window instead of full appointment history:
- `booking_appt_ws_occ_idx`: `Index(fields=("workspace", "occupied_start", "id"), name="booking_appt_ws_occ_idx")`

**Zero changes** to existing `Appointment` columns or existing check constraints (100% backward compatible with all existing P4–P6 rows and migrations).

---

## 2. Single Source of Truth for Occupancy & Automatic Release

`AppointmentResource` intentionally stores **NO duplicated timestamps or status columns**. Instead, `Appointment.(status, approval_expires_at, occupied_start, occupied_end)` remains the single source of truth:

- **Consuming resource & provider availability**:
  - `status IN ('confirmed', 'checked_in')`, OR
  - `status = 'requested' AND approval_expires_at > now`
- **Released (non-consuming)**:
  - `status IN ('cancelled', 'declined', 'expired', 'completed', 'no_show')`, OR
  - `status = 'requested' AND approval_expires_at <= now`

**Resource Occupancy Query (`occupied_resource_intervals` in `apps/booking/application/availability.py`)**:
```python
def occupied_resource_intervals(
    workspace_id, resource_ids, start, end, now, *, exclude_appointment_id=None
):
    if not resource_ids:
        return iter(())
    base_filter = Q(
        Q(status__in=(Appointment.Status.CONFIRMED, Appointment.Status.CHECKED_IN))
        | Q(status=Appointment.Status.REQUESTED, approval_expires_at__gt=now),
        occupied_start__gt=start - MAX_OCCUPIED_SPAN,
        occupied_start__lt=end,
        occupied_end__gt=start,
    )
    queryset = Appointment.objects.filter(
        base_filter,
        workspace_id=workspace_id,
        resource_links__resource_id__in=resource_ids,
    ).distinct()
    if exclude_appointment_id is not None:
        queryset = queryset.exclude(pk=exclude_appointment_id)
    return (
        queryset.order_by("occupied_start", "occupied_end")
        .values_list("occupied_start", "occupied_end")
        .iterator(chunk_size=128)
    )
```

---

## 3. Pure Domain Interval Coalescing (`apps/booking/domain/resources.py`)

Because `available_slots()` in `apps/booking/domain/availability.py` consumes a sorted stream of half-open `[start, end)` occupied intervals and multiple resources + provider may have overlapping or nested intervals (e.g., Provider `[10:00, 10:30)` and Resource `[10:15, 11:00)`), `merge_occupied_intervals(*streams)` merges all streams via `heapq.merge` and coalesces overlapping/adjacent intervals (`next_start <= cur_end`) into strictly disjoint, monotonically increasing `(start, end)` tuples:

```python
def merge_occupied_intervals(*streams):
    merged = heapq.merge(*streams, key=lambda pair: (pair[0], pair[1]))
    current = next(merged, None)
    if current is None:
        return
    cur_start, cur_end = current
    for next_start, next_end in merged:
        if next_start <= cur_end:
            if next_end > cur_end:
                cur_end = next_end
        else:
            yield (cur_start, cur_end)
            cur_start, cur_end = next_start, next_end
    yield (cur_start, cur_end)
```

---

## 4. Cross-Module Read Interface (`apps/catalog/application/resources.py`)

- **Existing (P7.01)**: `get_active_resources_for_booking(workspace_id, location_id, resource_ids) -> tuple[BookableResourceInfo, ...]`
  - Used by `AvailabilityService`, `ReservationService`, and `RescheduleService` to verify every requested `resource_id` exists in `workspace_id`, is situated at `location_id`, is `status="active"`, and passes `scope_allows_target(auth_scope, branch_id=res.branch_id, department_id=res.department_id)`.
- **New (P7.02, read-only)**: `get_resources_by_ids(workspace_id: UUID, resource_ids: Sequence[UUID]) -> dict[UUID, BookableResourceInfo]`
  - Fetches any status (`active`, `inactive`, `archived`) in one query (`WHERE workspace_id = %s AND id IN (...)`) so `CalendarService` can display historical resource labels (`id`, `code`, `resource_type`, `name`) in a single batched query (0 queries when page has no attached resources, 1 batched query when present -> O(1) total queries `<= 6`).

---

## 5. Deterministic Concurrency & Lock Ordering

Every mutating path in `apps/booking` and `apps/catalog` follows one global lock hierarchy (zero deadlock cycles):

1. `PostgresLocks().set_timeout()` (`SET LOCAL lock_timeout = '2s'`)
2. `Workspace` row lock (`owner_membership_for(..., lock=True)` or `lock_workspace(workspace_id)`) — serializes all intra-workspace reservations, reschedules, cancellations, and resource status transitions!
3. Actor row lock (`Membership` or `ApiCredential` via `require_active_credential(..., lock=True)`)
4. Entitlement check: `require_module_access(workspace_id, APPOINTMENT_BOOKING)` + (when `resource_ids` non-empty) `require_module_access(workspace_id, RESOURCE_MANAGEMENT)`
5. Target `Appointment` row lock (on reschedule/cancel/decide/outcome)
6. Leaf PostgreSQL advisory lock (`locks.lock_shared_provider(linked_account_id)`) if the provider has a cross-workspace `linked_account_id`
7. Validate active resources via `get_active_resources_for_booking(...)` + `scope_allows_target(...)`
8. Compute slot availability across coalesced `(provider_occupied, resource_occupied)` intervals
9. Write `Appointment` + `AppointmentResource.objects.bulk_create(...)` + `record_event(...)` + `enqueue_appointment_notification(...)` inside the same `transaction.atomic()` block. Any failure rolls back everything atomically.

---

## 6. Entitlement & Scope Matrix

| Operation | `resource_ids` / `resource_id` | Required Entitlements | Resource Scope Rule |
| --- | --- | --- | --- |
| `GET /v1/appointment_availability` | Omitted | `appointment_booking` | Offering's `location` in `ActorScope` |
| `GET /v1/appointment_availability` | Non-empty (`1..10`) | `appointment_booking` + `resource_management` | Offering's `location` AND every resource `(branch_id, department_id)` in `ActorScope`, active, at offering's `location_id` (else `404`) |
| `POST /v1/appointments` | Omitted or `[]` | `appointment_booking` | Offering's `location` in `ActorScope` |
| `POST /v1/appointments` | Non-empty (`1..10`) | `appointment_booking` + `resource_management` | Same as above; any conflict -> `409 booking_conflict`, full rollback |
| `POST /v1/appointments/{id}/reschedule` | Omitted (existing `[]`) | `appointment_booking` | Existing appointment's `location` in `ActorScope` |
| `POST /v1/appointments/{id}/reschedule` | Omitted (existing non-empty) | `appointment_booking` + `resource_management` | Existing attached resources re-verified active at `appointment.location_id` (if inactive/archived -> `409 booking_conflict`) |
| `POST /v1/appointments/{id}/reschedule` | Explicit non-empty (`1..10`) | `appointment_booking` + `resource_management` | New resources verified active, at `appointment.location_id`, in `ActorScope` (else `404`), conflict-free excluding `appointment.pk` (else `409`) |
| `POST /v1/appointments/{id}/reschedule` | Explicit `[]` | `appointment_booking` | Detaches existing resources atomically when moving to new slot |
| `GET /v1/appointments` / `GET /v1/appointment_calendar` | `resource_id` omitted | `appointment_booking` | Filtered by `scope_location_filter(auth_scope, prefix="location__")` |
| `GET /v1/appointments` / `GET /v1/appointment_calendar` | `resource_id` provided | `appointment_booking` + `resource_management` | Same `ActorScope` filter + `resource_links__resource_id=resource_id` |
| `GET /v1/appointments/{id}` / `cancel` / `confirm` / `decline` / outcomes | Any | `appointment_booking` | Existing appointment's `location` in `ActorScope` (operators can always inspect/cancel/complete even if `resource_management` was later disabled) |
