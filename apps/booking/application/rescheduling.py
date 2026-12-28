import hmac
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.application.availability import validate_booking_resources
from apps.booking.application.decisions import InvalidAppointmentTransition
from apps.booking.application.notifications import enqueue_appointment_notification
from apps.booking.application.public_booking import (
    InvalidPublicBooking,
    _public_snapshot,
    _visible_booking_policy,
)
from apps.booking.application.reservations import (
    BookingConflict,
    InvalidReservationStart,
    _utc_timestamp,
    appointment_snapshot,
    normalized_reservation_start,
    reservation_slot,
)
from apps.booking.domain.public_booking import validate_public_idempotency_key
from apps.booking.domain.rescheduling import (
    rescheduled_approval_deadline,
    validate_public_reschedule_identity,
    validate_reschedule_eligibility,
)
from apps.booking.models import Appointment, AppointmentResource
from apps.catalog.application.appointment_offerings import get_appointment_offering
from apps.catalog.application.ports import RateLimited
from apps.catalog.application.providers import shared_provider_context
from apps.catalog.application.publishing import published_profile_workspace_id
from apps.integrations.application.events import record_event
from apps.integrations.application.idempotency import IdempotencyOutcome, IdempotencyScope
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import (
    WORKSPACE_WIDE_SCOPE,
    lock_workspace,
    scope_allows_target,
)
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING, RESOURCE_MANAGEMENT
from apps.workspaces.domain.permissions import WRITE_APPOINTMENTS


@dataclass(frozen=True)
class PublicRescheduleCommand:
    starts_at: datetime
    identity: str
    management_code: str | None = field(default=None, repr=False)


def _record_rescheduled_event(
    appointment,
    previous_starts_at,
    previous_ends_at,
    request_id,
    actor_type,
    actor_id,
    *,
    previous_resource_ids=(),
    resource_ids=(),
):
    snapshot = appointment_snapshot(appointment, resource_ids=resource_ids)
    record_event(
        workspace_id=appointment.workspace_id,
        event_type="appointment.rescheduled",
        occurred_at=appointment.updated_at,
        request_id=request_id,
        actor_type=actor_type,
        actor_id=actor_id,
        data={
            "object": "appointment",
            "id": snapshot["id"],
            "service_id": snapshot["service_id"],
            "provider_id": snapshot["provider_id"],
            "location_id": snapshot["location_id"],
            "previous_resource_ids": [str(uid) for uid in previous_resource_ids],
            "resource_ids": snapshot["resource_ids"],
            "previous_starts_at": _utc_timestamp(previous_starts_at),
            "previous_ends_at": _utc_timestamp(previous_ends_at),
            "starts_at": snapshot["starts_at"],
            "ends_at": snapshot["ends_at"],
            "status": snapshot["status"],
            "version": snapshot["version"],
            "updated_at": snapshot["updated_at"],
        },
    )


def _apply_reschedule(
    workspace_id,
    appointment,
    new_starts_at,
    request_id,
    *,
    actor_type,
    actor_id,
    public=False,
    policy=None,
    locks=None,
    resource_ids=None,
    auth_scope=WORKSPACE_WIDE_SCOPE,
):
    now = timezone.now()
    cutoff = policy["public_change_cutoff_minutes"] if policy is not None else None
    try:
        validate_reschedule_eligibility(
            appointment.status,
            appointment.starts_at,
            appointment.approval_expires_at,
            now,
            public=public,
            cutoff_minutes=cutoff,
        )
    except ValueError as error:
        raise InvalidAppointmentTransition from error
    if new_starts_at == appointment.starts_at and resource_ids is None:
        raise InvalidReservationStart
    existing_resource_ids = tuple(
        sorted(
            appointment.resource_links.values_list("resource_id", flat=True),
            key=str,
        )
    )
    target_resource_ids = existing_resource_ids if resource_ids is None else resource_ids
    if new_starts_at == appointment.starts_at and target_resource_ids == existing_resource_ids:
        raise InvalidReservationStart
    if target_resource_ids:
        try:
            require_module_access(workspace_id, RESOURCE_MANAGEMENT)
        except EntitlementRequired as error:
            if public:
                raise BookingNotFound from error
            raise
    offering = get_appointment_offering(
        workspace_id,
        appointment.service_id,
        appointment.provider_id,
        appointment.location_id,
        public=public,
    )
    if offering is None:
        raise BookingNotFound if public else BookingConflict
    if target_resource_ids:
        if resource_ids is None:
            validate_booking_resources(
                workspace_id,
                appointment.location_id,
                target_resource_ids,
                auth_scope=WORKSPACE_WIDE_SCOPE,
                missing_error=BookingNotFound if public else BookingConflict,
            )
        else:
            validate_booking_resources(
                workspace_id,
                appointment.location_id,
                target_resource_ids,
                auth_scope=auth_scope,
                missing_error=BookingNotFound,
            )
    if locks is not None:
        linked_account_id, _ = shared_provider_context(workspace_id, offering.provider_id)
        if linked_account_id is not None:
            locks.lock_shared_provider(linked_account_id)
    slot = reservation_slot(
        workspace_id,
        offering,
        new_starts_at,
        now,
        exclude_appointment_id=appointment.pk,
        resource_ids=target_resource_ids,
    )
    previous_starts_at = appointment.starts_at
    previous_ends_at = appointment.ends_at
    appointment.starts_at = slot.start
    appointment.ends_at = slot.end
    appointment.occupied_start = slot.occupied_start
    appointment.occupied_end = slot.occupied_end
    appointment.time_zone = offering.time_zone
    appointment.approval_expires_at = rescheduled_approval_deadline(
        appointment.status, appointment.approval_expires_at, slot.start
    )
    appointment.version += 1
    appointment.updated_at = max(now, appointment.updated_at + timedelta(microseconds=1))
    appointment.save(
        update_fields=[
            "starts_at",
            "ends_at",
            "occupied_start",
            "occupied_end",
            "time_zone",
            "approval_expires_at",
            "version",
            "updated_at",
        ]
    )
    if resource_ids is not None and target_resource_ids != existing_resource_ids:
        removed = set(existing_resource_ids) - set(target_resource_ids)
        added = [rid for rid in target_resource_ids if rid not in set(existing_resource_ids)]
        if removed:
            AppointmentResource.objects.filter(
                workspace_id=workspace_id, appointment=appointment, resource_id__in=removed
            ).delete()
        if added:
            AppointmentResource.objects.bulk_create(
                [
                    AppointmentResource(
                        workspace_id=workspace_id,
                        appointment=appointment,
                        resource_id=rid,
                    )
                    for rid in added
                ]
            )
    _record_rescheduled_event(
        appointment,
        previous_starts_at,
        previous_ends_at,
        request_id,
        actor_type,
        actor_id,
        previous_resource_ids=existing_resource_ids,
        resource_ids=target_resource_ids,
    )
    enqueue_appointment_notification(appointment, "rescheduled")
    return 200, (
        _public_snapshot(appointment)
        if public
        else appointment_snapshot(appointment, resource_ids=target_resource_ids)
    )


class RescheduleService:
    def __init__(self, authority, locks, idempotency):
        self.authority = authority
        self.locks = locks
        self.idempotency = idempotency

    @map_booking_dependencies()
    def reschedule(
        self,
        actor,
        workspace_id,
        appointment_id,
        starts_at,
        request_id,
        *,
        idempotency_key=None,
        resource_ids=None,
    ):
        self.authority.authorize(actor, workspace_id, WRITE_APPOINTMENTS, write=True)
        new_starts_at = normalized_reservation_start(starts_at)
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
                return _apply_reschedule(
                    workspace_id,
                    appointment,
                    new_starts_at,
                    request_id,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    locks=self.locks,
                    resource_ids=resource_ids,
                    auth_scope=auth_scope,
                )

            if idempotency_key is None:
                status_code, body = _apply()
                return IdempotencyOutcome(status=status_code, body=body, replayed=False)

            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=actor_type,
                caller_id=actor_id,
                operation="appointment.reschedule",
                method="POST",
                route=f"/v1/appointments/{appointment_id}/reschedule",
            )
            payload = {
                "appointment_id": str(appointment_id),
                "starts_at": _utc_timestamp(new_starts_at),
            }
            if resource_ids is not None:
                payload["resource_ids"] = [str(uid) for uid in resource_ids]
            return self.idempotency.run_atomic(scope, idempotency_key, payload, _apply)


class PublicRescheduleService:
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
    def reschedule(self, slug, source, session_token, appointment_id, command, request_id, key):
        self._admit(source)
        try:
            validate_public_reschedule_identity(command.identity, command.management_code)
            validate_public_idempotency_key(key)
        except ValueError as error:
            raise InvalidPublicBooking(str(error)) from error
        new_starts_at = normalized_reservation_start(command.starts_at)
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
                operation="appointment.reschedule_public",
                method="POST",
                route=f"/v1/public/profiles/{{slug}}/appointments/{appointment_id}/reschedule",
            )
            payload = {
                "appointment_id": str(appointment_id),
                "starts_at": _utc_timestamp(new_starts_at),
                "guest_access_digest": guest_digest,
            }
            return self.idempotency.run_atomic(
                scope,
                key,
                payload,
                lambda: _apply_reschedule(
                    workspace_id,
                    appointment,
                    new_starts_at,
                    request_id,
                    actor_type="public",
                    actor_id=appointment.pk,
                    public=True,
                    policy=policy,
                    locks=self.locks,
                ),
            )
