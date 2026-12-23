from unittest.mock import patch

from django.db import DatabaseError
from django.test import TestCase, override_settings

from apps.identity.application.ports import DependencyUnavailable, InvalidVerification
from apps.identity.models import EmailVerificationChallenge as Challenge
from apps.identity.tests.helpers import current_code, make_service


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RecoveryTests(TestCase):
    def setUp(self):
        self.service = make_service()
        self.service.issue("person@example.com", "en", "source", "request")
        self.code = current_code(self.service, "person@example.com")

    def complete(self, email, code):
        self.service.complete(email, code, "a long uncommon phrase 123", "source")

    def test_wrong_replaced_consumed_and_address(self):
        with self.assertRaises(InvalidVerification):
            self.complete("other@example.com", self.code)
        self.service.issue("PERSON@example.com", "ar", "source", "resend")
        new = current_code(self.service, "person@example.com")
        with self.assertRaises(InvalidVerification):
            self.complete("person@example.com", self.code)
        self.complete("person@example.com", new)
        with self.assertRaises(InvalidVerification):
            self.complete("person@example.com", new)

    def test_expiry_is_exclusive(self):
        row = Challenge.objects.get()
        with (
            patch("apps.identity.application.services.timezone.now", return_value=row.expires_at),
            self.assertRaises(InvalidVerification),
        ):
            self.complete("person@example.com", self.code)

    def test_failed_replacement_preserves_code(self):
        with (
            patch.object(Challenge, "save", side_effect=DatabaseError),
            self.assertRaises(DependencyUnavailable),
        ):
            self.service.issue("person@example.com", "en", "source", "resend")
        self.complete("person@example.com", self.code)
