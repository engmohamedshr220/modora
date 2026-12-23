from datetime import timedelta
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from apps.identity.application.ports import DependencyUnavailable
from apps.identity.application.recovery import RecoveryService
from apps.identity.application.recovery_delivery import RecoveryDeliveryService
from apps.identity.infrastructure.credentials import DjangoCredentials, SignInCredentials
from apps.identity.models import PasswordRecoveryChallenge as Challenge
from apps.identity.models import PlatformAccount
from apps.identity.tests.helpers import AllowAdmission


class RecoveryDeliveryTests(TestCase):
    def setUp(self):
        now = timezone.now()
        user = get_user_model().objects.create_user(
            username="synthetic",
            password="synthetic uncommon phrase 123",  # noqa: S106
        )
        self.account = PlatformAccount.objects.create(
            credential=user,
            email="Person@example.com",
            canonical_email="person@example.com",
            verified_at=now,
            created_at=now,
            updated_at=now,
        )
        self.credentials = DjangoCredentials(Fernet.generate_key().decode())
        self.service = RecoveryService(
            self.credentials, SignInCredentials(), AllowAdmission(), Mock(), True
        )
        self.mail = Mock()
        self.publisher = Mock()
        self.delivery = RecoveryDeliveryService(self.credentials, self.mail, self.publisher, True)
        self.service.issue(self.account.email, "ar", "source")
        self.row = Challenge.objects.get()

    def test_failure_retry_and_lost_publication(self):
        self.publisher.publish.side_effect = DependencyUnavailable
        self.delivery.sweep()
        self.row.refresh_from_db()
        self.assertEqual(self.row.delivery_state, "pending")
        self.mail.send_recovery_code.side_effect = DependencyUnavailable
        self.delivery.deliver(self.row.generation)
        self.row.refresh_from_db()
        self.assertEqual(self.row.attempt_count, 1)
        self.assertEqual(self.row.delivery_state, "pending")
        with patch(
            "apps.identity.application.recovery_delivery.timezone.now",
            return_value=self.row.next_attempt_at,
        ):
            self.delivery.deliver(self.row.generation)
        self.row.refresh_from_db()
        self.assertEqual(self.row.attempt_count, 2)
        with patch(
            "apps.identity.application.recovery_delivery.timezone.now",
            return_value=self.row.next_attempt_at,
        ):
            self.delivery.deliver(self.row.generation)
        self.row.refresh_from_db()
        self.assertEqual(self.row.delivery_state, "failed")
        self.assertEqual(self.row.attempt_count, 3)

    def test_lease_replacement_and_notice_are_fenced(self):
        claim = self.delivery.claim(self.row.generation)
        with patch(
            "apps.identity.application.recovery_delivery.timezone.now",
            return_value=claim.lease_until,
        ):
            second = self.delivery.claim(self.row.generation)
        self.delivery.finish(claim, True)
        self.row.refresh_from_db()
        self.assertEqual(self.row.lease_id, second.lease_id)
        self.service.issue(self.account.email, "en", "source")
        self.delivery.finish(second, True)
        self.row.refresh_from_db()
        self.assertEqual(self.row.delivery_state, "pending")
        self.assertNotEqual(self.row.generation, second.generation)

    def test_expiry_cleanup_and_late_work(self):
        claim = self.delivery.claim(self.row.generation)
        with patch(
            "apps.identity.application.recovery_delivery.timezone.now",
            return_value=self.row.expires_at,
        ):
            self.delivery.finish(claim, True)
            self.delivery.sweep()
        self.row.refresh_from_db()
        self.assertEqual(self.row.encrypted_code, "")
        self.assertEqual(self.row.delivery_state, "suppressed")
        with patch(
            "apps.identity.application.recovery_delivery.timezone.now",
            return_value=self.row.expires_at + timedelta(hours=1),
        ):
            self.delivery.sweep()
        self.assertFalse(Challenge.objects.exists())

    def test_notice_failure_cannot_undo_reset(self):
        code = self.credentials.reveal(
            self.row.encrypted_code, f"recovery:{self.row.generation}", self.account.canonical_email
        )
        claim = self.delivery.claim(self.row.generation)
        self.service.complete(
            self.account.email,
            code,
            "a distinct unusual phrase 456",
            "a distinct unusual phrase 456",
            "en",
            "source",
        )
        self.delivery.finish(claim, False)
        self.row.refresh_from_db()
        self.assertEqual(self.row.delivery_state, "pending")
        self.mail.send_reset_notice.side_effect = DependencyUnavailable
        self.delivery.deliver(self.row.generation)
        self.account.credential.refresh_from_db()
        self.assertTrue(self.account.credential.check_password("a distinct unusual phrase 456"))

    def test_ineligible_recipient_suppressed(self):
        self.account.credential.is_active = False
        self.account.credential.save(update_fields=["is_active"])
        self.delivery.deliver(self.row.generation)
        self.row.refresh_from_db()
        self.assertEqual(self.row.delivery_state, "suppressed")
        self.mail.send_recovery_code.assert_not_called()
