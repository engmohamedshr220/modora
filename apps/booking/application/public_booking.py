from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from django.db import transaction
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.application.availability import availability_snapshot
from apps.booking.application.notifications import enqueue_appointment_notification
from apps.booking.application.policies import workspace_booking_policy
from apps.booking.application.reservations import (
    _utc_timestamp,
    normalized_reservation_start,
    record_appointment_created,
    reservation_slot,
)
from apps.booking.domain.public_booking import (
    public_initial_state,
    validate_public_idempotency_key,
    validate_public_identity,
)
from apps.booking.models import Appointment
from apps.catalog.application.appointment_offerings import get_appointment_offering
from apps.catalog.application.ports import RateLimited
from apps.catalog.application.providers import shared_provider_context
from apps.catalog.application.publishing import published_profile_workspace_id
from apps.customers.application.appointment_customers import (
    allows_guest_appointments,
    normalize_appointment_contact,
    resolve_booking_customer,
)
from apps.customers.application.ports import CustomerConflict
from apps.identity.application.sessions import VerifiedBookingAccount
from apps.integrations.application.idempotency import IdempotencyScope
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import lock_workspace
from apps.workspaces.application.ports import EntitlementRequired
from apps.workspaces.domain.entitlements import (
    APPOINTMENT_BOOKING,
    PROFESSIONAL_PROFILE,
    SERVICE_CATALOG,
)


class BookingIdentityUnavailable(Exception):
    pass


class InvalidPublicBooking(Exception):
    pass


@dataclass(frozen=True)
class PublicReservationCommand:
    service_id: UUID
    provider_id: UUID
    location_id: UUID
    starts_at: datetime
    identity: str
    full_name: str = field(repr=False)
    email: str | None = field(default=None, repr=False)
    management_code: str | None = field(default=None, repr=False)


def _visible_booking_policy(workspace_id):
    if workspace_id is None:
        raise BookingNotFound
    try:
        for module in (PROFESSIONAL_PROFILE, SERVICE_CATALOG, APPOINTMENT_BOOKING):
            require_module_access(workspace_id, module)
    except EntitlementRequired as error:
        raise BookingNotFound from error
    policy = workspace_booking_policy(workspace_id)
    if not policy["public_booking_enabled"]:
        raise BookingNotFound
    return policy


def _public_offering(workspace_id, command):
    offering = get_appointment_offering(
        workspace_id, command.service_id, command.provider_id, command.location_id, public=True
    )
    if offering is None:
        raise BookingNotFound
    return offering


def _public_snapshot(appointment):
    deadline = appointment.approval_expires_at
    return {
        "id": str(appointment.pk),
        "service_id": str(appointment.service_id),
        "provider_id": str(appointment.provider_id),
        "location_id": str(appointment.location_id),
        "starts_at": _utc_timestamp(appointment.starts_at),
        "ends_at": _utc_timestamp(appointment.ends_at),
        "time_zone": appointment.time_zone,
        "status": appointment.status,
        "approval_expires_at": _utc_timestamp(deadline) if deadline else None,
        "version": appointment.version,
    }


@dataclass(frozen=True)
class _BookingContact:
    full_name: str = field(repr=False)
    email: str | None = field(repr=False)
    account: VerifiedBookingAccount | None = field(default=None, repr=False)
    guest_digest: str | None = field(default=None, repr=False)


def _reserve(workspace_id, offering, starts_at, policy, contact, request_id, *, locks=None):
    if locks is not None:
        linked_account_id, _ = shared_provider_context(workspace_id, offering.provider_id)
        if linked_account_id is not None:
            locks.lock_shared_provider(linked_account_id)
    now = timezone.now()
    slot = reservation_slot(workspace_id, offering, starts_at, now)
    status, deadline = public_initial_state(policy, now, slot.start)
    appointment_id = uuid4()
    customer_id = None
    account = contact.account
    if account is not None:
        try:
            customer_id = resolve_booking_customer(
                workspace_id, account, contact.full_name, request_id, appointment_id
            )
        except CustomerConflict as error:
            raise BookingIdentityUnavailable from error
    appointment = Appointment.objects.create(
        id=appointment_id,
        workspace_id=workspace_id,
        service_id=offering.service_id,
        provider_id=offering.provider_id,
        location_id=offering.location_id,
        customer_id=customer_id,
        booked_by_account_id=account.id if account else None,
        guest_full_name=contact.full_name if account is None else None,
        guest_email=contact.email if account is None else None,
        guest_access_digest=contact.guest_digest,
        starts_at=slot.start,
        ends_at=slot.end,
        occupied_start=slot.occupied_start,
        occupied_end=slot.occupied_end,
        status=status,
        approval_expires_at=deadline,
        time_zone=offering.time_zone,
        source=Appointment.Source.PUBLIC,
        created_at=now,
        updated_at=now,
    )
    record_appointment_created(appointment, request_id, "public", appointment.pk)
    enqueue_appointment_notification(
        appointment,
        "created_requested" if status == "requested" else "created_confirmed",
    )
    return 201, _public_snapshot(appointment)


class PublicBookingService:
    def __init__(self, admission, locks, idempotency, account, guest_digest, contact_fingerprint):
        self.admission = admission
        self.locks = locks
        self.idempotency = idempotency
        self.account = account
        self.guest_digest = guest_digest
        self.contact_fingerprint = contact_fingerprint

    def _admit(self, action, source):
        decision = self.admission.admit(action, source)
        if not decision.allowed:
            raise RateLimited(decision.retry_after)

    @map_booking_dependencies()
    def configuration(self, slug, source):
        self._admit("read", source)
        workspace_id = published_profile_workspace_id(slug)
        policy = _visible_booking_policy(workspace_id)
        return {
            "allow_guest_booking": allows_guest_appointments(workspace_id),
            "approval_required": policy["approval_required"],
        }

    @map_booking_dependencies()
    def availability(self, slug, source, query):
        self._admit("read", source)
        workspace_id = published_profile_workspace_id(slug)
        _visible_booking_policy(workspace_id)
        offering = _public_offering(workspace_id, query)
        return availability_snapshot(workspace_id, offering, query.local_date)

    @map_booking_dependencies()
    def create(self, slug, source, session_token, command, request_id, key):
        self._admit("write", source)
        try:
            validate_public_identity(command.identity, command.email, command.management_code)
            validate_public_idempotency_key(key)
            full_name, guest_email = normalize_appointment_contact(command.full_name, command.email)
        except ValueError as error:
            raise InvalidPublicBooking(str(error)) from error
        starts_at = normalized_reservation_start(command.starts_at)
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
            offering = _public_offering(workspace_id, command)

            if account is None:
                if not allows_guest_appointments(workspace_id):
                    raise BookingNotFound
                guest_digest = self.guest_digest(workspace_id, command.management_code)
                caller_type = "public_guest"
                caller_id = UUID(hex=guest_digest[:32])
            else:
                guest_digest = None
                caller_type = "public_account"
                caller_id = account.id
            contact = _BookingContact(full_name, guest_email, account, guest_digest)
            scope = IdempotencyScope(
                workspace_id=workspace_id,
                caller_type=caller_type,
                caller_id=caller_id,
                operation="appointment.reserve_public",
                method="POST",
                route="/v1/public/profiles/{slug}/appointments",
            )
            payload = {
                "service_id": str(command.service_id),
                "provider_id": str(command.provider_id),
                "location_id": str(command.location_id),
                "starts_at": _utc_timestamp(starts_at),
                "contact": self.contact_fingerprint(
                    full_name, account.canonical_email if account else guest_email
                ),
                "guest_access_digest": guest_digest,
            }
            return self.idempotency.run_atomic(
                scope,
                key,
                payload,
                lambda: _reserve(
                    workspace_id,
                    offering,
                    starts_at,
                    policy,
                    contact,
                    request_id,
                    locks=self.locks,
                ),
            )
