from django.conf import settings

from apps.booking.application.authority import BookingAuthority
from apps.booking.application.availability import AvailabilityService
from apps.booking.application.calendar import CalendarService
from apps.booking.application.cancellations import CancellationService, PublicCancellationService
from apps.booking.application.decisions import DecisionService
from apps.booking.application.notifications import (
    NotificationDeliveryService,
    NotificationHistoryService,
)
from apps.booking.application.outcomes import OutcomeService
from apps.booking.application.policies import PolicyService
from apps.booking.application.public_booking import PublicBookingService
from apps.booking.application.rescheduling import PublicRescheduleService, RescheduleService
from apps.booking.application.reservations import ReservationService
from apps.booking.infrastructure.notifications import (
    CeleryNotificationBroker,
    SmtpAppointmentMailAdapter,
)
from apps.booking.infrastructure.public_booking import (
    PublicBookingAdmission,
    guest_access_digest,
    public_contact_fingerprint,
)
from apps.catalog.infrastructure.locks import PostgresLocks
from apps.catalog.infrastructure.rate_limits import ProviderAdmission
from apps.identity.application.sessions import (
    current_account_id,
    locked_account_id,
    locked_booking_account,
)
from apps.integrations.application.idempotency import IdempotencyService


def _booking_authority(namespace):
    return BookingAuthority(
        current_account_id,
        locked_account_id,
        ProviderAdmission(settings.REGISTRATION_REDIS_URL, namespace),
    )


def policy_service():
    return PolicyService(_booking_authority("modora:booking:policy:v1"), PostgresLocks())


def availability_service():
    return AvailabilityService(_booking_authority("modora:booking:availability:v1"))


def reservation_service():
    return ReservationService(
        _booking_authority("modora:booking:reservation:v1"), PostgresLocks(), IdempotencyService()
    )


def decision_service():
    return DecisionService(
        _booking_authority("modora:booking:decisions:v1"), PostgresLocks(), IdempotencyService()
    )


def public_booking_service():
    return PublicBookingService(
        PublicBookingAdmission(settings.REGISTRATION_REDIS_URL, settings.PUBLIC_BOOKING_LIMITS),
        PostgresLocks(),
        IdempotencyService(),
        locked_booking_account,
        guest_access_digest,
        public_contact_fingerprint,
    )


def reschedule_service():
    return RescheduleService(
        _booking_authority("modora:booking:rescheduling:v1"), PostgresLocks(), IdempotencyService()
    )


def public_reschedule_service():
    return PublicRescheduleService(
        PublicBookingAdmission(settings.REGISTRATION_REDIS_URL, settings.PUBLIC_BOOKING_LIMITS),
        PostgresLocks(),
        IdempotencyService(),
        locked_booking_account,
        guest_access_digest,
    )


def cancellation_service():
    return CancellationService(
        _booking_authority("modora:booking:cancellations:v1"), PostgresLocks(), IdempotencyService()
    )


def public_cancellation_service():
    return PublicCancellationService(
        PublicBookingAdmission(settings.REGISTRATION_REDIS_URL, settings.PUBLIC_BOOKING_LIMITS),
        PostgresLocks(),
        IdempotencyService(),
        locked_booking_account,
        guest_access_digest,
    )


def outcome_service():
    return OutcomeService(
        _booking_authority("modora:booking:outcomes:v1"), PostgresLocks(), IdempotencyService()
    )


def calendar_service():
    return CalendarService(_booking_authority("modora:booking:calendar:v1"))


def notification_delivery_service():
    return NotificationDeliveryService(SmtpAppointmentMailAdapter())


def notification_history_service():
    return NotificationHistoryService(_booking_authority("modora:booking:notifications:v1"))


def notification_broker():
    return CeleryNotificationBroker()


def schedule_coordination_service():
    from apps.booking.application.coordination import ScheduleCoordinationService

    return ScheduleCoordinationService(
        _booking_authority("modora:booking:schedule_coordination:v1")
    )


def room_coordination_service():
    from apps.booking.application.room_coordination import RoomCoordinationService

    return RoomCoordinationService(_booking_authority("modora:booking:room_coordination:v1"))


def transfer_service():
    from apps.booking.application.transfers import TransferService

    return TransferService(
        _booking_authority("modora:booking:transfer:v1"), PostgresLocks(), IdempotencyService()
    )


def waitlist_service():
    from apps.booking.application.waitlist import WaitlistService

    return WaitlistService(
        _booking_authority("modora:booking:waitlist:v1"), PostgresLocks(), IdempotencyService()
    )


def occurrence_service():
    from apps.booking.application.occurrences import OccurrenceService

    return OccurrenceService(
        _booking_authority("modora:booking:occurrences:v1"), PostgresLocks(), IdempotencyService()
    )


def capacity_booking_service():
    from apps.booking.application.capacity_bookings import CapacityBookingService

    return CapacityBookingService(
        _booking_authority("modora:booking:capacity_bookings:v1"),
        PostgresLocks(),
        IdempotencyService(),
    )


def capacity_hold_expiry_service():
    from apps.booking.application.capacity_expiry import CapacityHoldExpiryService

    return CapacityHoldExpiryService(PostgresLocks())


def free_busy_service():
    from apps.booking.application.free_busy import FreeBusyService

    return FreeBusyService(
        _booking_authority("modora:booking:free_busy:v1"),
        PostgresLocks(),
        IdempotencyService(),
    )
