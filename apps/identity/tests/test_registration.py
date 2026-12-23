from datetime import timedelta

from django.test import SimpleTestCase
from django.utils import timezone

from apps.identity.application.ports import DependencyUnavailable, InvalidInput
from apps.identity.domain.policies import (
    canonical_address,
    normalize_password,
    password_length_valid,
    verification_eligible,
)
from apps.identity.infrastructure.credentials import DjangoCredentials


class PolicyTests(SimpleTestCase):
    def test_canonical_address_preserves_recipient_and_aliases(self):
        recipient, canonical = canonical_address("  Name.Tag+X@مثال.إختبار ")
        self.assertTrue(recipient.startswith("Name.Tag+X@xn--"))
        self.assertEqual(canonical, recipient.lower())
        with self.assertRaises(ValueError):
            canonical_address("اسم@example.com")

    def test_password_and_expiry_boundaries(self):
        self.assertEqual(normalize_password("e\u0301"), "é")
        self.assertTrue(password_length_valid(" " * 15))
        self.assertFalse(password_length_valid("x" * 129))
        now = timezone.now()
        self.assertFalse(verification_eligible(expires_at=now, consumed_at=None, now=now))
        self.assertTrue(
            verification_eligible(expires_at=now + timedelta(seconds=1), consumed_at=None, now=now)
        )

    def test_protection_binds_address_and_generation(self):
        from cryptography.fernet import Fernet

        credentials = DjangoCredentials(Fernet.generate_key().decode())
        code = credentials.new_code()
        self.assertEqual(len(code), 24)
        encrypted = credentials.protect(code, "generation", "a@example.com")
        self.assertNotIn(code, encrypted)
        self.assertTrue(credentials.matches(encrypted, code, "generation", "a@example.com"))
        with self.assertRaises(DependencyUnavailable):
            credentials.reveal(encrypted, "other", "a@example.com")
        with self.assertRaises(InvalidInput):
            credentials.validate_password("short", "a@example.com")
