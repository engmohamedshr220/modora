from datetime import timedelta
from uuid import uuid4

from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from apps.booking.application.notifications import (
    MailDeliveryFailed,
    NotificationDeliveryService,
    enqueue_appointment_notification,
)
from apps.booking.domain.notifications import (
    MAX_NOTIFICATION_ATTEMPTS,
    STALE_SENDING_SECONDS,
    next_retry_at,
    render_appointment_email,
)
from apps.booking.models import Appointment, AppointmentNotification
from apps.booking.tests.test_reservations import COLLECTION, ReservationFixture
from apps.catalog.tests.test_schedules import BROWSER


class FakeMailAdapter:
    def __init__(self, *, fail_code=None):
        self.fail_code = fail_code
        self.sent = []
        self.in_atomic_during_send = []

    def send(self, recipient, subject, body):
        self.in_atomic_during_send.append(connection.in_atomic_block)
        if self.fail_code is not None:
            raise MailDeliveryFailed(self.fail_code)
        self.sent.append((recipient, subject, body))


@BROWSER
class AppointmentNotificationTests(ReservationFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.customer.email = "customer@example.invalid"
        self.customer.preferred_locale = "ar"
        self.customer.save(update_fields=["email", "preferred_locale"])
        self.read_credential = self.make_credential(["appointments:read"])

    def make_appointment(
        self, *, customer=None, source=Appointment.Source.DASHBOARD, guest_email=None
    ):
        now = timezone.now()
        return Appointment.objects.create(
            workspace_id=self.workspace,
            service_id=self.offering.pk,
            provider_id=self.provider.pk,
            location_id=self.location.pk,
            customer_id=customer.pk if customer is not None else None,
            guest_full_name="Guest" if guest_email else None,
            guest_email=guest_email,
            guest_access_digest=("a" * 64) if guest_email else None,
            starts_at=self.start,
            ends_at=self.start + timedelta(minutes=30),
            occupied_start=self.start,
            occupied_end=self.start + timedelta(minutes=30),
            status=Appointment.Status.CONFIRMED,
            time_zone=self.location.time_zone,
            source=source,
            created_at=now,
            updated_at=now,
        )

    def test_enqueue_deliver_lock_free_and_privacy_safe_history(self):
        appt = self.make_appointment(customer=self.customer)
        notif = enqueue_appointment_notification(appt, "created_confirmed")
        self.assertIsNotNone(notif)
        self.assertEqual(notif.locale, "ar")
        self.assertEqual(notif.status, "pending")

        mail = FakeMailAdapter()
        service = NotificationDeliveryService(mail)
        self.assertEqual(service.deliver(str(notif.pk)), "sent")
        self.assertEqual(len(mail.sent), 1)
        recipient, subject, body = mail.sent[0]
        self.assertEqual(recipient, "customer@example.invalid")
        self.assertIn("الموعد", subject)
        self.assertIn(str(appt.pk), body)

        response = self.client.get(
            f"{COLLECTION}/{appt.pk}/notifications",
            HTTP_MODORA_WORKSPACE=str(self.workspace),
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["Cache-Control"], "no-store")
        payload = response.json()
        self.assertEqual(len(payload["results"]), 1)
        self.assertEqual(payload["results"][0]["status"], "sent")
        self.assertNotIn("customer@example.invalid", response.content.decode())
        self.assertNotIn(body, response.content.decode())

        self.assertEqual(
            self.client.get(
                f"{COLLECTION}/{uuid4()}/notifications",
                HTTP_MODORA_WORKSPACE=str(self.workspace),
            ).status_code,
            404,
        )

    def test_retry_backoff_exhaustion_and_stale_sweep(self):
        appt = self.make_appointment(
            source=Appointment.Source.PUBLIC, guest_email="guest@example.invalid"
        )
        notif = enqueue_appointment_notification(appt, "created_confirmed")
        self.assertIsNotNone(notif)
        now = timezone.now()
        mail = FakeMailAdapter(fail_code="smtp_unavailable")
        service = NotificationDeliveryService(mail, clock=lambda: now)

        for attempt in range(1, MAX_NOTIFICATION_ATTEMPTS):
            self.assertEqual(service.deliver(str(notif.pk)), "pending")
            notif.refresh_from_db()
            self.assertEqual(notif.attempt_count, attempt)
            self.assertIsNotNone(notif.next_retry_at)
            AppointmentNotification.objects.filter(pk=notif.pk).update(next_retry_at=now)

        self.assertEqual(service.deliver(str(notif.pk)), "exhausted")
        notif.refresh_from_db()
        self.assertEqual(notif.status, "exhausted")
        self.assertEqual(notif.last_error_code, "smtp_unavailable")
        self.assertIsNone(next_retry_at(MAX_NOTIFICATION_ATTEMPTS, now))

        # Stale sending recovery
        stale_notif = enqueue_appointment_notification(appt, "cancelled")
        AppointmentNotification.objects.filter(pk=stale_notif.pk).update(
            status="sending",
            last_attempt_at=now - timedelta(seconds=STALE_SENDING_SECONDS + 5),
        )
        ok_service = NotificationDeliveryService(FakeMailAdapter(), clock=lambda: now)
        self.assertEqual(ok_service.sweep(), 1)
        stale_notif.refresh_from_db()
        self.assertEqual(stale_notif.status, "sent")

    def test_no_email_skips_enqueue_and_templates_exclude_secrets(self):
        self.customer.email = None
        self.customer.save(update_fields=["email"])
        appt = self.make_appointment(customer=self.customer)
        self.assertIsNone(enqueue_appointment_notification(appt, "created_confirmed"))
        self.assertEqual(AppointmentNotification.objects.count(), 0)

        subject, body = render_appointment_email(
            "rescheduled",
            "en",
            service_name="Consultation",
            provider_name="Dr. Ahmed",
            location_name="Cairo Clinic",
            local_starts_at="2027-01-10T10:00:00+02:00",
            local_ends_at="2027-01-10T10:30:00+02:00",
            time_zone="Africa/Cairo",
            appointment_id=str(appt.pk),
        )
        self.assertIn("rescheduled", subject.lower())
        self.assertNotIn("management_code", body)


@BROWSER
class AppointmentNotificationDeliveryTransactionTests(ReservationFixture, TransactionTestCase):
    def test_smtp_delivery_runs_outside_atomic_transaction(self):
        self.customer.email = "customer@example.invalid"
        self.customer.preferred_locale = "en"
        self.customer.save(update_fields=["email", "preferred_locale"])
        now = timezone.now()
        appt = Appointment.objects.create(
            workspace_id=self.workspace,
            service_id=self.offering.pk,
            provider_id=self.provider.pk,
            location_id=self.location.pk,
            customer_id=self.customer.pk,
            starts_at=self.start,
            ends_at=self.start + timedelta(minutes=30),
            occupied_start=self.start,
            occupied_end=self.start + timedelta(minutes=30),
            status=Appointment.Status.CONFIRMED,
            time_zone=self.location.time_zone,
            source=Appointment.Source.DASHBOARD,
            created_at=now,
            updated_at=now,
        )
        notif = enqueue_appointment_notification(appt, "created_confirmed")
        mail = FakeMailAdapter()
        service = NotificationDeliveryService(mail)
        self.assertEqual(service.deliver(str(notif.pk)), "sent")
        self.assertEqual(mail.in_atomic_during_send, [False])
