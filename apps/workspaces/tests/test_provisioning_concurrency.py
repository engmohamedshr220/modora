from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from django.db import close_old_connections
from django.test import TransactionTestCase, override_settings

from apps.integrations.application.events import record_workspace_created
from apps.integrations.models import Event as RecordedEvent
from apps.workspaces.application.ports import AlreadyOwned, InProgress
from apps.workspaces.models import Membership, ProvisioningReceipt, Workspace, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ProvisioningRaceTests(TransactionTestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()

    @staticmethod
    def independent(call):
        close_old_connections()
        try:
            return call()
        finally:
            close_old_connections()

    def create(self, key):
        return service().create(self.token, "Clinic", "en", key, "source", uuid4())

    def assert_counts(self, count):
        self.assertEqual(Workspace.objects.count(), count)
        self.assertEqual(Membership.objects.count(), count)
        self.assertEqual(RecordedEvent.objects.count(), count)
        self.assertEqual(ProvisioningReceipt.objects.count(), count)
        self.assertEqual(WorkspaceAuditEntry.objects.count(), count)
        for entry in WorkspaceAuditEntry.objects.all():
            self.assertEqual(entry.action, "workspace.created")
            self.assertEqual(
                entry.actor_membership_id,
                Membership.objects.get(workspace_id=entry.workspace_id).pk,
            )

    def test_same_key_in_progress_then_replays(self):
        inserted, release = Event(), Event()

        def pause(**kwargs):
            result = record_workspace_created(**kwargs)
            inserted.set()
            if not release.wait(10):
                raise TimeoutError
            return result

        with (
            patch(
                "apps.workspaces.application.provisioning.record_workspace_created",
                side_effect=pause,
            ),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            future = pool.submit(self.independent, lambda: self.create("same"))
            try:
                self.assertTrue(inserted.wait(5))
                with self.assertRaises(InProgress):
                    self.create("same")
            finally:
                release.set()
            first = future.result(timeout=10)
        replay = self.create("same")
        self.assertTrue(replay.replayed)
        self.assertEqual(first.body, replay.body)
        self.assert_counts(1)

    def test_different_keys_serialize(self):
        inserted, release, waiting = Event(), Event(), Event()

        def pause(**kwargs):
            result = record_workspace_created(**kwargs)
            inserted.set()
            if not release.wait(10):
                raise TimeoutError
            return result

        def second():
            instance = service()
            original = instance.locked_account_id

            def lock(token):
                waiting.set()
                return original(token)

            instance.locked_account_id = lock
            return instance.create(self.token, "Other", "ar", "second", "source", uuid4())

        with (
            patch(
                "apps.workspaces.application.provisioning.record_workspace_created",
                side_effect=pause,
            ),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            first = pool.submit(self.independent, lambda: self.create("first"))
            try:
                self.assertTrue(inserted.wait(5))
                other = pool.submit(self.independent, second)
                self.assertTrue(waiting.wait(5))
            finally:
                release.set()
            first.result(timeout=10)
            with self.assertRaises(AlreadyOwned):
                other.result(timeout=10)
        self.assert_counts(1)

    def test_rollback_after_event_and_retry(self):
        def fail(**kwargs):
            record_workspace_created(**kwargs)
            raise RuntimeError("synthetic failure")

        with (
            patch(
                "apps.workspaces.application.provisioning.record_workspace_created",
                side_effect=fail,
            ),
            self.assertRaises(RuntimeError),
        ):
            self.create("retry")
        self.assert_counts(0)
        self.create("retry")
        self.assert_counts(1)

    def test_rollback_after_audit_and_retry(self):
        def fail_receipt(**kwargs):
            self.assertEqual(WorkspaceAuditEntry.objects.count(), 1)
            raise RuntimeError("synthetic receipt failure")

        with (
            patch(
                "apps.workspaces.application.provisioning.ProvisioningReceipt.objects.create",
                side_effect=fail_receipt,
            ),
            self.assertRaises(RuntimeError),
        ):
            self.create("retry")
        self.assert_counts(0)
        self.create("retry")
        self.assert_counts(1)

    def test_named_owner_constraint_recovers_after_rollback(self):
        self.create("winner")
        from apps.workspaces.application.provisioning import owned_workspace

        calls = 0

        def stale_once(account_id):
            nonlocal calls
            calls += 1
            return None if calls == 1 else owned_workspace(account_id)

        with (
            patch(
                "apps.workspaces.application.provisioning.owned_workspace", side_effect=stale_once
            ),
            self.assertRaises(AlreadyOwned),
        ):
            self.create("different")
        self.assertEqual(calls, 2)
        self.assert_counts(1)

    def test_revocation_first_denies_write(self):
        from apps.identity.application.ports import AuthenticationRequired
        from apps.identity.bootstrap import session_service

        waiting, release = Event(), Event()

        def delayed():
            instance = service()
            original = instance.locked_account_id

            def lock(token):
                waiting.set()
                if not release.wait(10):
                    raise TimeoutError
                return original(token)

            instance.locked_account_id = lock
            return instance.create(self.token, "Clinic", "en", "key", "source", uuid4())

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.independent, delayed)
            try:
                self.assertTrue(waiting.wait(5))
                session_service().revoke_current(self.token)
            finally:
                release.set()
            with self.assertRaises(AuthenticationRequired):
                future.result(timeout=10)
        self.assert_counts(0)

    def test_creation_first_revocation_denies_later_use(self):
        from apps.identity.application.ports import AuthenticationRequired
        from apps.identity.bootstrap import session_service

        inserted, release, revoking = Event(), Event(), Event()

        def pause(**kwargs):
            result = record_workspace_created(**kwargs)
            inserted.set()
            if not release.wait(10):
                raise TimeoutError
            return result

        def revoke():
            revoking.set()
            session_service().revoke_current(self.token)

        with (
            patch(
                "apps.workspaces.application.provisioning.record_workspace_created",
                side_effect=pause,
            ),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            first = pool.submit(self.independent, lambda: self.create("key"))
            try:
                self.assertTrue(inserted.wait(5))
                second = pool.submit(self.independent, revoke)
                self.assertTrue(revoking.wait(5))
            finally:
                release.set()
            first.result(timeout=10)
            second.result(timeout=10)
        with self.assertRaises(AuthenticationRequired):
            self.create("key")
        self.assert_counts(1)

    def recovery(self):
        from cryptography.fernet import Fernet

        from apps.identity.application.recovery import RecoveryService
        from apps.identity.bootstrap import session_service
        from apps.identity.infrastructure.credentials import DjangoCredentials, SignInCredentials
        from apps.identity.models import PasswordRecoveryChallenge
        from apps.identity.tests.helpers import AllowAdmission

        credentials = DjangoCredentials(Fernet.generate_key().decode())
        recovery = RecoveryService(
            credentials,
            SignInCredentials(),
            AllowAdmission(),
            session_service().revoke_account,
            True,
        )
        recovery.issue(self.account.email, "en", "source")
        row = PasswordRecoveryChallenge.objects.get(account=self.account)
        code = credentials.reveal(
            row.encrypted_code, f"recovery:{row.generation}", self.account.canonical_email
        )

        def reset():
            password = "an uncommon replacement phrase 456"  # noqa: S105
            return recovery.complete(self.account.email, code, password, password, "en", "source")

        return reset

    def test_reset_first_denies_write(self):
        from apps.identity.application.ports import AuthenticationRequired

        reset = self.recovery()
        waiting, release = Event(), Event()

        def delayed():
            instance = service()
            original = instance.locked_account_id

            def lock(token):
                waiting.set()
                if not release.wait(10):
                    raise TimeoutError
                return original(token)

            instance.locked_account_id = lock
            return instance.create(self.token, "Clinic", "en", "key", "source", uuid4())

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.independent, delayed)
            try:
                self.assertTrue(waiting.wait(5))
                reset()
            finally:
                release.set()
            with self.assertRaises(AuthenticationRequired):
                future.result(timeout=10)
        self.assert_counts(0)

    def test_creation_first_reset_revokes_later_use(self):
        from apps.identity.application.ports import AuthenticationRequired

        reset = self.recovery()
        inserted, release, resetting = Event(), Event(), Event()

        def pause(**kwargs):
            result = record_workspace_created(**kwargs)
            inserted.set()
            if not release.wait(10):
                raise TimeoutError
            return result

        def start_reset():
            resetting.set()
            return reset()

        with (
            patch(
                "apps.workspaces.application.provisioning.record_workspace_created",
                side_effect=pause,
            ),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            first = pool.submit(self.independent, lambda: self.create("key"))
            try:
                self.assertTrue(inserted.wait(5))
                second = pool.submit(self.independent, start_reset)
                self.assertTrue(resetting.wait(5))
            finally:
                release.set()
            first.result(timeout=10)
            second.result(timeout=10)
        with self.assertRaises(AuthenticationRequired):
            self.create("key")
        self.assert_counts(1)
