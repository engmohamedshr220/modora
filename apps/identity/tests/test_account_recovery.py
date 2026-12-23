from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.identity.application.ports import (
    InvalidRecoveryCode,
    InvalidRecoveryPassword,
    PasswordConfirmationMismatch,
)
from apps.identity.models import PasswordRecoveryChallenge, PlatformAccount, PlatformSession
from apps.identity.tests.helpers import AllowAdmission

OLD = "  an uncommon old phrase 123  "  # noqa: S105
NEW = "  an uncommon new phrase 456  "  # noqa: S105


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RecoveryBehaviorTests(TestCase):
    def setUp(self):
        from cryptography.fernet import Fernet

        from apps.identity.application.recovery import RecoveryService
        from apps.identity.bootstrap import session_service
        from apps.identity.infrastructure.credentials import DjangoCredentials, SignInCredentials

        now = timezone.now()
        self.user = get_user_model().objects.create_user(username="synthetic", password=OLD)
        self.account = PlatformAccount.objects.create(
            credential=self.user,
            email="Person@example.com",
            canonical_email="person@example.com",
            verified_at=now,
            created_at=now,
            updated_at=now,
        )
        self.credentials = DjangoCredentials(Fernet.generate_key().decode())
        self.sessions = session_service()
        self.sessions.admission = AllowAdmission()
        self.service = RecoveryService(
            self.credentials,
            SignInCredentials(),
            AllowAdmission(),
            self.sessions.revoke_account,
            True,
        )

    def issue(self):
        self.service.issue(" PERSON@example.com ", "ar", "source")
        row = PasswordRecoveryChallenge.objects.get(account=self.account, consumed_at=None)
        code = self.credentials.reveal(
            row.encrypted_code, "recovery:" + str(row.generation), "person@example.com"
        )
        return row, code

    def complete(self, code, password=NEW, confirmation=NEW):
        return self.service.complete(
            "person@example.com", code, password, confirmation, "en", "source"
        )

    def test_reset_revokes_only_account_and_schedules_notice(self):
        token = self.sessions.sign_in(self.account.email, OLD, "source", None)
        row, code = self.issue()
        self.assertIsNotNone(self.sessions.current(token))
        self.complete(code)
        self.user.refresh_from_db()
        row.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW))
        self.assertFalse(self.user.check_password(OLD))
        self.assertIsNone(self.sessions.current(token))
        self.assertFalse(PlatformSession.objects.filter(account=self.account).exists())
        self.assertIsNotNone(row.consumed_at)
        self.assertEqual(row.encrypted_code, "")
        self.assertEqual(row.locale, "en")
        self.assertEqual(row.delivery_state, "pending")
        with self.assertRaises(InvalidRecoveryCode):
            self.complete(code)

    def test_password_errors_preserve_proof_and_whitespace(self):
        row, code = self.issue()
        with self.assertRaises(PasswordConfirmationMismatch):
            self.complete(code, NEW, OLD)
        for value in ("short", OLD):
            with self.assertRaises(InvalidRecoveryPassword):
                self.complete(code, value, value)
        self.complete(code, "cafe\u0301 uncommon long phrase", "café uncommon long phrase")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("café uncommon long phrase"))

    def test_expiry_and_wrong_purpose(self):
        row, code = self.issue()
        with (
            patch("apps.identity.application.recovery.timezone.now", return_value=row.expires_at),
            self.assertRaises(InvalidRecoveryCode),
        ):
            self.complete(code)
        with self.assertRaises(InvalidRecoveryCode):
            self.complete(code.removeprefix("r_"))
        self.assertEqual(row.expires_at - row.issued_at, timedelta(minutes=15))

    def test_replacement_supersedes_only_after_acceptance(self):
        from apps.identity.application.ports import DependencyUnavailable

        row, first = self.issue()
        with (
            patch.object(self.service.admission, "admit", side_effect=DependencyUnavailable),
            self.assertRaises(DependencyUnavailable),
        ):
            self.service.issue(self.account.email, "en", "source")
        row.refresh_from_db()
        self.assertTrue(
            self.service.valid_proof(
                row, self._snapshot(), first, "person@example.com", timezone.now()
            )
        )
        self.service.issue(self.account.email, "en", "source")
        row.refresh_from_db()
        with self.assertRaises(InvalidRecoveryCode):
            self.complete(first)
        second = self.credentials.reveal(
            row.encrypted_code, f"recovery:{row.generation}", "person@example.com"
        )
        self.complete(second)

    def _snapshot(self):
        from apps.identity.application.recovery import snapshot

        return snapshot(self.account.canonical_email)
