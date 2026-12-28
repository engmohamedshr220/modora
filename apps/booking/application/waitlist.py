"""Scoped appointment waitlist and atomic promotion use cases."""

from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.application.availability import validate_booking_resources
from apps.booking.application.decisions import InvalidAppointmentTransition
from apps.booking.application.reservations import (
    ReservationCommand,
    _reserve_confirmed,
    _utc_timestamp,
)
from apps.booking.domain.capacity_bookings import parse_etag
from apps.booking.domain.org_coordination import validate_waitlist_create, validate_waitlist_promote
from apps.booking.models import Appointment, AppointmentWaitlistEntry
from apps.catalog.application.appointment_offerings import is_active_appointment_service
from apps.catalog.application.locations import (
    authorized_location_ids,
    get_active_location_info,
)
from apps.catalog.application.providers import provider_status_in_workspace
from apps.customers.application.capacity_customers import get_active_capacity_customer
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import IdempotencyOutcome, IdempotencyScope
from apps.workspaces.application.audit import record_org_coordination_audit
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import scope_allows_target, scope_location_filter
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING, RESOURCE_MANAGEMENT
from apps.workspaces.domain.permissions import READ_APPOINTMENTS, WRITE_APPOINTMENTS
from modora.api.pagination import SignedCursorCodec

_CURSOR = SignedCursorCodec("booking.appointment_waitlist.cursor")


class WaitlistValidation(Exception):
    def __init__(self, errors):
        self.errors = errors
        super().__init__("validation_error")


class WaitlistPreconditionRequired(Exception):
    pass


class StaleWaitlistEntry(Exception):
    pass


def _body(entry):
    return {
        "id": str(entry.pk),
        "workspace_id": str(entry.workspace_id),
        "customer_id": str(entry.customer_id),
        "service_id": str(entry.service_id),
        "location_id": str(entry.location_id),
        "provider_id": str(entry.provider_id) if entry.provider_id else None,
        "branch_id": str(entry.branch_id) if entry.branch_id else None,
        "department_id": str(entry.department_id) if entry.department_id else None,
        "preferred_start": _utc_timestamp(entry.preferred_start),
        "preferred_end": _utc_timestamp(entry.preferred_end),
        "priority": entry.priority,
        "status": entry.status,
        "promoted_appointment_id": str(entry.promoted_appointment_id)
        if entry.promoted_appointment_id
        else None,
        "version": entry.version,
        "created_at": _utc_timestamp(entry.created_at),
        "updated_at": _utc_timestamp(entry.updated_at),
    }


def _emit(entry, action, actor_type, actor_id, request_id):
    data = {
        "object": "appointment_waitlist_entry",
        "action": action,
        "id": str(entry.pk),
        "location_id": str(entry.location_id),
        "service_id": str(entry.service_id),
        "provider_id": str(entry.provider_id) if entry.provider_id else None,
        "priority": entry.priority,
        "status": entry.status,
        "promoted_appointment_id": str(entry.promoted_appointment_id)
        if entry.promoted_appointment_id
        else None,
        "version": entry.version,
        "updated_at": _utc_timestamp(entry.updated_at),
    }
    record_event(
        workspace_id=entry.workspace_id,
        event_type="waitlist.updated",
        occurred_at=entry.updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data=data,
    )
    record_org_coordination_audit(
        entry.workspace_id,
        actor_id,
        action="waitlist.updated",
        occurred_at=entry.updated_at,
        request_id=request_id,
        metadata=data,
    )


def _check_version(entry, expected):
    if expected is None:
        raise WaitlistPreconditionRequired
    try:
        version = parse_etag(expected)
    except ValueError as error:
        raise WaitlistValidation([("if_match", "invalid")]) from error
    if version == "*":
        raise WaitlistValidation([("if_match", "invalid")])
    if version != entry.version:
        raise StaleWaitlistEntry


def _locked_entry(workspace_id, entry_id, scope):
    entry = (
        AppointmentWaitlistEntry.objects.select_for_update()
        .filter(
            workspace_id=workspace_id,
            pk=entry_id,
            location_id__in=authorized_location_ids(workspace_id, scope),
        )
        .first()
    )
    if entry is None or not scope_allows_target(
        scope, branch_id=entry.branch_id, department_id=entry.department_id
    ):
        raise BookingNotFound
    return entry


class WaitlistService:
    def __init__(self, authority, locks, idempotency):
        self.authority, self.locks, self.idempotency = authority, locks, idempotency

    @map_booking_dependencies()
    def list_entries(self, actor, workspace_id, *, limit=25, cursor=None, **filters):
        _, _, scope = self.authority.authorize_scoped(actor, workspace_id, READ_APPOINTMENTS)
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        if not 1 <= limit <= 100 or set(filters) - {
            "location_id",
            "service_id",
            "provider_id",
            "status",
            "priority",
        }:
            raise WaitlistValidation([("query", "invalid")])
        qs = AppointmentWaitlistEntry.objects.filter(
            scope_location_filter(scope),
            workspace_id=workspace_id,
            location_id__in=authorized_location_ids(workspace_id, scope),
        )
        qs = qs.filter(**{key: value for key, value in filters.items() if value is not None})
        direction = None
        if cursor:
            try:
                direction, stamp, identifier = _CURSOR.decode(cursor, workspace_id)
            except ValueError as error:
                raise WaitlistValidation([("cursor", "invalid")]) from error
            if direction == "next":
                qs = qs.filter(Q(created_at__gt=stamp) | Q(created_at=stamp, id__gt=identifier))
            else:
                qs = qs.filter(Q(created_at__lt=stamp) | Q(created_at=stamp, id__lt=identifier))
        qs = (
            qs.order_by("-created_at", "-id")
            if direction == "previous"
            else qs.order_by("created_at", "id")
        )
        rows = list(qs[: limit + 1])
        more = len(rows) > limit
        rows = rows[:limit]
        if direction == "previous":
            rows.reverse()
        if not rows:
            return [], None, None
        has_next, has_previous = (
            (True, more) if direction == "previous" else (more, direction == "next")
        )
        next_cursor = (
            _CURSOR.encode(workspace_id, "next", rows[-1].created_at, rows[-1].pk)
            if has_next
            else None
        )
        previous = (
            _CURSOR.encode(workspace_id, "previous", rows[0].created_at, rows[0].pk)
            if has_previous
            else None
        )
        return [_body(row) for row in rows], next_cursor, previous

    @map_booking_dependencies()
    def get_entry(self, actor, workspace_id, entry_id):
        _, _, scope = self.authority.authorize_scoped(actor, workspace_id, READ_APPOINTMENTS)
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        entry = AppointmentWaitlistEntry.objects.filter(
            scope_location_filter(scope),
            workspace_id=workspace_id,
            pk=entry_id,
            location_id__in=authorized_location_ids(workspace_id, scope),
        ).first()
        if entry is None:
            raise BookingNotFound
        return _body(entry)

    def _write(
        self, actor, workspace_id, operation, route, key, payload, callback, *, resource_ids=()
    ):
        self.authority.authorize(actor, workspace_id, WRITE_APPOINTMENTS, write=True)
        with transaction.atomic():
            self.locks.set_timeout()
            actor_type, actor_id, scope = self.authority.authorize_scoped(
                actor, workspace_id, WRITE_APPOINTMENTS, write=True, lock=True
            )
            require_module_access(workspace_id, APPOINTMENT_BOOKING)
            if resource_ids:
                require_module_access(workspace_id, RESOURCE_MANAGEMENT)

            def action():
                return callback(actor_type, actor_id, scope)

            if key is None:
                status, body = action()
                return IdempotencyOutcome(status=status, body=body, replayed=False)
            idem = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=actor_type,
                caller_id=actor_id,
                operation=operation,
                method="POST",
                route=route,
            )
            outcome = self.idempotency.run_atomic(idem, key, payload, action)
            if outcome.replayed:
                cached_entry = outcome.body.get("entry", outcome.body)
                entry = _locked_entry(workspace_id, cached_entry["id"], scope)
                if resource_ids:
                    validate_booking_resources(
                        workspace_id, entry.location_id, resource_ids, auth_scope=scope
                    )
                if "appointment" in outcome.body:
                    appointment = (
                        Appointment.objects.select_related("location")
                        .filter(workspace_id=workspace_id, pk=outcome.body["appointment"]["id"])
                        .first()
                    )
                    if appointment is None or not scope_allows_target(
                        scope,
                        branch_id=appointment.location.branch_id,
                        department_id=appointment.location.department_id,
                    ):
                        raise BookingNotFound
            return outcome

    @map_booking_dependencies()
    def create_entry(self, actor, workspace_id, values, request_id, *, idempotency_key=None):
        values, errors = validate_waitlist_create(values)
        if errors:
            raise WaitlistValidation(errors)
        payload = {
            k: (_utc_timestamp(v) if k in ("preferred_start", "preferred_end") else str(v))
            for k, v in values.items()
        }

        def action(actor_type, actor_id, scope):
            location = get_active_location_info(workspace_id, values["location_id"])
            if location is None or not scope_allows_target(
                scope, branch_id=location.branch_id, department_id=location.department_id
            ):
                raise BookingNotFound
            if get_active_capacity_customer(
                workspace_id, values["customer_id"]
            ) is None or not is_active_appointment_service(workspace_id, values["service_id"]):
                raise BookingNotFound
            if (
                values.get("provider_id")
                and provider_status_in_workspace(workspace_id, values["provider_id"]) != "active"
            ):
                raise BookingNotFound
            now = timezone.now()
            entry = AppointmentWaitlistEntry.objects.create(
                workspace_id=workspace_id,
                **values,
                branch_id=location.branch_id,
                department_id=location.department_id,
                created_at=now,
                updated_at=now,
            )
            _emit(entry, "added", actor_type, actor_id, request_id)
            return 201, _body(entry)

        return self._write(
            actor,
            workspace_id,
            "appointment_waitlist.create",
            "/v1/appointment_waitlist",
            idempotency_key,
            payload,
            action,
        )

    @map_booking_dependencies()
    def promote_entry(
        self,
        actor,
        workspace_id,
        entry_id,
        values,
        expected_etag,
        request_id,
        *,
        idempotency_key=None,
    ):
        values, errors = validate_waitlist_promote(values)
        if errors:
            raise WaitlistValidation(errors)
        payload = {
            "provider_id": str(values["provider_id"]),
            "starts_at": _utc_timestamp(values["starts_at"]),
            "resource_ids": [str(v) for v in values["resource_ids"]],
            "if_match": expected_etag,
        }

        def action(actor_type, actor_id, scope):
            entry = _locked_entry(workspace_id, entry_id, scope)
            _check_version(entry, expected_etag)
            if entry.status != "waiting":
                raise InvalidAppointmentTransition
            command = ReservationCommand(
                service_id=entry.service_id,
                provider_id=values["provider_id"],
                location_id=entry.location_id,
                customer_id=entry.customer_id,
                starts_at=values["starts_at"],
                resource_ids=values["resource_ids"],
            )
            _, appointment = _reserve_confirmed(
                workspace_id,
                command,
                command.starts_at,
                request_id,
                actor_type,
                actor_id,
                scope=scope,
                locks=self.locks,
            )
            entry.status = "promoted"
            entry.promoted_appointment_id = appointment["id"]
            entry.version += 1
            entry.updated_at = max(timezone.now(), entry.updated_at + timedelta(microseconds=1))
            entry.save(update_fields=["status", "promoted_appointment_id", "version", "updated_at"])
            _emit(entry, "promoted", actor_type, actor_id, request_id)
            return 200, {"entry": _body(entry), "appointment": appointment}

        return self._write(
            actor,
            workspace_id,
            "appointment_waitlist.promote",
            f"/v1/appointment_waitlist/{entry_id}/promote",
            idempotency_key,
            payload,
            action,
            resource_ids=values["resource_ids"],
        )

    @map_booking_dependencies()
    def cancel_entry(
        self, actor, workspace_id, entry_id, expected_etag, request_id, *, idempotency_key=None
    ):
        def action(actor_type, actor_id, scope):
            entry = _locked_entry(workspace_id, entry_id, scope)
            _check_version(entry, expected_etag)
            if entry.status != "waiting":
                raise InvalidAppointmentTransition
            entry.status = "cancelled"
            entry.version += 1
            entry.updated_at = max(timezone.now(), entry.updated_at + timedelta(microseconds=1))
            entry.save(update_fields=["status", "version", "updated_at"])
            _emit(entry, "cancelled", actor_type, actor_id, request_id)
            return 200, _body(entry)

        return self._write(
            actor,
            workspace_id,
            "appointment_waitlist.cancel",
            f"/v1/appointment_waitlist/{entry_id}/cancel",
            idempotency_key,
            {"if_match": expected_etag},
            action,
        )
