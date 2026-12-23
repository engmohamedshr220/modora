from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import patch
from uuid import uuid4

from django.db import close_old_connections, transaction
from django.test import TransactionTestCase, override_settings

from apps.identity.application.ports import AuthenticationRequired
from apps.identity.bootstrap import session_service
from apps.integrations.application.events import record_workspace_updated
from apps.integrations.models import Event as RecordedEvent
from apps.workspaces.application.audit import record_workspace_settings_change
from apps.workspaces.application.ports import Admission, StaleSettings, Unavailable
from apps.workspaces.models import Workspace, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service
from apps.workspaces.tests.test_settings import settings_service


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class SettingsConcurrencyTests(TransactionTestCase):
    def setUp(self):
        _, self.token, _ = make_account()
        self.created = service().create(self.token, "Clinic", "en", "key", "local", uuid4()).body
        self.workspace_id = self.created["id"]
        self.tag = settings_service().read(self.token, self.workspace_id).etag

    @staticmethod
    def independent(call):
        close_old_connections()
        try:
            return call()
        finally:
            close_old_connections()

    def update(self, values, instance=None):
        return (instance or settings_service()).update_workspace_settings(
            self.token, self.workspace_id, values, self.tag, "local", uuid4()
        )

    def test_same_version_consumed_once_even_for_disjoint_changes(self):
        barrier = Barrier(2)

        class SynchronizedAdmission:
            def admit(self, account_id, workspace_id, source):
                barrier.wait(timeout=5)
                return Admission(True)

        def write(values):
            instance = settings_service()
            instance.admission = SynchronizedAdmission()
            try:
                return self.update(values, instance)
            except StaleSettings:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(self.independent, lambda: write({"currency": "USD"})),
                pool.submit(self.independent, lambda: write({"time_zone": "Asia/Dubai"})),
            ]
            results = [future.result(timeout=10) for future in futures]
        self.assertEqual(sum(result is not None for result in results), 1)
        winner = next(result for result in results if result is not None)
        self.assertEqual(settings_service().read(self.token, self.workspace_id), winner)
        self.assertEqual(RecordedEvent.objects.filter(type="workspace.updated").count(), 1)
        entry = WorkspaceAuditEntry.objects.get(action="workspace.settings_updated")
        self.assertEqual(entry.workspace_id, Workspace.objects.get(pk=self.workspace_id).pk)
        expected = "currency" if winner.body["currency"] == "USD" else "time_zone"
        self.assertEqual(entry.changed_fields, [expected])

    def test_rollback_after_audit_and_retry(self):
        original = settings_service().read(self.token, self.workspace_id)

        def fail(*args, **kwargs):
            record_workspace_settings_change(*args, **kwargs)
            self.assertEqual(
                WorkspaceAuditEntry.objects.filter(action="workspace.settings_updated").count(), 1
            )
            raise RuntimeError("synthetic failure after audit")

        with (
            patch(
                "apps.workspaces.application.settings.record_workspace_settings_change",
                side_effect=fail,
            ),
            self.assertRaises(RuntimeError),
        ):
            self.update({"currency": "USD"})
        self.assertEqual(settings_service().read(self.token, self.workspace_id), original)
        self.assertFalse(RecordedEvent.objects.filter(type="workspace.updated").exists())
        self.assertFalse(
            WorkspaceAuditEntry.objects.filter(action="workspace.settings_updated").exists()
        )
        self.update({"currency": "USD"})
        self.assertEqual(RecordedEvent.objects.filter(type="workspace.updated").count(), 1)
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(action="workspace.settings_updated").count(), 1
        )

    def test_revoke_first_denies_write(self):
        waiting, release = Event(), Event()

        def write():
            instance = settings_service()
            original = instance.locked_account_id

            def lock(token):
                waiting.set()
                if not release.wait(10):
                    raise TimeoutError
                return original(token)

            instance.locked_account_id = lock
            return self.update({"currency": "USD"}, instance)

        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.independent, write)
            try:
                self.assertTrue(waiting.wait(5))
                session_service().revoke_current(self.token)
            finally:
                release.set()
            with self.assertRaises(AuthenticationRequired):
                future.result(timeout=10)
        self.assertFalse(RecordedEvent.objects.filter(type="workspace.updated").exists())

    def test_write_first_then_revoke(self):
        inserted, release, revoking = Event(), Event(), Event()

        def pause(**kwargs):
            result = record_workspace_updated(**kwargs)
            inserted.set()
            if not release.wait(10):
                raise TimeoutError
            return result

        def revoke():
            revoking.set()
            session_service().revoke_current(self.token)

        with (
            patch(
                "apps.workspaces.application.settings.record_workspace_updated", side_effect=pause
            ),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            first = pool.submit(self.independent, lambda: self.update({"currency": "USD"}))
            try:
                self.assertTrue(inserted.wait(5))
                second = pool.submit(self.independent, revoke)
                self.assertTrue(revoking.wait(5))
            finally:
                release.set()
            first.result(timeout=10)
            second.result(timeout=10)
        with self.assertRaises(AuthenticationRequired):
            settings_service().read(self.token, self.workspace_id)
        self.assertEqual(RecordedEvent.objects.filter(type="workspace.updated").count(), 1)

    def test_held_workspace_lock_times_out_and_rolls_back(self):
        with ThreadPoolExecutor(max_workers=1) as pool, transaction.atomic():
            Workspace.objects.select_for_update().get(pk=self.workspace_id)
            future = pool.submit(self.independent, lambda: self.update({"currency": "USD"}))
            with self.assertRaises(Unavailable) as error:
                future.result(timeout=8)
            self.assertEqual(error.exception.retry_after, 1)
        self.assertEqual(settings_service().read(self.token, self.workspace_id).etag, self.tag)
        self.assertFalse(RecordedEvent.objects.filter(type="workspace.updated").exists())
