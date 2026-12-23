from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import DatabaseError, close_old_connections, connection
from django.test import TransactionTestCase, override_settings

from apps.identity.application.ports import DependencyUnavailable, InvalidVerification
from apps.identity.models import EmailVerificationChallenge as Challenge
from apps.identity.models import PlatformAccount
from apps.identity.tests.helpers import current_code, make_service


def isolated(call):
    close_old_connections()
    try:
        return call()
    finally:
        close_old_connections()


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ContentionTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, "postgresql")
        self.service = make_service()

    def test_first_issue_and_casing_variant_completions(self):
        barrier = Barrier(2)

        def issue(email):
            barrier.wait(timeout=10)
            self.service.issue(email, "en", "source", "request")

        with ThreadPoolExecutor(2) as pool:
            futures = [
                pool.submit(isolated, lambda e=e: issue(e))
                for e in ("Person@example.com", "person@example.com")
            ]
            for future in futures:
                future.result(timeout=20)
        self.assertEqual(Challenge.objects.count(), 1)
        code = current_code(self.service, "person@example.com")
        barrier = Barrier(2)
        original = self.service.credentials.hash_password

        def hash_together(password):
            result = original(password)
            barrier.wait(timeout=10)
            return result

        def complete(email):
            try:
                self.service.complete(email, code, "a long uncommon phrase 123", "source")
                return True
            except InvalidVerification:
                return False

        with (
            patch.object(self.service.credentials, "hash_password", side_effect=hash_together),
            ThreadPoolExecutor(2) as pool,
        ):
            futures = [
                pool.submit(isolated, lambda e=e: complete(e))
                for e in ("PERSON@example.com", "person@example.com")
            ]
            results = [future.result(timeout=20) for future in futures]
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(PlatformAccount.objects.count(), 1)
        self.assertEqual(get_user_model().objects.count(), 1)

    def test_resend_wins_before_locked_completion(self):
        self.service.issue("person@example.com", "en", "source", "request")
        code = current_code(self.service, "person@example.com")
        hashing, resume = Event(), Event()
        original = self.service.credentials.hash_password

        def pause(password):
            result = original(password)
            hashing.set()
            if not resume.wait(10):
                raise TimeoutError
            return result

        def complete():
            try:
                self.service.complete(
                    "person@example.com", code, "a long uncommon phrase 123", "source"
                )
            except InvalidVerification:
                return False
            return True

        with (
            patch.object(self.service.credentials, "hash_password", side_effect=pause),
            ThreadPoolExecutor(1) as pool,
        ):
            future = pool.submit(isolated, complete)
            self.assertTrue(hashing.wait(10))
            self.service.issue("person@example.com", "en", "source", "resend")
            resume.set()
            self.assertFalse(future.result(timeout=20))
        self.assertFalse(PlatformAccount.objects.exists())

    def test_completion_wins_and_failed_write_rolls_back(self):
        self.service.issue("person@example.com", "en", "source", "request")
        code = current_code(self.service, "person@example.com")
        with (
            patch.object(PlatformAccount.objects, "create", side_effect=DatabaseError),
            self.assertRaises(DependencyUnavailable),
        ):
            self.service.complete(
                "person@example.com", code, "a long uncommon phrase 123", "source"
            )
        self.assertFalse(get_user_model().objects.exists())
        self.assertIsNone(Challenge.objects.get().consumed_at)
        self.service.complete("person@example.com", code, "a long uncommon phrase 123", "source")
        account = PlatformAccount.objects.get()
        self.service.issue("person@example.com", "en", "source", "resend")
        with self.assertRaises(InvalidVerification):
            self.service.complete(
                "person@example.com", code, "a long uncommon phrase 123", "source"
            )
        account.refresh_from_db()
        self.assertEqual(PlatformAccount.objects.count(), 1)

    def test_completion_holds_lock_before_resend(self):
        self.service.issue("person@example.com", "en", "source", "request")
        code = current_code(self.service, "person@example.com")
        writing, release, resending = Event(), Event(), Event()
        create = PlatformAccount.objects.create

        def paused_create(**values):
            writing.set()
            if not release.wait(10):
                raise TimeoutError
            return create(**values)

        def resend():
            resending.set()
            self.service.issue("PERSON@example.com", "en", "source", "resend")

        with (
            patch.object(PlatformAccount.objects, "create", side_effect=paused_create),
            ThreadPoolExecutor(2) as pool,
        ):
            completion = pool.submit(
                isolated,
                lambda: self.service.complete(
                    "person@example.com", code, "a long uncommon phrase 123", "source"
                ),
            )
            self.assertTrue(writing.wait(10))
            replacement = pool.submit(isolated, resend)
            try:
                self.assertTrue(resending.wait(10))
                self.assertFalse(replacement.done())
            finally:
                release.set()
            completion.result(timeout=20)
            replacement.result(timeout=20)
        self.assertEqual(PlatformAccount.objects.count(), 1)
        with self.assertRaises(InvalidVerification):
            self.service.complete(
                "person@example.com", code, "a long uncommon phrase 123", "source"
            )
