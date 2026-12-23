from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.db import DatabaseError, close_old_connections, connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.identity.application.ports import (
    DependencyUnavailable,
    InvalidCredentials,
    InvalidRecoveryCode,
)
from apps.identity.application.recovery import RecoveryService
from apps.identity.bootstrap import session_service
from apps.identity.infrastructure.credentials import DjangoCredentials, SignInCredentials
from apps.identity.models import PasswordRecoveryChallenge as Challenge
from apps.identity.models import PlatformAccount, PlatformSession
from apps.identity.tests.helpers import AllowAdmission

OLD = "an uncommon original phrase 123"  # noqa: S105
NEW = "an uncommon replacement phrase 456"  # noqa: S105


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class RecoveryConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, "postgresql")
        now = timezone.now()
        self.user = get_user_model().objects.create_user(username="race", password=OLD)
        self.account = PlatformAccount.objects.create(
            credential=self.user,
            email="race@example.com",
            canonical_email="race@example.com",
            verified_at=now,
            created_at=now,
            updated_at=now,
        )
        other = get_user_model().objects.create_user(username="other", password=OLD)
        self.other = PlatformAccount.objects.create(
            credential=other,
            email="other@example.com",
            canonical_email="other@example.com",
            verified_at=now,
            created_at=now,
            updated_at=now,
        )
        self.sessions = session_service()
        self.sessions.admission = AllowAdmission()
        self.tokens = [
            self.sessions.sign_in(self.account.email, OLD, "source", None) for _ in range(2)
        ]
        self.other_token = self.sessions.sign_in(self.other.email, OLD, "source", None)
        self.credentials = DjangoCredentials(Fernet.generate_key().decode())
        self.service = RecoveryService(
            self.credentials,
            SignInCredentials(),
            AllowAdmission(),
            self.sessions.revoke_account,
            True,
        )
        self.service.issue(self.account.email, "en", "source")
        self.row = Challenge.objects.get(account=self.account)
        self.code = self.credentials.reveal(
            self.row.encrypted_code, f"recovery:{self.row.generation}", self.account.canonical_email
        )

    @staticmethod
    def connected(call):
        close_old_connections()
        try:
            return call()
        finally:
            close_old_connections()

    def reset(self):
        return self.service.complete(self.account.email, self.code, NEW, NEW, "ar", "source")

    def assert_protected(self):
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(NEW))
        self.assertTrue(all(self.sessions.current(token) is None for token in self.tokens))
        self.assertIsNotNone(self.sessions.current(self.other_token))
        self.assertEqual(
            Challenge.objects.filter(account=self.account, consumed_at__isnull=False).count(), 1
        )

    def test_duplicate_reset_has_one_winner(self):
        barrier = Barrier(2, timeout=10)
        original = self.credentials.hash_password

        def hash_together(password):
            encoded = original(password)
            barrier.wait()
            return encoded

        with (
            patch.object(self.credentials, "hash_password", side_effect=hash_together),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            futures = [pool.submit(self.connected, self.reset) for _ in range(2)]
            results = []
            for future in futures:
                try:
                    future.result(timeout=15)
                    results.append(True)
                except InvalidRecoveryCode:
                    results.append(False)
        self.assertEqual(results.count(True), 1)
        self.assert_protected()

    def test_replacement_first_rejects_prepared_reset(self):
        prepared, release = Event(), Event()
        original = self.credentials.hash_password

        def pause(password):
            encoded = original(password)
            prepared.set()
            if not release.wait(10):
                raise TimeoutError
            return encoded

        with (
            patch.object(self.credentials, "hash_password", side_effect=pause),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            future = pool.submit(self.connected, self.reset)
            try:
                self.assertTrue(prepared.wait(5))
                self.service.issue(self.account.email, "en", "source")
            finally:
                release.set()
            with self.assertRaises(InvalidRecoveryCode):
                future.result(timeout=15)
        self.assertTrue(all(self.sessions.current(token) for token in self.tokens))

    def test_stale_issue_after_reset_does_not_create_new_slot(self):
        prepared, release = Event(), Event()
        original = self.credentials.protect

        def pause(*args):
            result = original(*args)
            prepared.set()
            if not release.wait(10):
                raise TimeoutError
            return result

        with (
            patch.object(self.credentials, "protect", side_effect=pause),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            future = pool.submit(
                self.connected, lambda: self.service.issue(self.account.email, "en", "source")
            )
            try:
                self.assertTrue(prepared.wait(5))
                self.reset()
            finally:
                release.set()
            future.result(timeout=15)
        self.assertFalse(
            Challenge.objects.filter(account=self.account, consumed_at__isnull=True).exists()
        )
        self.assert_protected()

    def test_old_signin_verified_before_reset_cannot_create_session(self):
        verified, release = Event(), Event()
        original = self.sessions.credentials.verify_password

        def pause(*args):
            result = original(*args)
            verified.set()
            if not release.wait(10):
                raise TimeoutError
            return result

        with (
            patch.object(self.sessions.credentials, "verify_password", side_effect=pause),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            future = pool.submit(
                self.connected,
                lambda: self.sessions.sign_in(self.account.email, OLD, "source", None),
            )
            try:
                self.assertTrue(verified.wait(5))
                self.reset()
            finally:
                release.set()
            with self.assertRaises(InvalidCredentials):
                future.result(timeout=15)
        self.assert_protected()
        self.assertFalse(PlatformSession.objects.filter(account=self.account).exists())

    def test_signin_before_reset_is_revoked(self):
        token = self.sessions.sign_in(self.account.email, OLD, "source", None)
        self.reset()
        self.assertIsNone(self.sessions.current(token))
        self.assert_protected()

    def test_notice_write_failure_rolls_back_everything(self):
        with (
            patch.object(Challenge, "save", side_effect=DatabaseError),
            self.assertRaises(DependencyUnavailable),
        ):
            self.reset()
        self.user.refresh_from_db()
        self.row.refresh_from_db()
        self.assertTrue(self.user.check_password(OLD))
        self.assertIsNone(self.row.consumed_at)
        self.assertTrue(all(self.sessions.current(token) for token in self.tokens))
        self.assertIsNotNone(self.sessions.current(self.other_token))
