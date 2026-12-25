import contextlib
from smtplib import SMTPException

from django.conf import settings
from django.core.mail import send_mail

from apps.booking.application.notifications import MailDeliveryFailed


class SmtpAppointmentMailAdapter:
    def send(self, recipient: str, subject: str, body: str) -> None:
        if not (
            getattr(settings, "APPOINTMENT_MAIL_ENABLED", False)
            or getattr(settings, "REGISTRATION_MAIL_ENABLED", False)
        ):
            raise MailDeliveryFailed("mail_disabled")
        try:
            send_mail(
                subject=subject,
                message=body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[recipient],
                fail_silently=False,
            )
        except (OSError, SMTPException) as error:
            raise MailDeliveryFailed("smtp_unavailable") from error


class CeleryNotificationBroker:
    def enqueue(self, notification_id: str) -> None:
        from apps.booking.tasks import deliver_appointment_notification

        # Row remains pending for the periodic Celery Beat sweep.
        with contextlib.suppress(Exception):
            deliver_appointment_notification.delay(notification_id)
