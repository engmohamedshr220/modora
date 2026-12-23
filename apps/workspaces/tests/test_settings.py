from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase

from apps.integrations.application.events import record_workspace_updated
from apps.integrations.models import Event
from apps.workspaces.application.ports import (
    Admission,
    RateLimited,
    SettingsValidation,
    StaleSettings,
)
from apps.workspaces.application.settings import SettingsService
from apps.workspaces.infrastructure.locks import PostgresLocks
from apps.workspaces.models import Membership, ProvisioningReceipt, Workspace, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service


class AllowSettings:
    def admit(self, account_id, workspace_id, source):
        return Admission(True)


def settings_service():
    provisioning = service()
    return SettingsService(
        provisioning.current_account_id,
        provisioning.locked_account_id,
        AllowSettings(),
        PostgresLocks(),
    )


class SettingsTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.created = (
            service().create(self.token, "Clinic", "ar", "key", "local", str(uuid4())).body
        )
        self.workspace_id = self.created["id"]
        self.settings = settings_service()
        self.initial = self.settings.read(self.token, self.workspace_id)

    def update(self, values, tag=None):
        return self.settings.update_workspace_settings(
            self.token, self.workspace_id, values, tag or self.initial.etag, "local", str(uuid4())
        )

    def test_change_event_and_creation_replay(self):
        receipt = ProvisioningReceipt.objects.values().get()
        created_event = Event.objects.values().get(type="workspace.created")
        result = self.update({"currency": "SAR", "time_zone": "Asia/Riyadh"})
        self.assertEqual(result.body["default_locale"], "ar")
        event = Event.objects.get(type="workspace.updated")
        self.assertEqual(str(event.workspace_id), self.workspace_id)
        self.assertEqual(
            event.data,
            {
                "object": "workspace",
                "id": self.workspace_id,
                "default_locale": "ar",
                "currency": "SAR",
                "time_zone": "Asia/Riyadh",
                "updated_at": result.body["updated_at"],
            },
        )
        self.assertEqual(event.actor_type, "member")
        self.assertEqual(ProvisioningReceipt.objects.values().get(), receipt)
        self.assertEqual(Event.objects.values().get(type="workspace.created"), created_event)
        replay = service().create(self.token, "Clinic", "ar", "key", "local", str(uuid4()))
        self.assertTrue(replay.replayed)
        self.assertEqual(replay.body, self.created)
        self.assertEqual(self.settings.read(self.token, self.workspace_id), result)

    def test_noop_stale_and_monotonic_time(self):
        workspace = Workspace.objects.get(pk=self.workspace_id)
        future = workspace.updated_at + timedelta(days=1)
        Workspace.objects.filter(pk=workspace.pk).update(updated_at=future)
        initial = self.settings.read(self.token, self.workspace_id)
        with patch("apps.workspaces.application.settings.timezone.now", return_value=future):
            noop = self.update({"currency": "EGP"}, initial.etag)
            self.assertEqual(noop.etag, initial.etag)
            changed = self.update({"currency": "USD"}, initial.etag)
            reverted = self.update({"currency": "EGP"}, changed.etag)
        workspace.refresh_from_db()
        self.assertEqual(workspace.updated_at, future + timedelta(microseconds=2))
        self.assertNotEqual(reverted.etag, initial.etag)
        with self.assertRaises(StaleSettings):
            self.update({"currency": "EGP"}, initial.etag)
        self.assertEqual(Event.objects.filter(type="workspace.updated").count(), 2)

    def test_legacy_omissions_and_rollback_after_event_insert(self):
        Workspace.objects.filter(pk=self.workspace_id).update(
            currency="OLD", time_zone="Legacy/Zone"
        )
        initial = self.settings.read(self.token, self.workspace_id)

        def fail_after_insert(**kwargs):
            record_workspace_updated(**kwargs)
            raise RuntimeError("synthetic failure")

        with (
            patch(
                "apps.workspaces.application.settings.record_workspace_updated",
                side_effect=fail_after_insert,
            ),
            self.assertRaises(RuntimeError),
        ):
            self.update({"default_locale": "en"}, initial.etag)
        self.assertEqual(self.settings.read(self.token, self.workspace_id), initial)
        self.assertFalse(Event.objects.filter(type="workspace.updated").exists())
        changed = self.update({"default_locale": "en"}, initial.etag)
        self.assertEqual(changed.body["currency"], "OLD")
        self.assertEqual(changed.body["time_zone"], "Legacy/Zone")

    def test_unrelated_workspace_is_unchanged(self):
        _, token, _ = make_account()
        other = service().create(token, "Other", "en", "key", "local", str(uuid4())).body
        self.update({"currency": "AED"})
        self.assertEqual(self.settings.read(token, other["id"]).body, other)
        self.assertFalse(
            Event.objects.filter(workspace_id=other["id"], type="workspace.updated").exists()
        )

    def test_audit_tracks_only_committed_changed_names(self):
        result = self.update(
            {"currency": "SAR", "time_zone": "Asia/Riyadh", "default_locale": "ar"}
        )
        event = Event.objects.get(type="workspace.updated")
        entry = WorkspaceAuditEntry.objects.get(action="workspace.settings_updated")
        workspace = Workspace.objects.get(pk=self.workspace_id)
        member = Membership.objects.get(workspace=workspace)
        self.assertEqual(entry.workspace_id, workspace.pk)
        self.assertEqual(entry.actor_membership_id, member.pk)
        self.assertEqual(entry.request_id, event.request_id)
        self.assertEqual(entry.occurred_at, workspace.updated_at)
        self.assertEqual(entry.occurred_at, event.occurred_at)
        self.assertEqual(entry.changed_fields, ["currency", "time_zone"])
        self.settings.read(self.token, self.workspace_id)
        self.update({"currency": "SAR"}, result.etag)
        with self.assertRaises(StaleSettings):
            self.update({"currency": "EGP"})
        with self.assertRaises(SettingsValidation):
            self.update({"currency": "invalid"}, result.etag)
        with (
            patch.object(self.settings.admission, "admit", return_value=Admission(False, 17)),
            self.assertRaises(RateLimited),
        ):
            self.update({"currency": "EGP"}, result.etag)
        self.assertEqual(WorkspaceAuditEntry.objects.count(), 2)
        self.update({"currency": "EGP"}, result.etag)
        self.assertEqual(WorkspaceAuditEntry.objects.count(), 3)
        self.assertTrue(
            WorkspaceAuditEntry.objects.filter(
                action="workspace.settings_updated", changed_fields=["currency"]
            ).exists()
        )
