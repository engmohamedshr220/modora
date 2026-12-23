from uuid import uuid4

from django.test import TestCase

from apps.integrations.models import Event
from apps.workspaces.application.provisioning import read_owned_workspace
from apps.workspaces.models import WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account, service
from apps.workspaces.tests.test_settings import settings_service


class EmptyGrantCompatibilityTests(TestCase):
    def test_core_workspace_flow(self):
        account, token, _ = make_account()
        provision = service()
        original = provision.create(token, "Clinic", "en", "key", "local", str(uuid4())).body
        self.assertEqual(read_owned_workspace(token, provision.current_account_id), original)
        settings = settings_service()
        snapshot = settings.read(token, original["id"])
        updated = settings.update_workspace_settings(
            token, original["id"], {"currency": "SAR"}, snapshot.etag, "local", str(uuid4())
        )
        self.assertEqual(settings.read(token, original["id"]), updated)
        replay = provision.create(token, "Clinic", "en", "key", "local", str(uuid4()))
        self.assertTrue(replay.replayed)
        self.assertEqual(replay.body, original)
        event = Event.objects.get(type="workspace.updated", workspace_id=original["id"])
        self.assertEqual(event.actor_type, "member")
        self.assertFalse(WorkspaceEntitlement.objects.filter(workspace_id=original["id"]).exists())
