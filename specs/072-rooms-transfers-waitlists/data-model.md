# Data Model: Coordinate Rooms, Transfers and Waitlists (P13.03)

**Feature**: `072-rooms-transfers-waitlists`  
**Spec**: [spec.md](spec.md)

## Entities

### 1. `booking.AppointmentWaitlistEntry` *(New)*

Operational scheduling waitlist entry for a workspace customer awaiting an opening for a service at a location (optionally preferring a specific provider). Strict DDD: `customer_id`, `service_id`, `location_id`, `provider_id`, `branch_id`, `department_id`, and `promoted_appointment_id` are `UUIDField`s (validated via `customers`/`catalog` application interfaces, zero cross-app ORM FKs).

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUIDField(primary_key=True, default=uuid.uuid4, editable=False)` | Immutable PK |
| `workspace` | `ForeignKey("workspaces.Workspace", on_delete=models.PROTECT, related_name="appointment_waitlist_entries")` | Tenant scope |
| `customer_id` | `UUIDField()` | Validated via `apps/customers/application/capacity_customers.py:get_active_capacity_customer` |
| `service_id` | `UUIDField()` | Active service in workspace |
| `location_id` | `UUIDField()` | Active location in workspace |
| `provider_id` | `UUIDField(null=True, blank=True)` | Optional preferred active provider |
| `branch_id` | `UUIDField(null=True, blank=True)` | Copied from location at creation for O(1) `ActorScope` filtering |
| `department_id` | `UUIDField(null=True, blank=True)` | Copied from location at creation for O(1) `ActorScope` filtering |
| `preferred_start` | `DateTimeField()` | UTC window start |
| `preferred_end` | `DateTimeField()` | UTC window end (`> preferred_start`, max 30 days span) |
| `priority` | `CharField(max_length=16, choices=Priority.choices, default="normal")` | `normal` or `urgent` |
| `status` | `CharField(max_length=16, choices=Status.choices, default="waiting")` | `waiting`, `promoted`, `cancelled`, `expired` |
| `promoted_appointment_id` | `UUIDField(null=True, blank=True)` | Set atomically when promoted |
| `version` | `PositiveIntegerField(default=1)` | Optimistic concurrency (`ETag: "v<version>"`) |
| `created_at` | `DateTimeField()` | UTC creation instant |
| `updated_at` | `DateTimeField()` | UTC last-updated instant (`>= created_at`) |

#### Database Constraints (`apps/booking/migrations/0014_appointment_waitlist.py`)

- `CheckConstraint(condition=Q(status__in=["waiting", "promoted", "cancelled", "expired"]), name="booking_wl_valid_status")`
- `CheckConstraint(condition=Q(priority__in=["normal", "urgent"]), name="booking_wl_valid_priority")`
- `CheckConstraint(condition=Q(preferred_end__gt=F("preferred_start")), name="booking_wl_valid_window")`
- `CheckConstraint(condition=Q(version__gte=1), name="booking_wl_pos_version")`
- `CheckConstraint(condition=Q(updated_at__gte=F("created_at")), name="booking_wl_valid_ts")`
- `CheckConstraint(condition=(~Q(status="promoted") | Q(promoted_appointment_id__isnull=False)), name="booking_wl_promoted_has_appt")`

#### Database Indexes

- `Index(fields=["workspace", "created_at", "id"], name="booking_wl_ws_cur_idx")`
- `Index(fields=["workspace", "status", "location_id", "created_at", "id"], name="booking_wl_ws_loc_idx")`
- `Index(fields=["workspace", "branch_id", "department_id", "status"], name="booking_wl_ws_scope_idx")`

---

### 2. `workspaces.WorkspaceAuditEntry` *(Constraint Extension)*

Add `"appointment.transferred"` and `"waitlist.updated"` to `workspace_audit_valid_action` via `apps/workspaces/migrations/0021_org_coordination_audit.py`.

Forbidden audit keys: `name`, `display_name`, `description`, `email`, `phone`, `token`, `notes`, `customer_name`.

---

## Deadlock-Free Global Lock Ordering

1. **Appointment Transfer (`POST /v1/appointments/{id}/transfer`)**:
   - `Workspace` (+ `Membership` for session) -> `IdempotencyRecord` -> `Appointment.objects.select_for_update()` -> `locks.lock_shared_provider(acct_id)` for each distinct non-null `linked_account_id` of `(old_provider, new_provider)` acquired in **ascending `str(acct_id)` order**!
   - Sorting the shared-provider advisory locks guarantees zero deadlocks even when two concurrent transfers swap Provider A and Provider B in opposite directions across organizations!
2. **Waitlist Promote (`POST /v1/appointment_waitlist/{id}/promote`)**:
   - `Workspace` (+ `Membership` for session) -> `IdempotencyRecord` -> `AppointmentWaitlistEntry.objects.select_for_update()` -> `locks.lock_shared_provider(linked_account_id)` (if linked) -> `Appointment` + `AppointmentResource` create + `AppointmentWaitlistEntry` update (`status="promoted"`).
3. **Waitlist Cancel (`POST /v1/appointment_waitlist/{id}/cancel`)**:
   - `Workspace` (+ `Membership` for session) -> `IdempotencyRecord` -> `AppointmentWaitlistEntry.objects.select_for_update()`.
