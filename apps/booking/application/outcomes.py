from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.application.decisions import InvalidAppointmentTransition
from apps.booking.application.reservations import appointment_snapshot
from apps.booking.domain.outcomes import validate_outcome_transition
from apps.booking.models import Appointment
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import IdempotencyOutcome, IdempotencyScope
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING
from apps.workspaces.domain.permissions import WRITE_APPOINTMENTS


def _record_outcome_event(appointment, previous_status, request_id, actor_type, actor_id):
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


class OutcomeService:
    def __init__(self, authority, locks, idempotency):
        self.authority = authority
        self.locks = locks
        self.idempotency = idempotency

    @map_booking_dependencies()
    def record_outcome(
        self, actor, workspace_id, appointment_id, action, request_id, *, idempotency_key=None
    ):
        self.authority.authorize(actor, workspace_id, WRITE_APPOINTMENTS, write=True)
        with transaction.atomic():
            self.locks.set_timeout()
            actor_type, actor_id = self.authority.authorize(
                actor, workspace_id, WRITE_APPOINTMENTS, write=True, lock=True
            )
            require_module_access(workspace_id, APPOINTMENT_BOOKING)

            def _apply():
                appointment = (
                    Appointment.objects.select_for_update()
                    .filter(workspace_id=workspace_id, pk=appointment_id)
                    .first()
                )
                if appointment is None:
                    raise BookingNotFound
                now = timezone.now()
                previous_status = appointment.status
                try:
                    next_status = validate_outcome_transition(
                        previous_status, appointment.starts_at, now, action
                    )
                except ValueError as error:
                    raise InvalidAppointmentTransition from error
                appointment.status = next_status
                appointment.version += 1
                appointment.updated_at = max(
                    now, appointment.updated_at + timedelta(microseconds=1)
                )
                appointment.save(update_fields=["status", "version", "updated_at"])
                _record_outcome_event(
                    appointment, previous_status, request_id, actor_type, actor_id
                )
                return 200, appointment_snapshot(appointment)

            if idempotency_key is None:
                status_code, body = _apply()
                return IdempotencyOutcome(status=status_code, body=body, replayed=False)

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=actor_type,
                caller_id=actor_id,
                operation="appointment.outcome",
                method="POST",
                route=f"/v1/appointments/{appointment_id}/{action}",
            )
            payload = {"appointment_id": str(appointment_id), "action": action}
            return self.idempotency.run_atomic(scope, idempotency_key, payload, _apply)
