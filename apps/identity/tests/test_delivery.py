from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.identity.application.delivery import DeliveryService
from apps.identity.application.ports import DependencyUnavailable
from apps.identity.models import EmailVerificationChallenge as Challenge
from apps.identity.tests.helpers import NoPublisher, current_code, make_service


class RecordingMail:
    def __init__(self):
        self.sent = []
        self.fail = False

    def send(self, address, code, locale):
        if self.fail:
            raise DependencyUnavailable
        self.sent.append((address, code, locale))


class DeliveryTests(TestCase):
    def setUp(self):
        self.registration = make_service()
        self.mail = RecordingMail()
        self.delivery = DeliveryService(self.registration.credentials, self.mail, NoPublisher())
        self.registration.issue("person@example.com", "ar", "source", "request")
        self.row = Challenge.objects.get()

    def test_stale_lease_and_replacement_are_fenced(self):
        claimed = self.delivery.claim(self.row.generation)
        self.assertIsNone(self.delivery.claim(self.row.generation))
        Challenge.objects.update(lease_until=timezone.now() - timedelta(seconds=1))
        newer = self.delivery.claim(self.row.generation)
        self.delivery.finish(claimed, True)
        self.row.refresh_from_db()
        self.assertEqual(self.row.lease_id, newer.lease_id)
        self.registration.issue("person@example.com", "en", "source", "resend")
        self.delivery.finish(newer, True)
        self.row.refresh_from_db()
        self.assertEqual(self.row.delivery_state, "pending")
        self.assertNotEqual(self.row.generation, newer.generation)

    def test_retry_and_expiry(self):
        self.mail.fail = True
        self.delivery.deliver(self.row.generation)
        self.row.refresh_from_db()
        self.assertEqual(self.row.attempt_count, 1)
        self.assertEqual(self.row.delivery_state, "pending")
        self.assertGreater(self.row.next_attempt_at, timezone.now())
        Challenge.objects.update(next_attempt_at=timezone.now() - timedelta(seconds=1))
        self.mail.fail = False
        self.delivery.deliver(self.row.generation)
        self.row.refresh_from_db()
        self.assertEqual(self.row.delivery_state, "sent")
        self.assertEqual(
            self.mail.sent[0][1], current_code(self.registration, "person@example.com")
        )
        self.assertEqual(self.mail.sent[0][2], "ar")

    def test_lost_wakeup_and_bounded_cleanup(self):
        with patch.object(self.delivery.publisher, "publish") as publish:
            self.assertEqual(self.delivery.sweep(), 1)
            publish.assert_called_once_with(str(self.row.generation))
        now = timezone.now()
        Challenge.objects.update(
            issued_at=now - timedelta(hours=3), expires_at=now - timedelta(hours=2)
        )
        self.delivery.sweep()
        self.assertFalse(Challenge.objects.exists())

    def test_expired_work_never_sends(self):
        now = timezone.now()
        Challenge.objects.update(issued_at=now - timedelta(minutes=20), expires_at=now)
        self.delivery.deliver(self.row.generation)
        self.assertEqual(self.mail.sent, [])
        self.row.refresh_from_db()
        self.assertEqual(self.row.encrypted_code, "")
