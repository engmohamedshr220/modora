from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.identity.application.ports import AuthenticationRequired, InvalidCredentials
from apps.identity.bootstrap import session_service
from apps.identity.models import PlatformAccount, PlatformSession


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SessionConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, "postgresql")
        self.user = get_user_model().objects.create_user(username="race", password="synthetic")  # noqa: S106
        now = timezone.now()
        self.account = PlatformAccount.objects.create(
            credential=self.user,
            email="race@example.com",
            canonical_email="race@example.com",
            verified_at=now,
            created_at=now,
            updated_at=now,
        )
        self.service = session_service()
        self.token = self.service.tokens.create()[0]
        digest = self.service.tokens.digest(self.token)
        PlatformSession.objects.create(
            account=self.account,
            token_digest=digest,
            issued_at=now,
            last_activity_at=now,
            idle_expires_at=now + timedelta(minutes=15),
            absolute_expires_at=now + timedelta(hours=8),
        )

    @staticmethod
    def in_connection(call, started):
        close_old_connections()
        try:
            started.set()
            return call()
        finally:
            close_old_connections()

    def test_activity_waiting_for_revocation_cannot_restore_session(self):
        started = Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                get_user_model().objects.select_for_update().get(pk=self.user.pk)
                future = pool.submit(
                    self.in_connection, lambda: self.service.record_activity(self.token), started
                )
                self.assertTrue(started.wait(5))
                self.service.revoke_all(self.token)
            with self.assertRaises(AuthenticationRequired):
                future.result(timeout=10)
        self.assertIsNone(self.service.current(self.token))

    def test_revocation_waiting_for_activity_still_removes_session(self):
        started = Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                get_user_model().objects.select_for_update().get(pk=self.user.pk)
                future = pool.submit(
                    self.in_connection, lambda: self.service.revoke_all(self.token), started
                )
                self.assertTrue(started.wait(5))
                self.service.record_activity(self.token)
            future.result(timeout=10)
        self.assertIsNone(self.service.current(self.token))

    def test_old_password_checked_before_change_cannot_issue(self):
        verified, release = Event(), Event()
        original = self.service.credentials.verify_password

        def verify(password, encoded):
            result = original(password, encoded)
            verified.set()
            if not release.wait(10):
                raise TimeoutError
            return result

        self.service.credentials.verify_password = verify
        from unittest.mock import patch

        from apps.identity.application.ports import Admission

        with (
            patch.object(self.service.admission, "admit", return_value=Admission(True)),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            started = Event()
            future = pool.submit(
                self.in_connection,
                lambda: self.service.sign_in(self.account.email, "synthetic", "source", None),
                started,
            )
            try:
                self.assertTrue(verified.wait(5))
                with transaction.atomic():
                    user = get_user_model().objects.select_for_update().get(pk=self.user.pk)
                    user.set_password("replacement synthetic")
                    user.save(update_fields=["password"])
                    self.service.revoke_account(self.account.pk)
            finally:
                release.set()
            with self.assertRaises(InvalidCredentials):
                future.result(timeout=10)
        self.assertFalse(PlatformSession.objects.filter(account=self.account).exists())
