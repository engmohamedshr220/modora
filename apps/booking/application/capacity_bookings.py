"""Application service for finite-capacity expiring holds and reservations (P8.02)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from django.db import InterfaceError, OperationalError, transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.application.capacity_expiry import expire_due_holds_for_occurrence
from apps.booking.application.occurrences import lock_occurrence_for_capacity
from apps.booking.domain.calendar import format_local_instant
from apps.booking.domain.capacity_bookings import (
    can_cancel_booking,
    can_confirm_hold,
    compute_hold_expiry,
    format_etag,
    parse_etag,
    validate_capacity_booking_status_filter,
    validate_hold_create,
)
from apps.booking.models import CapacityBooking, Occurrence
from apps.catalog.application.capacity_offerings import (
    CapacityLocationInfo,
    CapacityServiceInfo,
    get_capacity_display_maps,
)
from apps.catalog.application.ports import Unavailable
from apps.customers.application.capacity_customers import (
    CapacityCustomerInfo,
    get_active_capacity_customer,
    get_capacity_customer_map,
)
from apps.integrations.application.events import record_capacity_booking_event
from apps.integrations.application.idempotency import IdempotencyScope
from apps.integrations.domain.credentials import CAPACITY_READ, CAPACITY_WRITE
from apps.workspaces.application.audit import record_capacity_booking_audit
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import scope_allows_target, scope_location_filter
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.domain.audit import (
    CAPACITY_BOOKING_CANCELLED,
    CAPACITY_BOOKING_CONFIRMED,
    CAPACITY_BOOKING_HELD,
)
from apps.workspaces.domain.entitlements import CAPACITY_BOOKING
from apps.workspaces.domain.permissions import (
    READ_CAPACITY_BOOKINGS,
    WRITE_CAPACITY_BOOKINGS,
)
from modora.api.pagination import SignedCursorCodec

_CURSOR_CODEC = SignedCursorCodec("booking.capacity_bookings.cursor")


class CapacityBookingNotFound(Exception):
    pass


class CapacityBookingValidation(Exception):
    def __init__(self, errors: list[tuple[str, str]]):
        super().__init__("validation_error")
        self.errors = errors


class CapacityExhausted(Exception):
    pass


class CapacityBookingStateConflict(Exception):
    pass


class CapacityBookingEntitlementRequired(Exception):
    pass


class StaleCapacityBooking(Exception):
    pass


@dataclass(frozen=True)
class CapacityBookingSnapshot:
    body: dict
    etag: str


@dataclass(frozen=True)
class CapacityBookingPage:
    results: list[dict]
    next: str | None
    previous: str | None


def _utc_iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _monotonic_now(previous: datetime) -> datetime:
    now = timezone.now()
    if now <= previous:
        return previous + timedelta(microseconds=1)
    return now


def _capacity_now(occurrence: Occurrence) -> datetime:
    now = timezone.now()
    return max(now, occurrence.capacity_released_through or now)


def _parse_filter_uuid(raw: str | None, field: str) -> UUID | None:
    if raw is None:
        return None
    try:
        parsed = UUID(raw)
    except (ValueError, TypeError) as error:
        raise CapacityBookingValidation([(field, "invalid")]) from error
    if str(parsed) != raw:
        raise CapacityBookingValidation([(field, "invalid")])
    return parsed


def _serialize_booking(
    row: CapacityBooking,
    *,
    occurrence: Occurrence,
    service: CapacityServiceInfo | None,
    location: CapacityLocationInfo | None,
    customer: CapacityCustomerInfo | None,
) -> CapacityBookingSnapshot:
    body = {
        "id": str(row.id),
        "workspace_id": str(row.workspace_id),
        "occurrence_id": str(occurrence.id),
        "service_id": str(occurrence.service_id),
        "service_name": dict(service.name) if service is not None else {},
        "location_id": str(occurrence.location_id),
        "location_name": dict(location.name) if location is not None else {},
        "customer_id": str(row.customer_id),
        "customer_name": customer.full_name if customer is not None else "",
        "quantity": row.quantity,
        "status": row.status,
        "source": row.source,
        "hold_expires_at": _utc_iso(row.hold_expires_at),
        "confirmed_at": _utc_iso(row.confirmed_at),
        "cancelled_at": _utc_iso(row.cancelled_at),
        "expired_at": _utc_iso(row.expired_at),
        "occurrence_starts_at": _utc_iso(occurrence.starts_at),
        "occurrence_ends_at": _utc_iso(occurrence.ends_at),
        "occurrence_local_starts_at": format_local_instant(
            occurrence.starts_at, occurrence.time_zone
        ),
        "occurrence_local_ends_at": format_local_instant(occurrence.ends_at, occurrence.time_zone),
        "occurrence_time_zone": occurrence.time_zone,
        "occurrence_status": occurrence.status,
        "occurrence_total_capacity": occurrence.total_capacity,
        "occurrence_reserved_quantity": occurrence.reserved_quantity,
        "occurrence_remaining_capacity": occurrence.total_capacity - occurrence.reserved_quantity,
        "branch_id": str(occurrence.branch_id) if occurrence.branch_id is not None else None,
        "department_id": (
            str(occurrence.department_id) if occurrence.department_id is not None else None
        ),
        "version": row.version,
        "created_at": _utc_iso(row.created_at),
        "updated_at": _utc_iso(row.updated_at),
    }
    return CapacityBookingSnapshot(body=body, etag=format_etag(row.version))


def _audit_metadata(
    row: CapacityBooking,
    occurrence: Occurrence,
    *,
    actor_type: str,
    previous_status: str | None = None,
) -> dict:
    meta = {
        "capacity_booking_id": str(row.id),
        "occurrence_id": str(occurrence.id),
        "service_id": str(occurrence.service_id),
        "location_id": str(occurrence.location_id),
        "customer_id": str(row.customer_id),
        "quantity": row.quantity,
        "status": row.status,
        "source": row.source,
        "hold_expires_at": _utc_iso(row.hold_expires_at),
        "confirmed_at": _utc_iso(row.confirmed_at),
        "cancelled_at": _utc_iso(row.cancelled_at),
        "expired_at": _utc_iso(row.expired_at),
        "occurrence_total_capacity": occurrence.total_capacity,
        "occurrence_reserved_quantity": occurrence.reserved_quantity,
        "branch_id": str(occurrence.branch_id) if occurrence.branch_id is not None else None,
        "department_id": (
            str(occurrence.department_id) if occurrence.department_id is not None else None
        ),
        "actor_type": actor_type,
    }
    if previous_status is not None:
        meta["previous_status"] = previous_status
    return meta


def _canonical_hold_payload(values: dict) -> dict:
    return {
        "occurrence_id": str(values["occurrence_id"]),
        "customer_id": str(values["customer_id"]),
        "quantity": values["quantity"],
        "hold_ttl_minutes": values["hold_ttl_minutes"],
    }


class CapacityBookingService:
    def __init__(self, authority, locks, idempotency):
        self.authority = authority
        self.locks = locks
        self.idempotency = idempotency

    def _require_entitlement(self, workspace_id: UUID) -> None:
        try:
            require_module_access(workspace_id, CAPACITY_BOOKING)
        except EntitlementRequired as error:
            raise CapacityBookingEntitlementRequired from error

    def _authorize_read(self, actor, workspace_id: UUID):
        try:
            actor_type, actor_id, scope = self.authority.authorize_scoped(
                actor,
                workspace_id,
                READ_CAPACITY_BOOKINGS,
                write=False,
                lock=False,
                credential_scope=CAPACITY_READ,
            )
        except BookingNotFound as error:
            raise CapacityBookingNotFound from error
        self._require_entitlement(workspace_id)
        return actor_type, actor_id, scope

    def _admit_write(self, actor, workspace_id: UUID):
        try:
            actor_type, actor_id, scope = self.authority.authorize_scoped(
                actor,
                workspace_id,
                WRITE_CAPACITY_BOOKINGS,
                write=True,
                lock=False,
                credential_scope=CAPACITY_WRITE,
            )
        except BookingNotFound as error:
            raise CapacityBookingNotFound from error
        self._require_entitlement(workspace_id)
        return actor_type, actor_id, scope

    def admit_write(self, actor, workspace_id: UUID) -> None:
        with map_booking_dependencies():
            self._admit_write(actor, workspace_id)

    def _authorize_write(self, actor, workspace_id: UUID):
        self.locks.set_timeout()
        try:
            actor_type, actor_id, scope = self.authority.authorize_scoped(
                actor,
                workspace_id,
                WRITE_CAPACITY_BOOKINGS,
                write=True,
                lock=True,
                credential_scope=CAPACITY_WRITE,
            )
        except BookingNotFound as error:
            raise CapacityBookingNotFound from error
        self._require_entitlement(workspace_id)
        return actor_type, actor_id, scope

    def list(
        self,
        actor,
        workspace_id: UUID,
        *,
        limit: int = 25,
        cursor: str | None = None,
        filters: dict | None = None,
    ) -> CapacityBookingPage:
        with map_booking_dependencies():
            _, _, scope = self._authorize_read(actor, workspace_id)
            active_filters = filters or {}
            qs = (
                CapacityBooking.objects.select_related("occurrence")
                .filter(workspace_id=workspace_id)
                .filter(scope_location_filter(scope, prefix="occurrence__"))
            )

            occurrence_id = _parse_filter_uuid(active_filters.get("occurrence_id"), "occurrence_id")
            if occurrence_id is not None:
                qs = qs.filter(occurrence_id=occurrence_id)
            customer_id = _parse_filter_uuid(active_filters.get("customer_id"), "customer_id")
            if customer_id is not None:
                qs = qs.filter(customer_id=customer_id)

            raw_status = active_filters.get("status")
            if raw_status is not None:
                try:
                    qs = qs.filter(status=validate_capacity_booking_status_filter(raw_status))
                except ValueError as error:
                    raise CapacityBookingValidation([("status", "invalid")]) from error

            direction = "next"
            if cursor is not None:
                try:
                    direction, cursor_ts, cursor_id = _CURSOR_CODEC.decode(cursor, workspace_id)
                except ValueError as error:
                    raise CapacityBookingValidation([("cursor", "invalid")]) from error
                if direction == "next":
                    qs = qs.filter(
                        Q(created_at__gt=cursor_ts) | Q(created_at=cursor_ts, id__gt=cursor_id)
                    )
                else:
                    qs = qs.filter(
                        Q(created_at__lt=cursor_ts) | Q(created_at=cursor_ts, id__lt=cursor_id)
                    )

            if direction == "previous":
                rows = list(qs.order_by("-created_at", "-id")[: limit + 1])
                has_more_before = len(rows) > limit
                rows = rows[:limit]
                rows.reverse()
                has_more_after = bool(rows)
            else:
                rows = list(qs.order_by("created_at", "id")[: limit + 1])
                has_more_after = len(rows) > limit
                rows = rows[:limit]
                has_more_before = cursor is not None and bool(rows)

            next_cursor = (
                _CURSOR_CODEC.encode(workspace_id, "next", rows[-1].created_at, rows[-1].id)
                if rows and has_more_after
                else None
            )
            previous_cursor = (
                _CURSOR_CODEC.encode(workspace_id, "previous", rows[0].created_at, rows[0].id)
                if rows and has_more_before
                else None
            )

            if not rows:
                return CapacityBookingPage(results=[], next=None, previous=None)

            customer_map = get_capacity_customer_map(
                workspace_id, [row.customer_id for row in rows]
            )
            service_map, location_map, _ = get_capacity_display_maps(
                workspace_id,
                service_ids=[row.occurrence.service_id for row in rows],
                location_ids=[row.occurrence.location_id for row in rows],
                provider_ids=[],
            )
            results = [
                _serialize_booking(
                    row,
                    occurrence=row.occurrence,
                    service=service_map.get(row.occurrence.service_id),
                    location=location_map.get(row.occurrence.location_id),
                    customer=customer_map.get(row.customer_id),
                ).body
                for row in rows
            ]
            return CapacityBookingPage(results=results, next=next_cursor, previous=previous_cursor)

    def read(self, actor, workspace_id: UUID, booking_id: UUID) -> CapacityBookingSnapshot:
        with map_booking_dependencies():
            _, _, scope = self._authorize_read(actor, workspace_id)
            row = (
                CapacityBooking.objects.select_related("occurrence")
                .filter(pk=booking_id, workspace_id=workspace_id)
                .first()
            )
            if row is None or not scope_allows_target(
                scope,
                branch_id=row.occurrence.branch_id,
                department_id=row.occurrence.department_id,
            ):
                raise CapacityBookingNotFound

            customer_map = get_capacity_customer_map(workspace_id, [row.customer_id])
            service_map, location_map, _ = get_capacity_display_maps(
                workspace_id,
                service_ids=[row.occurrence.service_id],
                location_ids=[row.occurrence.location_id],
                provider_ids=[],
            )
            return _serialize_booking(
                row,
                occurrence=row.occurrence,
                service=service_map.get(row.occurrence.service_id),
                location=location_map.get(row.occurrence.location_id),
                customer=customer_map.get(row.customer_id),
            )

    def create_hold(
        self,
        actor,
        workspace_id: UUID,
        data: dict,
        request_id: str | None,
        *,
        idempotency_key: str | None,
    ) -> tuple[CapacityBookingSnapshot, bool]:
        with map_booking_dependencies():
            self._admit_write(actor, workspace_id)

            if not isinstance(idempotency_key, str) or not idempotency_key.strip():
                raise CapacityBookingValidation([("idempotency_key", "required")])

            values, errors = validate_hold_create(data)
            if errors:
                raise CapacityBookingValidation(errors)

            try:
                with transaction.atomic():
                    actor_type, actor_id, auth_scope = self._authorize_write(actor, workspace_id)
                    source = (
                        CapacityBooking.Source.API
                        if actor_type == "api_credential"
                        else CapacityBooking.Source.DASHBOARD
                    )

                    def _apply() -> tuple[int, dict]:
                        occurrence = lock_occurrence_for_capacity(
                            workspace_id, values["occurrence_id"]
                        )
                        if occurrence is None or not scope_allows_target(
                            auth_scope,
                            branch_id=occurrence.branch_id,
                            department_id=occurrence.department_id,
                        ):
                            raise CapacityBookingNotFound

                        customer = get_active_capacity_customer(workspace_id, values["customer_id"])
                        if customer is None:
                            raise CapacityBookingValidation([("customer_id", "invalid")])

                        now = _capacity_now(occurrence)
                        if occurrence.status != Occurrence.Status.SCHEDULED:
                            raise CapacityBookingStateConflict
                        try:
                            hold_expires_at = compute_hold_expiry(
                                now,
                                values["hold_ttl_minutes"],
                                occurrence.starts_at,
                            )
                        except ValueError as error:
                            raise CapacityBookingStateConflict from error

                        expire_due_holds_for_occurrence(occurrence, now=now)
                        quantity = values["quantity"]
                        new_updated_at = _monotonic_now(occurrence.updated_at)
                        updated = Occurrence.objects.filter(
                            pk=occurrence.id,
                            workspace_id=workspace_id,
                            status=Occurrence.Status.SCHEDULED,
                            reserved_quantity__lte=F("total_capacity") - quantity,
                        ).update(
                            reserved_quantity=F("reserved_quantity") + quantity,
                            version=F("version") + 1,
                            updated_at=new_updated_at,
                        )
                        if updated != 1:
                            raise CapacityExhausted

                        occurrence.refresh_from_db(
                            fields=["reserved_quantity", "version", "updated_at"]
                        )
                        booking = CapacityBooking.objects.create(
                            workspace_id=workspace_id,
                            occurrence=occurrence,
                            customer_id=customer.id,
                            quantity=quantity,
                            status=CapacityBooking.Status.HELD,
                            source=source,
                            hold_expires_at=hold_expires_at,
                            version=1,
                            created_at=now,
                            updated_at=now,
                        )

                        record_capacity_booking_event(
                            workspace_id=workspace_id,
                            event_type=CAPACITY_BOOKING_HELD,
                            capacity_booking_id=booking.id,
                            occurrence_id=occurrence.id,
                            service_id=occurrence.service_id,
                            location_id=occurrence.location_id,
                            customer_id=customer.id,
                            quantity=booking.quantity,
                            status=booking.status,
                            source=booking.source,
                            hold_expires_at=booking.hold_expires_at,
                            occurrence_total_capacity=occurrence.total_capacity,
                            occurrence_reserved_quantity=occurrence.reserved_quantity,
                            branch_id=occurrence.branch_id,
                            department_id=occurrence.department_id,
                            updated_at=booking.updated_at,
                            request_id=request_id,
                            actor_type=actor_type,
                            actor_id=actor_id,
                        )
                        record_capacity_booking_audit(
                            workspace_id,
                            actor_id,
                            action=CAPACITY_BOOKING_HELD,
                            occurred_at=booking.updated_at,
                            metadata=_audit_metadata(booking, occurrence, actor_type=actor_type),
                            request_id=request_id,
                        )

                        service_map, location_map, _ = get_capacity_display_maps(
                            workspace_id,
                            service_ids=[occurrence.service_id],
                            location_ids=[occurrence.location_id],
                            provider_ids=[],
                        )
                        snapshot = _serialize_booking(
                            booking,
                            occurrence=occurrence,
                            service=service_map.get(occurrence.service_id),
                            location=location_map.get(occurrence.location_id),
                            customer=customer,
                        )
                        return 201, {"body": snapshot.body, "etag": snapshot.etag}

                    idempotency_scope = IdempotencyScope(
                        workspace_id=workspace_id,
                        caller_type=actor_type,
                        caller_id=actor_id,
                        operation="booking.capacity_bookings.hold",
                        method="POST",
                        route="/v1/capacity_bookings",
                    )
                    record_id, outcome = self.idempotency.reserve(
                        idempotency_scope,
                        idempotency_key,
                        _canonical_hold_payload(values),
                    )
                    if outcome is None:
                        try:
                            status, body = _apply()
                        except CapacityExhausted:
                            # Commit only system expiry. The failed hold and key remain retryable.
                            self.idempotency.release(record_id)
                        else:
                            outcome = self.idempotency.complete(record_id, status, body)
                if outcome is None:
                    raise CapacityExhausted
                return (
                    CapacityBookingSnapshot(
                        body=outcome.body["body"],
                        etag=outcome.body["etag"],
                    ),
                    outcome.replayed,
                )
            except (OperationalError, InterfaceError) as error:
                raise Unavailable from error

    def _parse_optional_etag(self, expected_etag: str | None) -> int | None:
        if expected_etag is None:
            return None
        try:
            parsed = parse_etag(expected_etag)
        except ValueError as error:
            raise CapacityBookingValidation([("if_match", "invalid")]) from error
        if parsed == "*":
            raise CapacityBookingValidation([("if_match", "invalid")])
        return parsed

    def _lock_booking_in_order(
        self, workspace_id: UUID, booking_id: UUID, auth_scope
    ) -> tuple[Occurrence, CapacityBooking]:
        occ_id = (
            CapacityBooking.objects.filter(pk=booking_id, workspace_id=workspace_id)
            .values_list("occurrence_id", flat=True)
            .first()
        )
        if occ_id is None:
            raise CapacityBookingNotFound
        occurrence = lock_occurrence_for_capacity(workspace_id, occ_id)
        if occurrence is None or not scope_allows_target(
            auth_scope,
            branch_id=occurrence.branch_id,
            department_id=occurrence.department_id,
        ):
            raise CapacityBookingNotFound
        booking = (
            CapacityBooking.objects.select_for_update()
            .filter(pk=booking_id, workspace_id=workspace_id, occurrence_id=occurrence.id)
            .first()
        )
        if booking is None:
            raise CapacityBookingNotFound
        return occurrence, booking

    def _snapshot_for_booking(
        self, workspace_id: UUID, booking: CapacityBooking, occurrence: Occurrence
    ) -> CapacityBookingSnapshot:
        customer_map = get_capacity_customer_map(workspace_id, [booking.customer_id])
        service_map, location_map, _ = get_capacity_display_maps(
            workspace_id,
            service_ids=[occurrence.service_id],
            location_ids=[occurrence.location_id],
            provider_ids=[],
        )
        return _serialize_booking(
            booking,
            occurrence=occurrence,
            service=service_map.get(occurrence.service_id),
            location=location_map.get(occurrence.location_id),
            customer=customer_map.get(booking.customer_id),
        )

    def confirm(
        self,
        actor,
        workspace_id: UUID,
        booking_id: UUID,
        request_id: str | None,
        *,
        expected_etag: str | None = None,
        idempotency_key: str | None = None,
        admitted: bool = False,
    ) -> tuple[CapacityBookingSnapshot, bool]:
        with map_booking_dependencies():
            if not admitted:
                self._admit_write(actor, workspace_id)
            parsed_etag = self._parse_optional_etag(expected_etag)

            try:
                with transaction.atomic():
                    actor_type, actor_id, auth_scope = self._authorize_write(actor, workspace_id)

                    def _apply() -> tuple[int, dict]:
                        occurrence, booking = self._lock_booking_in_order(
                            workspace_id, booking_id, auth_scope
                        )
                        if parsed_etag is not None and booking.version != parsed_etag:
                            raise StaleCapacityBooking

                        now = _capacity_now(occurrence)
                        if not can_confirm_hold(booking.status, booking.hold_expires_at, now):
                            raise CapacityBookingStateConflict

                        next_updated = _monotonic_now(booking.updated_at)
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
                            updated_at=next_updated,
                        )
                        if updated != 1:
                            raise CapacityBookingStateConflict

                        booking.status = CapacityBooking.Status.CONFIRMED
                        booking.confirmed_at = now
                        booking.version += 1
                        booking.updated_at = next_updated

                        record_capacity_booking_event(
                            workspace_id=workspace_id,
                            event_type=CAPACITY_BOOKING_CONFIRMED,
                            capacity_booking_id=booking.id,
                            occurrence_id=occurrence.id,
                            service_id=occurrence.service_id,
                            location_id=occurrence.location_id,
                            customer_id=booking.customer_id,
                            quantity=booking.quantity,
                            status=booking.status,
                            source=booking.source,
                            hold_expires_at=booking.hold_expires_at,
                            occurrence_total_capacity=occurrence.total_capacity,
                            occurrence_reserved_quantity=occurrence.reserved_quantity,
                            branch_id=occurrence.branch_id,
                            department_id=occurrence.department_id,
                            updated_at=booking.updated_at,
                            request_id=request_id,
                            actor_type=actor_type,
                            actor_id=actor_id,
                            previous_status=CapacityBooking.Status.HELD,
                            confirmed_at=now,
                        )
                        record_capacity_booking_audit(
                            workspace_id,
                            actor_id,
                            action=CAPACITY_BOOKING_CONFIRMED,
                            occurred_at=booking.updated_at,
                            metadata=_audit_metadata(
                                booking,
                                occurrence,
                                actor_type=actor_type,
                                previous_status=CapacityBooking.Status.HELD,
                            ),
                            request_id=request_id,
                        )
                        snapshot = self._snapshot_for_booking(workspace_id, booking, occurrence)
                        return 200, {"body": snapshot.body, "etag": snapshot.etag}

                    if idempotency_key is not None:
                        scope = IdempotencyScope(
                            workspace_id=workspace_id,
                            caller_type=actor_type,
                            caller_id=actor_id,
                            operation="booking.capacity_bookings.confirm",
                            method="POST",
                            route=f"/v1/capacity_bookings/{booking_id}/confirm",
                        )
                        outcome = self.idempotency.run_atomic(
                            scope,
                            idempotency_key,
                            {"action": "confirm", "if_match": expected_etag},
                            _apply,
                        )
                        return (
                            CapacityBookingSnapshot(
                                body=outcome.body["body"], etag=outcome.body["etag"]
                            ),
                            outcome.replayed,
                        )

                    _, payload = _apply()
                    return (
                        CapacityBookingSnapshot(body=payload["body"], etag=payload["etag"]),
                        False,
                    )
            except (OperationalError, InterfaceError) as error:
                raise Unavailable from error

    def cancel(
        self,
        actor,
        workspace_id: UUID,
        booking_id: UUID,
        request_id: str | None,
        *,
        expected_etag: str | None = None,
        idempotency_key: str | None = None,
        admitted: bool = False,
    ) -> tuple[CapacityBookingSnapshot, bool]:
        with map_booking_dependencies():
            if not admitted:
                self._admit_write(actor, workspace_id)
            parsed_etag = self._parse_optional_etag(expected_etag)

            try:
                with transaction.atomic():
                    actor_type, actor_id, auth_scope = self._authorize_write(actor, workspace_id)

                    def _apply() -> tuple[int, dict]:
                        occurrence, booking = self._lock_booking_in_order(
                            workspace_id, booking_id, auth_scope
                        )
                        if parsed_etag is not None and booking.version != parsed_etag:
                            raise StaleCapacityBooking

                        now = _capacity_now(occurrence)
                        if not can_cancel_booking(booking.status, booking.hold_expires_at, now):
                            raise CapacityBookingStateConflict

                        previous_status = booking.status
                        next_booking_updated = _monotonic_now(booking.updated_at)
                        cancel_filter = {
                            "pk": booking.pk,
                            "workspace_id": workspace_id,
                            "status": previous_status,
                            "version": booking.version,
                        }
                        if previous_status == CapacityBooking.Status.HELD:
                            cancel_filter["hold_expires_at__gt"] = now

                        updated_booking = CapacityBooking.objects.filter(**cancel_filter).update(
                            status=CapacityBooking.Status.CANCELLED,
                            cancelled_at=now,
                            version=F("version") + 1,
                            updated_at=next_booking_updated,
                        )
                        if updated_booking != 1:
                            raise CapacityBookingStateConflict

                        next_occ_updated = _monotonic_now(occurrence.updated_at)
                        updated_occ = Occurrence.objects.filter(
                            pk=occurrence.pk,
                            workspace_id=workspace_id,
                            reserved_quantity__gte=booking.quantity,
                        ).update(
                            reserved_quantity=F("reserved_quantity") - booking.quantity,
                            version=F("version") + 1,
                            updated_at=next_occ_updated,
                        )
                        if updated_occ != 1:
                            raise RuntimeError(
                                "Occurrence reserved_quantity invariant violation during cancel."
                            )

                        booking.status = CapacityBooking.Status.CANCELLED
                        booking.cancelled_at = now
                        booking.version += 1
                        booking.updated_at = next_booking_updated

                        occurrence.reserved_quantity -= booking.quantity
                        occurrence.version += 1
                        occurrence.updated_at = next_occ_updated

                        record_capacity_booking_event(
                            workspace_id=workspace_id,
                            event_type=CAPACITY_BOOKING_CANCELLED,
                            capacity_booking_id=booking.id,
                            occurrence_id=occurrence.id,
                            service_id=occurrence.service_id,
                            location_id=occurrence.location_id,
                            customer_id=booking.customer_id,
                            quantity=booking.quantity,
                            status=booking.status,
                            source=booking.source,
                            hold_expires_at=booking.hold_expires_at,
                            occurrence_total_capacity=occurrence.total_capacity,
                            occurrence_reserved_quantity=occurrence.reserved_quantity,
                            branch_id=occurrence.branch_id,
                            department_id=occurrence.department_id,
                            updated_at=booking.updated_at,
                            request_id=request_id,
                            actor_type=actor_type,
                            actor_id=actor_id,
                            previous_status=previous_status,
                            cancelled_at=now,
                        )
                        record_capacity_booking_audit(
                            workspace_id,
                            actor_id,
                            action=CAPACITY_BOOKING_CANCELLED,
                            occurred_at=booking.updated_at,
                            metadata=_audit_metadata(
                                booking,
                                occurrence,
                                actor_type=actor_type,
                                previous_status=previous_status,
                            ),
                            request_id=request_id,
                        )
                        snapshot = self._snapshot_for_booking(workspace_id, booking, occurrence)
                        return 200, {"body": snapshot.body, "etag": snapshot.etag}

                    if idempotency_key is not None:
                        scope = IdempotencyScope(
                            workspace_id=workspace_id,
                            caller_type=actor_type,
                            caller_id=actor_id,
                            operation="booking.capacity_bookings.cancel",
                            method="POST",
                            route=f"/v1/capacity_bookings/{booking_id}/cancel",
                        )
                        outcome = self.idempotency.run_atomic(
                            scope,
                            idempotency_key,
                            {"action": "cancel", "if_match": expected_etag},
                            _apply,
                        )
                        return (
                            CapacityBookingSnapshot(
                                body=outcome.body["body"], etag=outcome.body["etag"]
                            ),
                            outcome.replayed,
                        )

                    _, payload = _apply()
                    return (
                        CapacityBookingSnapshot(body=payload["body"], etag=payload["etag"]),
                        False,
                    )
            except (OperationalError, InterfaceError) as error:
                raise Unavailable from error
