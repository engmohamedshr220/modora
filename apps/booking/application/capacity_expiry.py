"""Atomic lazy and scheduled expiry of past-due capacity holds (P8.03)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from django.db import connection, transaction
from django.db.models import F, Sum
from django.utils import timezone

from apps.booking.application.occurrences import lock_occurrence_for_capacity
from apps.booking.domain.capacity_bookings import SYSTEM_ACTOR_ID
from apps.booking.models import CapacityBooking, Occurrence
from apps.integrations.application.events import record_capacity_booking_event
from apps.workspaces.application.audit import record_capacity_booking_audit
from apps.workspaces.application.permissions import lock_workspace
from apps.workspaces.domain.audit import CAPACITY_BOOKING_EXPIRED


def _utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _monotonic_now(previous: datetime, current: datetime) -> datetime:
    if current <= previous:
        return previous + timedelta(microseconds=1)
    return current


def expire_due_holds_for_occurrence(
    occurrence: Occurrence,
    *,
    now: datetime | None = None,
    batch_size: int = 100,
) -> int:
    """Release all due capacity, then persist up to batch_size expiry transitions.

    The occurrence lock serializes the counter, release cutoff, and booking writes.
    A cutoff is kept only while some already released rows still need transitions.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("Capacity hold expiry requires an active transaction.")

    effective_now = now or timezone.now()
    released_through = occurrence.capacity_released_through
    if released_through is not None:
        effective_now = max(effective_now, released_through)
    due = CapacityBooking.objects.filter(
        workspace_id=occurrence.workspace_id,
        occurrence_id=occurrence.id,
        status=CapacityBooking.Status.HELD,
        hold_expires_at__lte=effective_now,
    )
    due_rows = list(due.select_for_update().order_by("hold_expires_at", "id")[: batch_size + 1])
    if not due_rows:
        return 0

    has_more = len(due_rows) > batch_size
    if has_more:
        # The index bounds this to the current occurrence and unaccounted due range.
        newly_due = due
        if released_through is not None:
            newly_due = newly_due.filter(hold_expires_at__gt=released_through)
        # Each unaccounted row must consume at least one reserved seat.
        # One additional row makes counter corruption fail the guarded update.
        bounded_due = newly_due.order_by("hold_expires_at", "id")[
            : occurrence.reserved_quantity + 1
        ]
        released_total = bounded_due.aggregate(total=Sum("quantity", default=0))["total"]
    else:
        released_total = sum(
            row.quantity
            for row in due_rows
            if released_through is None or row.hold_expires_at > released_through
        )

    next_cutoff = None
    if has_more:
        next_cutoff = effective_now if released_total else released_through
    if released_total or next_cutoff != released_through:
        updates = {"capacity_released_through": next_cutoff}
        if released_total:
            updates.update(
                reserved_quantity=F("reserved_quantity") - released_total,
                version=F("version") + 1,
                updated_at=_monotonic_now(occurrence.updated_at, effective_now),
            )
        updated = Occurrence.objects.filter(
            pk=occurrence.id,
            workspace_id=occurrence.workspace_id,
            reserved_quantity__gte=released_total,
        ).update(**updates)
        if updated != 1:
            raise RuntimeError("Occurrence reserved_quantity invariant violation during expiry.")
        occurrence.capacity_released_through = next_cutoff
        if released_total:
            occurrence.reserved_quantity -= released_total
            occurrence.version += 1
            occurrence.updated_at = updates["updated_at"]

    expired_rows: list[tuple[CapacityBooking, datetime]] = []
    for row in due_rows[:batch_size]:
        next_updated = _monotonic_now(row.updated_at, effective_now)
        updated = due.filter(pk=row.pk, version=row.version).update(
            status=CapacityBooking.Status.EXPIRED,
            expired_at=effective_now,
            version=F("version") + 1,
            updated_at=next_updated,
        )
        if updated != 1:
            raise RuntimeError("Capacity booking changed while locked for expiry.")
        expired_rows.append((row, next_updated))

    for row, row_updated_at in expired_rows:
        record_capacity_booking_event(
            workspace_id=occurrence.workspace_id,
            event_type=CAPACITY_BOOKING_EXPIRED,
            capacity_booking_id=row.id,
            occurrence_id=occurrence.id,
            service_id=occurrence.service_id,
            location_id=occurrence.location_id,
            customer_id=row.customer_id,
            quantity=row.quantity,
            status=CapacityBooking.Status.EXPIRED,
            source=row.source,
            hold_expires_at=row.hold_expires_at,
            occurrence_total_capacity=occurrence.total_capacity,
            occurrence_reserved_quantity=occurrence.reserved_quantity,
            branch_id=occurrence.branch_id,
            department_id=occurrence.department_id,
            updated_at=row_updated_at,
            request_id=None,
            actor_type="system",
            actor_id=SYSTEM_ACTOR_ID,
            previous_status=CapacityBooking.Status.HELD,
            expired_at=effective_now,
        )
        record_capacity_booking_audit(
            occurrence.workspace_id,
            SYSTEM_ACTOR_ID,
            action=CAPACITY_BOOKING_EXPIRED,
            occurred_at=row_updated_at,
            metadata={
                "capacity_booking_id": str(row.id),
                "occurrence_id": str(occurrence.id),
                "service_id": str(occurrence.service_id),
                "location_id": str(occurrence.location_id),
                "customer_id": str(row.customer_id),
                "quantity": row.quantity,
                "previous_status": CapacityBooking.Status.HELD,
                "status": CapacityBooking.Status.EXPIRED,
                "source": row.source,
                "hold_expires_at": _utc_iso(row.hold_expires_at),
                "confirmed_at": None,
                "cancelled_at": None,
                "expired_at": _utc_iso(effective_now),
                "occurrence_total_capacity": occurrence.total_capacity,
                "occurrence_reserved_quantity": occurrence.reserved_quantity,
                "branch_id": str(occurrence.branch_id)
                if occurrence.branch_id is not None
                else None,
                "department_id": (
                    str(occurrence.department_id) if occurrence.department_id is not None else None
                ),
                "actor_type": "system",
            },
            request_id=None,
        )

    return len(expired_rows)


class CapacityHoldExpiryService:
    def __init__(self, locks):
        self.locks = locks

    def sweep(
        self,
        now: datetime | None = None,
        *,
        batch_size: int = 50,
        max_batches: int = 10,
    ) -> int:
        effective_now = now or timezone.now()
        total_expired = 0
        for _ in range(max_batches):
            due_pairs = list(
                CapacityBooking.objects.filter(
                    status=CapacityBooking.Status.HELD,
                    hold_expires_at__lte=effective_now,
                )
                .order_by("hold_expires_at", "id")
                .values_list("workspace_id", "occurrence_id")[:batch_size]
            )
            if not due_pairs:
                break
            seen: set[tuple] = set()
            unique_pairs = []
            for pair in due_pairs:
                if pair not in seen:
                    seen.add(pair)
                    unique_pairs.append(pair)
            batch_expired = 0
            for workspace_id, occurrence_id in unique_pairs:
                with transaction.atomic():
                    self.locks.set_timeout()
                    if not lock_workspace(workspace_id):
                        continue
                    occurrence = lock_occurrence_for_capacity(workspace_id, occurrence_id)
                    if occurrence is None:
                        continue
                    batch_expired += expire_due_holds_for_occurrence(
                        occurrence, now=effective_now, batch_size=batch_size
                    )
            total_expired += batch_expired
            if batch_expired == 0:
                break
        return total_expired
