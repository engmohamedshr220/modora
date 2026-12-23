from uuid import uuid4

from django.test import TestCase, override_settings

from apps.integrations.models import Event
from apps.workspaces.application.provisioning import read_owned_workspace
from apps.workspaces.models import Membership, ProvisioningReceipt, Workspace
from apps.workspaces.tests.helpers import make_account, service


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ProvisioningTests(TestCase):
    def test_owner_scope_defaults_and_event(self):
        owner, token, _ = make_account()
        other, other_token, _ = make_account()
        provision = service()
        first = provision.create(other_token, "Clinic", "en", "other", "source", uuid4())
        Membership.objects.create(
            workspace_id=first.body["id"], user=owner, role="staff", status="active"
        )
        self.assertIsNone(read_owned_workspace(token, provision.current_account_id))
        self.assertEqual(Workspace.objects.count(), 1)
        request_id = uuid4()
        result = provision.create(token, " Clinic ", "ar", "key", "source", request_id)
        self.assertEqual(result.body["name"], "Clinic")
        self.assertEqual(result.body["currency"], "EGP")
        self.assertEqual(result.body["time_zone"], "Africa/Cairo")
        self.assertEqual(read_owned_workspace(token, provision.current_account_id), result.body)
        workspace = Workspace.objects.get(owner=owner)
        member = Membership.objects.get(workspace=workspace, role="owner", status="active")
        self.assertEqual(member.user_id, owner.pk)
        self.assertTrue(
            Membership.objects.filter(
                workspace_id=first.body["id"], user=owner, role="staff"
            ).exists()
        )
        event = Event.objects.get(workspace=workspace)
        self.assertEqual(event.request_id, request_id)
        self.assertEqual(event.actor_id, member.pk)
        self.assertEqual(event.data["id"], str(workspace.pk))
        self.assertNotIn("Clinic", str(event.data))
        self.assertEqual(ProvisioningReceipt.objects.get(account=owner).response_body, result.body)
        self.assertNotEqual(owner.pk, other.pk)
