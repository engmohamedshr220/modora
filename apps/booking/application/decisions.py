from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.application.calendar import apply_appointment_filters
from apps.booking.application.notifications import enqueue_appointment_notification
from apps.booking.application.reservations import appointment_snapshot
from apps.booking.domain.decisions import validate_decision
from apps.booking.models import Appointment
from apps.catalog.application.ports import ProviderValidation
from apps.catalog.application.providers import _paginate_queryset
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import IdempotencyOutcome, IdempotencyScope
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import scope_allows_target, scope_location_filter
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING, RESOURCE_MANAGEMENT
from apps.workspaces.domain.permissions import READ_APPOINTMENTS, WRITE_APPOINTMENTS
from modora.api.pagination import SignedCursorCodec

_APPOINTMENT_CURSOR = SignedCursorCodec("booking.appointments.cursor")


class InvalidAppointmentTransition(Exception):
    pass


class InvalidAppointmentCursor(Exception):
    pass


class InvalidAppointmentFilter(Exception):
    pass


def _record_decision_event(appointment, previous_status, request_id, actor_type, actor_id):
    snapshot = appointment_snapshot(appointment)
    record_event(
        workspace_id=appointment.workspace_id,
        event_type=f"appointment.{appointment.status}",
        occurred_at=appointment.updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "appointment",
            **{
                key: snapshot[key]
                for key in (
                    "id",
                    "service_id",
                    "provider_id",
                    "location_id",
                    "resource_ids",
                    "starts_at",
                    "ends_at",
                    "status",
                    "version",
                    "updated_at",
                )
            },
            "previous_status": previous_status,
        },
    )


class DecisionService:
    def __init__(self, authority, locks, idempotency):
        self.authority = authority
        self.locks = locks
        self.idempotency = idempotency

    @map_booking_dependencies()
    def list_appointments(
        self,
        actor,
        workspace_id,
        *,
        status=None,
        provider_id=None,
        location_id=None,
        service_id=None,
        customer_id=None,
        resource_id=None,
        starts_from=None,
        starts_to=None,
        limit=25,
        cursor=None,
    ):
        _, _, auth_scope = self.authority.authorize_scoped(actor, workspace_id, READ_APPOINTMENTS)
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        if resource_id is not None:
            require_module_access(workspace_id, RESOURCE_MANAGEMENT)
        queryset = Appointment.objects.filter(
            scope_location_filter(auth_scope, prefix="location__"),
            workspace_id=workspace_id,
        ).prefetch_related("resource_links")
        try:
            queryset = apply_appointment_filters(
                queryset,
                status=status,
                provider_id=provider_id,
                location_id=location_id,
                service_id=service_id,
                customer_id=customer_id,
                resource_id=resource_id,
                starts_from=starts_from,
                starts_to=starts_to,
            )
        except ValueError as error:
            raise InvalidAppointmentFilter(str(error)) from error
        try:
            rows, next_cursor, previous_cursor = _paginate_queryset(
                queryset, _APPOINTMENT_CURSOR, workspace_id, limit, cursor
            )
        except ProviderValidation as error:
            raise InvalidAppointmentCursor from error
        return [appointment_snapshot(row) for row in rows], next_cursor, previous_cursor

    @map_booking_dependencies()
    def decide(
        self, actor, workspace_id, appointment_id, decision, request_id, *, idempotency_key=None
    ):
        self.authority.authorize(actor, workspace_id, WRITE_APPOINTMENTS, write=True)
        with transaction.atomic():
            self.locks.set_timeout()
            actor_type, actor_id, auth_scope = self.authority.authorize_scoped(
                actor, workspace_id, WRITE_APPOINTMENTS, write=True, lock=True
            )
            require_module_access(workspace_id, APPOINTMENT_BOOKING)

            def _apply():
                appointment = (
                    Appointment.objects.select_related("location")
                    .select_for_update(of=("self",))
                    .filter(workspace_id=workspace_id, pk=appointment_id)
                    .first()
                )
                if appointment is None or not scope_allows_target(
                    auth_scope,
                    branch_id=appointment.location.branch_id,
                    department_id=appointment.location.department_id,
                ):
                    raise BookingNotFound
                now = timezone.now()
                previous_status = appointment.status
                try:
                    next_status = validate_decision(
                        appointment.status, appointment.approval_expires_at, now, decision
                    )
                except ValueError as error:
                    raise InvalidAppointmentTransition from error
                appointment.status = next_status
                appointment.version += 1
                appointment.updated_at = max(
                    now, appointment.updated_at + timedelta(microseconds=1)
                )
                appointment.save(update_fields=["status", "version", "updated_at"])
                _record_decision_event(
                    appointment, previous_status, request_id, actor_type, actor_id
                )
                enqueue_appointment_notification(appointment, appointment.status)
                return 200, appointment_snapshot(appointment)

            if idempotency_key is None:
                status_code, body = _apply()
                return IdempotencyOutcome(status=status_code, body=body, replayed=False)

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=actor_type,
                caller_id=actor_id,
                operation="appointment.decision",
                method="POST",
                route=f"/v1/appointments/{appointment_id}/{decision}",
            )
            payload = {
                "appointment_id": str(appointment_id),
                "decision": decision,
            }
            return self.idempotency.run_atomic(scope, idempotency_key, payload, _apply)
