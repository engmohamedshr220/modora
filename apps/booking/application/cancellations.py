import hmac
from dataclasses import dataclass, field
from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.application.decisions import InvalidAppointmentTransition
from apps.booking.application.notifications import enqueue_appointment_notification
from apps.booking.application.public_booking import (
    InvalidPublicBooking,
    _public_snapshot,
    _visible_booking_policy,
)
from apps.booking.application.reservations import appointment_snapshot
from apps.booking.domain.cancellations import (
    validate_cancellation_eligibility,
    validate_public_reschedule_identity,
)
from apps.booking.domain.public_booking import validate_public_idempotency_key
from apps.booking.models import Appointment
from apps.catalog.application.ports import RateLimited
from apps.catalog.application.publishing import published_profile_workspace_id
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import IdempotencyOutcome, IdempotencyScope
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import lock_workspace, scope_allows_target
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING
from apps.workspaces.domain.permissions import WRITE_APPOINTMENTS


@dataclass(frozen=True)
class PublicCancelCommand:
    identity: str
    management_code: str | None = field(default=None, repr=False)


def _record_cancelled_event(appointment, previous_status, request_id, actor_type, actor_id):
    snapshot = appointment_snapshot(appointment)
    record_event(
        workspace_id=appointment.workspace_id,
        event_type="appointment.cancelled",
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


def _apply_cancel(appointment, request_id, *, actor_type, actor_id, public=False, policy=None):
    now = timezone.now()
    previous_status = appointment.status
    cutoff = policy["public_change_cutoff_minutes"] if policy is not None else None
    try:
        validate_cancellation_eligibility(
            previous_status,
            appointment.starts_at,
            appointment.approval_expires_at,
            now,
            public=public,
            cutoff_minutes=cutoff,
        )
    except ValueError as error:
        raise InvalidAppointmentTransition from error
    appointment.status = Appointment.Status.CANCELLED
    appointment.version += 1
    appointment.updated_at = max(now, appointment.updated_at + timedelta(microseconds=1))
    appointment.save(update_fields=["status", "version", "updated_at"])
    _record_cancelled_event(appointment, previous_status, request_id, actor_type, actor_id)
    enqueue_appointment_notification(appointment, "cancelled")
    return 200, _public_snapshot(appointment) if public else appointment_snapshot(appointment)


class CancellationService:
    def __init__(self, authority, locks, idempotency):
        self.authority = authority
        self.locks = locks
        self.idempotency = idempotency

    @map_booking_dependencies()
    def cancel(self, actor, workspace_id, appointment_id, request_id, *, idempotency_key=None):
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
                return _apply_cancel(
                    appointment,
                    request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                )

            if idempotency_key is None:
                status_code, body = _apply()
                return IdempotencyOutcome(status=status_code, body=body, replayed=False)

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=actor_type,
                caller_id=actor_id,
                operation="appointment.cancel",
                method="POST",
                route=f"/v1/appointments/{appointment_id}/cancel",
            )
            payload = {"appointment_id": str(appointment_id)}
            return self.idempotency.run_atomic(scope, idempotency_key, payload, _apply)


class PublicCancellationService:
    def __init__(self, admission, locks, idempotency, account, guest_digest):
        self.admission = admission
        self.locks = locks
        self.idempotency = idempotency
        self.account = account
        self.guest_digest = guest_digest

    def _admit(self, source):
        decision = self.admission.admit("write", source)
        if not decision.allowed:
            raise RateLimited(decision.retry_after)

    @map_booking_dependencies()
    def cancel(self, slug, source, session_token, appointment_id, command, request_id, key):
        self._admit(source)
        try:
            validate_public_reschedule_identity(command.identity, command.management_code)
            validate_public_idempotency_key(key)
        except ValueError as error:
            raise InvalidPublicBooking(str(error)) from error
        workspace_id = published_profile_workspace_id(slug)
        _visible_booking_policy(workspace_id)

        with transaction.atomic():
            self.locks.set_timeout()
            account = self.account(session_token) if command.identity == "account" else None
            if (
                not lock_workspace(workspace_id)
                or published_profile_workspace_id(slug) != workspace_id
            ):
                raise BookingNotFound
            policy = _visible_booking_policy(workspace_id)
            appointment = (
                Appointment.objects.select_for_update()
                .filter(workspace_id=workspace_id, pk=appointment_id)
                .first()
            )
            if appointment is None:
                raise BookingNotFound

            if account is not None:
                if appointment.booked_by_account_id != account.id:
                    raise BookingNotFound
                guest_digest = None
                caller_type = "public_account"
                caller_id = account.id
            else:
                guest_digest = self.guest_digest(workspace_id, command.management_code)
                if (
                    appointment.booked_by_account_id is not None
                    or appointment.guest_access_digest is None
                    or not hmac.compare_digest(guest_digest, appointment.guest_access_digest)
                ):
                    raise BookingNotFound
                caller_type = "public_guest"
                caller_id = UUID(hex=guest_digest[:32])

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="appointment.cancel_public",
                method="POST",
                route=f"/v1/public/profiles/{{slug}}/appointments/{appointment_id}/cancel",
            )
            payload = {
                "appointment_id": str(appointment_id),
                "guest_access_digest": guest_digest,
            }
            return self.idempotency.run_atomic(
                scope,
                key,
                payload,
                lambda: _apply_cancel(
                    appointment,
                    request_id,
                    actor_type="public",
                    actor_id=appointment.pk,
                    public=True,
                    policy=policy,
                ),
            )
