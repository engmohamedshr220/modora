from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.identity.application.ports import AuthenticationRequired
from apps.identity.bootstrap import session_service
from apps.identity.models import PlatformAccount, PlatformSession


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SessionLifecycleTests(TestCase):
    def setUp(self):
        self.now = timezone.now()
        user = get_user_model().objects.create_user(username="lifecycle", password="synthetic")  # noqa: S106
        self.account = PlatformAccount.objects.create(
            credential=user,
            email="a@example.com",
            canonical_email="a@example.com",
            verified_at=self.now,
            created_at=self.now,
            updated_at=self.now,
        )
        self.service = session_service()
        self.service.clock = lambda: self.now
        self.token, digest = self.service.tokens.create()
        self.row = PlatformSession.objects.create(
            account=self.account,
            token_digest=digest,
            issued_at=self.now,
            last_activity_at=self.now,
            idle_expires_at=self.now + timedelta(minutes=15),
            absolute_expires_at=self.now + timedelta(hours=8),
        )
        self.start = self.now

    def test_idle_boundary_and_passive_reads(self):
        self.now = self.row.idle_expires_at - timedelta(microseconds=1)
        self.assertIsNotNone(self.service.current(self.token))
        self.row.refresh_from_db()
        self.assertEqual(self.row.last_activity_at, self.start)
        self.now = self.row.idle_expires_at
        self.assertIsNone(self.service.current(self.token))
        with self.assertRaises(AuthenticationRequired):
            self.service.record_activity(self.token)

    def test_activity_caps_absolute_and_strict_boundary(self):
        self.row.last_activity_at = self.row.absolute_expires_at - timedelta(minutes=5)
        self.row.idle_expires_at = self.row.absolute_expires_at
        self.row.save()
        self.now = self.row.absolute_expires_at - timedelta(minutes=1)
        current = self.service.record_activity(self.token)
        self.assertEqual(current.idle_expires_at, self.row.absolute_expires_at)
        self.row.refresh_from_db()
        self.assertEqual(self.row.last_activity_at, self.now)
        self.now = self.row.absolute_expires_at
        self.assertIsNone(self.service.current(self.token))
        with self.assertRaises(AuthenticationRequired):
            self.service.record_activity(self.token)

    def test_explicit_activity_extends_idle_only(self):
        self.now += timedelta(minutes=5)
        result = self.service.record_activity(self.token)
        self.assertEqual(result.idle_expires_at, self.now + timedelta(minutes=15))
        self.assertEqual(result.absolute_expires_at, self.start + timedelta(hours=8))

    def test_cleanup_is_bounded_and_expiry_is_independent(self):
        expired = self.now - timedelta(days=1)
        rows = []
        for _ in range(501):
            expired_token, digest = self.service.tokens.create()
            rows.append(
                PlatformSession(
                    account=self.account,
                    token_digest=digest,
                    issued_at=expired,
                    last_activity_at=expired,
                    idle_expires_at=expired + timedelta(minutes=15),
                    absolute_expires_at=expired + timedelta(hours=8),
                )
            )
        PlatformSession.objects.bulk_create(rows)
        self.assertIsNone(self.service.current(expired_token))
        self.assertEqual(self.service.purge_expired(), 500)
        self.assertEqual(PlatformSession.objects.count(), 2)
        self.assertIsNotNone(self.service.current(self.token))
        self.assertEqual(self.service.purge_expired(), 1)
        self.assertEqual(PlatformSession.objects.count(), 1)

    def test_account_authority_is_passive_and_expires(self):
        from django.db import transaction

        self.assertEqual(self.service.current_account_id(self.token), self.account.pk)
        with transaction.atomic():
            self.assertEqual(self.service.locked_account_id(self.token), self.account.pk)
        self.row.refresh_from_db()
        self.assertEqual(self.row.last_activity_at, self.start)
        self.assertEqual(self.row.idle_expires_at, self.start + timedelta(minutes=15))
        self.now = self.row.idle_expires_at
        with self.assertRaises(AuthenticationRequired):
            self.service.current_account_id(self.token)
        self.row.idle_expires_at = self.row.absolute_expires_at
        self.row.save()
        self.now = self.row.absolute_expires_at
        with transaction.atomic(), self.assertRaises(AuthenticationRequired):
            self.service.locked_account_id(self.token)
        self.now = self.start
        self.service.revoke_current(self.token)
        with self.assertRaises(AuthenticationRequired):
            self.service.current_account_id(self.token)
        with transaction.atomic(), self.assertRaises(AuthenticationRequired):
            self.service.locked_account_id(self.token)
