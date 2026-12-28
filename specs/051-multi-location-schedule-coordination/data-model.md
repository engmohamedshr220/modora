# Data Model: Coordinate Schedules Across Authorized Locations (P6.03)

**Feature**: `051-multi-location-schedule-coordination`  
**Affected Modules**: `apps/catalog` (`Provider`), `apps/booking` (`Appointment` index)

## 1. Entity Changes

### 1.1 `catalog.Provider` (`apps/catalog/models.py`)

Additive internal linkage field preserving strict DDD (zero cross-app ORM ForeignKeys to `identity.PlatformAccount`):

| New Field | Type | Constraints / Notes |
| --- | --- | --- |
| `linked_account_id` | `UUIDField(null=True, blank=True)` | Internal platform account UUID resolved via `apps.workspaces.application.permissions.membership_account_id(workspace_id, membership_id)`. Null whenever `membership_id` is null. **Never exposed in API responses or events.** |

**New PostgreSQL Constraint & Partial Index:**
- `catalog_prov_linked_requires_member`:
  ```python
  models.CheckConstraint(
      condition=models.Q(linked_account_id__isnull=True) | models.Q(membership_id__isnull=False),
      name="catalog_prov_linked_requires_member",
  )
  ```
- `catalog_prov_linked_acct_idx`:
  ```python
  models.Index(
      fields=["linked_account_id"],
      condition=models.Q(linked_account_id__isnull=False),
      name="catalog_prov_linked_acct_idx",
  )
  ```

### 1.2 `booking.Appointment` (`apps/booking/models.py`)

Additive index supporting fast cross-workspace shared-provider occupied-interval lookup (`provider_id__in=shared_provider_ids`):

- `booking_appt_prov_occ_idx`:
  ```python
  models.Index(
      fields=("provider", "occupied_start"),
      name="booking_appt_prov_occ_idx",
  )
  ```

---

## 2. Migrations Plan

1. `apps/catalog/migrations/0008_provider_linked_account.py` (depends on `("catalog", "0007_location_branch_department")` and `("workspaces", "0008_branches_departments_and_scopes")`):
   - Add nullable `linked_account_id` `UUIDField` to `Provider`.
   - `RunPython` forward backfill: for every existing `Provider` with `membership_id__isnull=False`, look up `workspaces.Membership(pk=provider.membership_id, workspace_id=provider.workspace_id).user_id` via historical `apps.get_model` and persist `linked_account_id` (reverse: `RunPython.noop`).
   - Add `catalog_prov_linked_requires_member` check constraint and `catalog_prov_linked_acct_idx` partial index.
2. `apps/booking/migrations/0009_appointment_provider_occupancy_index.py` (depends on `("booking", "0008_appointment_notifications")`):
   - Add `booking_appt_prov_occ_idx` index on `Appointment(provider, occupied_start)`.

---

## 3. Cross-Tenant Shared-Provider Lock Protocol (Deadlock-Free Proof)

### Lock Acquisition Order (Strictly Acyclic)
1. `auth_user` (session writes only, via `locked_account_id` / `locked_booking_account`)
2. `workspaces_workspace` (caller's single workspace via `select_for_update()`)
3. `workspaces_membership` (actor membership in caller's workspace)
4. `integrations_idempotencyrecord` (via `IdempotencyService.run_atomic`)
5. **Leaf Lock — Shared Provider Advisory Lock**:
   - Computed in `apps/catalog/infrastructure/locks.py:shared_provider_lock_id(account_id)`:
     ```python
     def shared_provider_lock_id(account_id) -> int:
         digest = hashlib.sha256(f"modora:booking.shared_provider:{account_id}".encode()).digest()
         return int.from_bytes(digest[:8], "big", signed=True)
     ```
   - Executed via `SELECT pg_advisory_xact_lock(%s)` under `SET LOCAL lock_timeout = '2s'`.
   - Acquired ONLY when `linked_account_id is not None`, strictly AFTER Steps 1–4 and BEFORE `reservation_slot(...)` in:
     - `ReservationService.create` (`apps/booking/application/reservations.py`)
     - `PublicBookingService.create` (`apps/booking/application/public_booking.py`)
     - `RescheduleService.reschedule` (`apps/booking/application/rescheduling.py`)
     - `PublicRescheduleService.reschedule` (`apps/booking/application/rescheduling.py`)
6. No second `Workspace` lock or `auth_user` lock is EVER acquired while holding `pg_advisory_xact_lock(shared_provider_lock_id)`.

### Serialization Guarantee on PostgreSQL (`READ COMMITTED`)
- Two concurrent transactions booking the same person (`account_id = U1`) in Workspace A (`P1`) and Workspace B (`P2`):
  - TX1 locks `Workspace A`, TX2 locks `Workspace B` (disjoint rows).
  - Both contend on leaf lock `pg_advisory_xact_lock(shared_provider_lock_id(U1))`.
  - TX1 enters first, runs `occupied_appointment_intervals` across `(P1, P2)`, sees free slot, inserts `Appointment`, commits, and automatically releases the transaction-scoped advisory lock.
  - TX2 wakes up, acquires the lock, and runs `occupied_appointment_intervals` under a fresh PostgreSQL `READ COMMITTED` statement snapshot—immediately seeing TX1's committed `Appointment` and failing cleanly with `409 booking_conflict`!
