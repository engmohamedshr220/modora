from datetime import UTC, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, map_booking_dependencies
from apps.booking.domain.calendar import format_local_instant
from apps.booking.domain.notifications import (
    MAX_NOTIFICATION_ATTEMPTS,
    STALE_SENDING_SECONDS,
    next_retry_at,
    render_appointment_email,
)
from apps.booking.models import Appointment, AppointmentNotification
from apps.catalog.application.ports import ProviderValidation
from apps.catalog.application.providers import _paginate_queryset
from apps.workspaces.application.entitlements import require_module_access
from apps.workspaces.application.permissions import scope_allows_target
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING
from apps.workspaces.domain.permissions import READ_APPOINTMENTS
from modora.api.pagination import SignedCursorCodec

_NOTIFICATION_CURSOR = SignedCursorCodec("booking.appointment_notifications.cursor")


class MailDeliveryFailed(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _utc_timestamp(instant):
    return instant.astimezone(UTC).isoformat().replace("+00:00", "Z")


class InvalidNotificationCursor(Exception):
    pass


def _authorized_recipient(appointment) -> str | None:
    if appointment.customer_id is not None:
        if appointment.customer.workspace_id != appointment.workspace_id:
            return None
        return appointment.customer.email or None
    if appointment.source == Appointment.Source.PUBLIC:
        return appointment.guest_email or None
    return None


def _notification_locale(appointment) -> str:
    if appointment.customer_id is not None and appointment.customer.preferred_locale in (
        "ar",
        "en",
    ):
        return appointment.customer.preferred_locale
    if appointment.workspace.default_locale in ("ar", "en"):
        return appointment.workspace.default_locale
    return "en"


def _localized_name(value, locale: str) -> str:
    if isinstance(value, dict):
        return value.get(locale) or value.get("en") or value.get("ar") or ""
    return str(value or "")


def enqueue_appointment_notification(appointment, kind: str, *, broker=None):
    """Create an outbox row inside the caller's active transaction when an email is authorized."""
    if appointment.customer_id is not None:
        row_appt = (
            Appointment.objects.select_related("customer", "workspace")
            .filter(pk=appointment.pk, workspace_id=appointment.workspace_id)
            .first()
        )
        if row_appt is None:
            return None
    else:
        row_appt = appointment
    if not _authorized_recipient(row_appt):
        return None
    locale = _notification_locale(row_appt)
    now = timezone.now()
    notification = AppointmentNotification.objects.create(
        workspace_id=row_appt.workspace_id,
        appointment_id=row_appt.pk,
        kind=kind,
        channel="email",
        locale=locale,
        status=AppointmentNotification.Status.PENDING,
        attempt_count=0,
        next_retry_at=now,
        created_at=now,
        updated_at=now,
    )
    if broker is None:
        from apps.booking.bootstrap import notification_broker

        active_broker = notification_broker()
    else:
        active_broker = broker
    notification_id = str(notification.pk)
    transaction.on_commit(lambda: active_broker.enqueue(notification_id))
    return notification


def notification_snapshot(notification):
    return {
        "id": str(notification.pk),
        "appointment_id": str(notification.appointment_id),
        "kind": notification.kind,
        "channel": notification.channel,
        "locale": notification.locale,
        "status": notification.status,
        "attempt_count": notification.attempt_count,
        "next_retry_at": (
            _utc_timestamp(notification.next_retry_at) if notification.next_retry_at else None
        ),
        "last_attempt_at": (
            _utc_timestamp(notification.last_attempt_at) if notification.last_attempt_at else None
        ),
        "sent_at": _utc_timestamp(notification.sent_at) if notification.sent_at else None,
        "last_error_code": notification.last_error_code,
        "created_at": _utc_timestamp(notification.created_at),
        "updated_at": _utc_timestamp(notification.updated_at),
    }


class NotificationDeliveryService:
    def __init__(self, mail_adapter, clock=None):
        self.mail_adapter = mail_adapter
        self.clock = clock or timezone.now

    def deliver(self, notification_id: str) -> str:
        # Phase 1: short claim transaction
        now = self.clock()
        stale_cutoff = now - timedelta(seconds=STALE_SENDING_SECONDS)
        with transaction.atomic():
            row = (
                AppointmentNotification.objects.select_for_update(of=("self",), skip_locked=True)
                .select_related(
                    "appointment__service",
                    "appointment__provider",
                    "appointment__location",
                    "appointment__customer",
                )
                .filter(pk=notification_id)
                .filter(
                    Q(status=AppointmentNotification.Status.PENDING, next_retry_at__lte=now)
                    | Q(
                        status=AppointmentNotification.Status.SENDING,
                        last_attempt_at__lte=stale_cutoff,
                    )
                )
                .first()
            )
            if row is None:
                return "skipped"
            if row.attempt_count >= MAX_NOTIFICATION_ATTEMPTS:
                row.status = AppointmentNotification.Status.EXHAUSTED
                row.next_retry_at = None
                row.updated_at = max(now, row.updated_at + timedelta(microseconds=1))
                row.save(update_fields=["status", "next_retry_at", "updated_at"])
                return "exhausted"
            appt = row.appointment
            recipient = _authorized_recipient(appt)
            if not recipient:
                row.status = AppointmentNotification.Status.EXHAUSTED
                row.last_error_code = "recipient_missing"
                row.next_retry_at = None
                row.updated_at = max(now, row.updated_at + timedelta(microseconds=1))
                row.save(update_fields=["status", "last_error_code", "next_retry_at", "updated_at"])
                return "exhausted"
            row.status = AppointmentNotification.Status.SENDING
            row.attempt_count += 1
            row.last_attempt_at = now
            row.updated_at = max(now, row.updated_at + timedelta(microseconds=1))
            row.save(update_fields=["status", "attempt_count", "last_attempt_at", "updated_at"])
            attempt_count = row.attempt_count
            approval_expires_local = (
                format_local_instant(appt.approval_expires_at, appt.time_zone)
                if appt.approval_expires_at is not None
                else None
            )
            subject, body = render_appointment_email(
                row.kind,
                row.locale,
                service_name=_localized_name(appt.service.name, row.locale),
                provider_name=_localized_name(appt.provider.display_name, row.locale),
                location_name=_localized_name(appt.location.name, row.locale),
                local_starts_at=format_local_instant(appt.starts_at, appt.time_zone),
                local_ends_at=format_local_instant(appt.ends_at, appt.time_zone),
                time_zone=appt.time_zone,
                appointment_id=str(appt.pk),
                approval_expires_local=approval_expires_local,
            )

        # Phase 2: SMTP outside any database transaction or lock
        error_code = None
        try:
            self.mail_adapter.send(recipient, subject, body)
        except MailDeliveryFailed as error:
            error_code = error.code

        # Phase 3: short outcome transaction
        finished_at = self.clock()
        with transaction.atomic():
            row = AppointmentNotification.objects.select_for_update().get(pk=notification_id)
            if error_code is None:
                row.status = AppointmentNotification.Status.SENT
                row.sent_at = finished_at
                row.next_retry_at = None
                row.last_error_code = None
                outcome = "sent"
            else:
                retry_at = next_retry_at(attempt_count, finished_at)
                if retry_at is None:
                    row.status = AppointmentNotification.Status.EXHAUSTED
                    row.next_retry_at = None
                    outcome = "exhausted"
                else:
                    row.status = AppointmentNotification.Status.PENDING
                    row.next_retry_at = retry_at
                    outcome = "pending"
                row.last_error_code = error_code
            row.updated_at = max(finished_at, row.updated_at + timedelta(microseconds=1))
            row.save(
                update_fields=[
                    "status",
                    "sent_at",
                    "next_retry_at",
                    "last_error_code",
                    "updated_at",
                ]
            )
            return outcome

    def sweep(self, batch_size: int = 100) -> int:
        now = self.clock()
        stale_cutoff = now - timedelta(seconds=STALE_SENDING_SECONDS)
        ids = list(
            AppointmentNotification.objects.filter(
                Q(status=AppointmentNotification.Status.PENDING, next_retry_at__lte=now)
                | Q(
                    status=AppointmentNotification.Status.SENDING,
                    last_attempt_at__lte=stale_cutoff,
                )
            )
            .order_by("next_retry_at", "id")
            .values_list("id", flat=True)[:batch_size]
        )
        for notification_id in ids:
            self.deliver(str(notification_id))
        return len(ids)


class NotificationHistoryService:
    def __init__(self, authority):
        self.authority = authority

    @map_booking_dependencies()
    def list_for_appointment(self, actor, workspace_id, appointment_id, *, limit=25, cursor=None):
        _, _, auth_scope = self.authority.authorize_scoped(actor, workspace_id, READ_APPOINTMENTS)
        require_module_access(workspace_id, APPOINTMENT_BOOKING)
        appointment = (
            Appointment.objects.select_related("location")
            .filter(workspace_id=workspace_id, pk=appointment_id)
            .first()
        )
        if appointment is None or not scope_allows_target(
            auth_scope,
            branch_id=appointment.location.branch_id,
            department_id=appointment.location.department_id,
        ):
            raise BookingNotFound
        queryset = AppointmentNotification.objects.filter(
            workspace_id=workspace_id, appointment_id=appointment_id
        )
        try:
            rows, next_cursor, previous_cursor = _paginate_queryset(
                queryset, _NOTIFICATION_CURSOR, workspace_id, limit, cursor
            )
        except ProviderValidation as error:
            raise InvalidNotificationCursor from error
        return [notification_snapshot(row) for row in rows], next_cursor, previous_cursor
