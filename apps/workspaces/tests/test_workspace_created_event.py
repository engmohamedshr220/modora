from django.db import transaction
from django.test import TestCase, TransactionTestCase

from apps.integrations.application.events import record_workspace_created
from apps.integrations.models import Event


class EventTransactionTests(TransactionTestCase):
    def test_requires_transaction(self):
        with self.assertRaises(RuntimeError):
            record_workspace_created(
                workspace_id=None, membership_id=None, updated_at=None, request_id=None
            )


class EventConstraintTests(TestCase):
    def test_envelope_fields(self):
        from django.contrib.auth import get_user_model
        from django.utils import timezone

        from apps.identity.models import PlatformAccount
        from apps.workspaces.models import Membership, Workspace

        now = timezone.now()
        user = get_user_model().objects.create(username="event-test")
        account = PlatformAccount.objects.create(
            credential=user,
            email="a@example.com",
            canonical_email="a@example.com",
            verified_at=now,
            created_at=now,
            updated_at=now,
        )
        workspace = Workspace.objects.create(
            owner=account,
            name="Test",
            default_locale="en",
            currency="EGP",
            time_zone="Africa/Cairo",
        )
        member = Membership.objects.create(
            workspace=workspace, user=account, role="owner", status="active"
        )
        event = record_workspace_created(
            workspace_id=workspace.pk,
            membership_id=member.pk,
            updated_at=workspace.updated_at,
            request_id=None,
        )
        self.assertEqual(event.actor_id, member.pk)
        self.assertEqual(event.data["id"], str(workspace.pk))
        from django.db import IntegrityError

        with self.assertRaises(IntegrityError), transaction.atomic():
            Event.objects.create(
                workspace=workspace,
                type="workspace.created",
                version=1,
                occurred_at=now,
                actor_type="member",
                actor_id=member.pk,
                data={},
            )
