from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from django.db import OperationalError, connections, transaction
from django.test import TransactionTestCase, override_settings

from apps.identity.bootstrap import session_service
from apps.integrations.application.events import record_workspace_updated
from apps.integrations.models import Event as RecordedEvent
from apps.workspaces.application.ports import Admission, SettingsNotFound
from apps.workspaces.application.settings import settings_snapshot
from apps.workspaces.models import Membership, Workspace
from apps.workspaces.tests.helpers import make_account, service
from apps.workspaces.tests.test_settings import settings_service


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class MembershipPermissionConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service().create(self.token, "Clinic", "en", "setup", "local", str(uuid4())).body["id"]
        )
        self.membership_id = Membership.objects.get(
            workspace_id=self.workspace_id, user=self.account
        ).pk
        self.settings = settings_service()
        self.initial = self.settings.read(self.token, self.workspace_id)
        self.events = RecordedEvent.objects.filter(
            workspace_id=self.workspace_id, type="workspace.updated"
        )

    @staticmethod
    def on_worker_connection(operation):
        try:
            return operation()
        finally:
            connections.close_all()

    def save_settings(self, currency="USD", etag=None):
        return self.settings.update_workspace_settings(
            self.token,
            self.workspace_id,
            {"currency": currency},
            etag or self.initial.etag,
            "local",
            str(uuid4()),
        )

    def deactivate_membership(self):
        with transaction.atomic():
            changed = Membership.objects.filter(pk=self.membership_id).update(status="inactive")
            self.assertEqual(changed, 1)

    def test_membership_change_committed_before_the_save_blocks_the_write(self):
        reached_admission, resume_save = Event(), Event()

        def pause_admission(*args):
            reached_admission.set()
            if not resume_save.wait(timeout=10):
                raise TimeoutError("Save did not resume from admission")
            return Admission(True)

        with (
            patch.object(self.settings.admission, "admit", side_effect=pause_admission),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            save = pool.submit(self.on_worker_connection, self.save_settings)
            try:
                self.assertTrue(reached_admission.wait(timeout=5), "Save did not reach admission")
                self.deactivate_membership()
            finally:
                resume_save.set()
            with self.assertRaises(SettingsNotFound):
                save.result(timeout=10)

        workspace = Workspace.objects.get(pk=self.workspace_id)
        self.assertEqual(settings_snapshot(workspace), self.initial)
        self.assertFalse(self.events.exists())

    def test_save_locks_the_grant_until_commit_then_deactivation_denies_access(self):
        recorded, resume_save = Event(), Event()

        def pause_after_recording(**kwargs):
            result = record_workspace_updated(**kwargs)
            recorded.set()
            if not resume_save.wait(timeout=10):
                raise TimeoutError("Save did not resume after event insertion")
            return result

        with (
            patch(
                "apps.workspaces.application.settings.record_workspace_updated",
                side_effect=pause_after_recording,
            ),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            save = pool.submit(self.on_worker_connection, self.save_settings)
            try:
                self.assertTrue(recorded.wait(timeout=5), "Save did not record an event")
                with self.assertRaises(OperationalError) as denied, transaction.atomic():
                    Membership.objects.select_for_update(nowait=True).get(pk=self.membership_id)
                self.assertEqual(denied.exception.__cause__.sqlstate, "55P03")
                self.assertFalse(self.events.exists())
            finally:
                resume_save.set()
            committed = save.result(timeout=10)

        self.deactivate_membership()
        self.assertEqual(session_service().current_account_id(self.token), self.account.pk)
        with self.assertRaises(SettingsNotFound):
            self.settings.read(self.token, self.workspace_id)
        with self.assertRaises(SettingsNotFound):
            self.save_settings(currency="SAR", etag=committed.etag)

        workspace = Workspace.objects.get(pk=self.workspace_id)
        self.assertEqual(settings_snapshot(workspace), committed)
        self.assertEqual(workspace.currency, "USD")
        self.assertNotEqual(committed.etag, self.initial.etag)
        self.assertEqual(self.events.get().actor_id, self.membership_id)
