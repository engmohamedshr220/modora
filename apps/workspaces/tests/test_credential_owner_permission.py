from django.db import transaction
from django.test import TransactionTestCase

from apps.workspaces.application.permissions import credential_owner_membership
from apps.workspaces.models import Membership
from apps.workspaces.tests.helpers import make_account, service


class CredentialOwnerPermissionTests(TransactionTestCase):
    def test_owner_authority_and_lock(self):
        owner, token, _ = make_account()
        workspace = service().create(token, "Clinic", "en", "key", "local", None).body
        member = Membership.objects.get(workspace_id=workspace["id"])
        other, _, _ = make_account()
        self.assertEqual(credential_owner_membership(owner.pk, workspace["id"]), member.pk)
        with self.assertRaises(RuntimeError):
            credential_owner_membership(owner.pk, workspace["id"], lock=True)
        with transaction.atomic():
            self.assertEqual(
                credential_owner_membership(owner.pk, workspace["id"], lock=True), member.pk
            )
            self.assertIsNone(credential_owner_membership(other.pk, workspace["id"], lock=True))
        Membership.objects.filter(pk=member.pk).update(status="inactive")
        self.assertIsNone(credential_owner_membership(owner.pk, workspace["id"]))
        with transaction.atomic():
            self.assertIsNone(credential_owner_membership(owner.pk, workspace["id"], lock=True))
