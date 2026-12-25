from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import patch

from django.db import DatabaseError, close_old_connections
from django.test import TransactionTestCase, override_settings

from apps.identity.bootstrap import session_service
from apps.integrations.application.credential_types import (
    CredentialAuthenticationRequired,
    CredentialConflict,
    CredentialUnavailable,
)
from apps.integrations.bootstrap import credential_authentication, credential_management
from apps.integrations.domain.credentials import READ
from apps.integrations.models import ApiCredential, CredentialLifecycleEntry
from apps.integrations.tests.helpers import CredentialFixture


@override_settings(
    ALLOWED_HOSTS=["localhost"],
    REGISTRATION_ORIGIN="http://localhost",
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class CredentialConcurrencyTests(CredentialFixture, TransactionTestCase):
    @staticmethod
    def independent(call):
        close_old_connections()
        try:
            return call()
        finally:
            close_old_connections()

    def issue_direct(self):
        return credential_management().issue_credential(
            self.token,
            self.workspace,
            "local",
            label="Integration",
            scopes=[READ],
            key="issue",
            request_id=None,
        )

    def rotate(self, identifier, key):
        return credential_management().rotate_credential(
            self.token, self.workspace, identifier, "local", key=key, request_id=None
        )

    def revoke(self, identifier):
        return credential_management().revoke_credential(
            self.token, self.workspace, identifier, "local", request_id=None
        )

    def race(self, *calls):
        barrier = Barrier(len(calls))

        def run(call):
            barrier.wait(timeout=5)
            try:
                return call()
            except CredentialConflict:
                return None

        with ThreadPoolExecutor(max_workers=len(calls)) as pool:
            futures = [pool.submit(self.independent, lambda call=call: run(call)) for call in calls]
            return [future.result(timeout=10) for future in futures]

    def test_same_key_issue_and_rotation(self):
        results = self.race(self.issue_direct, self.issue_direct)
        self.assertEqual(sum(result.replayed for result in results), 1)
        self.assertEqual(results[0].metadata.id, results[1].metadata.id)
        identifier = results[0].metadata.id
        rotated = self.race(
            lambda: self.rotate(identifier, "rotate"), lambda: self.rotate(identifier, "rotate")
        )
        self.assertEqual(sum(result.replayed for result in rotated), 1)
        self.assertEqual(rotated[0].metadata.id, rotated[1].metadata.id)
        self.assertEqual(ApiCredential.objects.count(), 2)
        self.assertEqual(CredentialLifecycleEntry.objects.count(), 2)

    def test_competing_rotations_have_one_successor(self):
        issued = self.issue_direct()
        results = self.race(
            lambda: self.rotate(issued.metadata.id, "one"),
            lambda: self.rotate(issued.metadata.id, "two"),
        )
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(ApiCredential.objects.count(), 2)
        self.assertEqual(CredentialLifecycleEntry.objects.filter(action="rotated").count(), 1)

    def test_revoke_first_and_rotate_first(self):
        for first in ("revoke", "rotate"):
            with self.subTest(first=first):
                self.check_order(first)

    def check_order(self, first):
        issued = credential_management().issue_credential(
            self.token,
            self.workspace,
            "local",
            label=first,
            scopes=[READ],
            key=first,
            request_id=None,
        )
        identifier = issued.metadata.id
        inserted, release, waiting = Event(), Event(), Event()
        manager = credential_management()
        original = manager._append

        def pause(*args, **kwargs):
            original(*args, **kwargs)
            inserted.set()
            if not release.wait(10):
                raise TimeoutError

        manager._append = pause

        def initial():
            if first == "revoke":
                return manager.revoke_credential(
                    self.token, self.workspace, identifier, "local", request_id=None
                )
            return manager.rotate_credential(
                self.token, self.workspace, identifier, "local", key="rotation", request_id=None
            )

        def later():
            waiting.set()
            if first == "revoke":
                return self.rotate(identifier, "late")
            return self.revoke(identifier)

        with ThreadPoolExecutor(max_workers=2) as pool:
            a = pool.submit(self.independent, initial)
            try:
                self.assertTrue(inserted.wait(5))
                b = pool.submit(self.independent, later)
                self.assertTrue(waiting.wait(5))
            finally:
                release.set()
            result = a.result(timeout=10)
            if first == "revoke":
                with self.assertRaises(CredentialConflict):
                    b.result(timeout=10)
            else:
                self.assertEqual(b.result(timeout=10).id, identifier)
                credential_authentication().authenticate_credential(result.secret, source="local")
        with self.assertRaises(CredentialAuthenticationRequired):
            credential_authentication().authenticate_credential(issued.secret, source="local")

    def test_rollback_before_journal_and_retry(self):
        manager = credential_management()
        with (
            patch.object(manager, "_append", side_effect=DatabaseError("synthetic")),
            self.assertRaises(CredentialUnavailable),
        ):
            manager.issue_credential(
                self.token,
                self.workspace,
                "local",
                label="Integration",
                scopes=[READ],
                key="issue",
                request_id=None,
            )
        self.assertFalse(ApiCredential.objects.exists())
        self.assertFalse(CredentialLifecycleEntry.objects.exists())
        issued = self.issue_direct()
        with (
            patch.object(manager, "_append", side_effect=DatabaseError("synthetic")),
            self.assertRaises(CredentialUnavailable),
        ):
            manager.rotate_credential(
                self.token,
                self.workspace,
                issued.metadata.id,
                "local",
                key="rotate",
                request_id=None,
            )
        credential_authentication().authenticate_credential(issued.secret, source="local")
        self.assertEqual(ApiCredential.objects.count(), 1)
        self.assertEqual(CredentialLifecycleEntry.objects.count(), 1)
        self.rotate(issued.metadata.id, "rotate")
        self.assertEqual(ApiCredential.objects.count(), 2)
        self.assertEqual(CredentialLifecycleEntry.objects.count(), 2)

    def test_revoked_session_is_rechecked_under_lock(self):
        waiting, release = Event(), Event()
        manager = credential_management()
        original = manager.locked_account_id

        def delayed(token):
            waiting.set()
            if not release.wait(10):
                raise TimeoutError
            return original(token)

        manager.locked_account_id = delayed
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(
                self.independent,
                lambda: manager.issue_credential(
                    self.token,
                    self.workspace,
                    "local",
                    label="Integration",
                    scopes=[READ],
                    key="issue",
                    request_id=None,
                ),
            )
            try:
                self.assertTrue(waiting.wait(5))
                session_service().revoke_current(self.token)
            finally:
                release.set()
            with self.assertRaises(CredentialAuthenticationRequired):
                future.result(timeout=10)
        self.assertFalse(ApiCredential.objects.exists())
        self.assertFalse(CredentialLifecycleEntry.objects.exists())
