from uuid import uuid4

from django.db import DatabaseError, IntegrityError, connection, transaction
from django.test import Client, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.identity.bootstrap import session_service
from apps.workspaces.application.audit import (
    record_workspace_creation,
    record_workspace_settings_change,
)
from apps.workspaces.application.ports import Unavailable
from apps.workspaces.models import Membership, Workspace, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service
from apps.workspaces.tests.test_settings import settings_service


class AuditWriterTests(TransactionTestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        now = timezone.now()
        self.workspace = Workspace.objects.create(
            owner=self.account,
            name="Synthetic",
            default_locale="en",
            currency="EGP",
            time_zone="Africa/Cairo",
            created_at=now,
            updated_at=now,
        )
        self.member = Membership.objects.create(
            workspace=self.workspace, user=self.account, role="owner", status="active"
        )

    def test_writers_insert_exact_shapes_without_reads(self):
        request_id = uuid4()
        with transaction.atomic(), CaptureQueriesContext(connection) as queries:
            record_workspace_creation(self.workspace, self.member, request_id=request_id)
            record_workspace_settings_change(
                self.workspace,
                self.member,
                changed_fields=["time_zone", "currency", "currency"],
                request_id=str(request_id),
            )
        self.assertEqual(len(queries), 2)
        self.assertTrue(all(query["sql"].startswith("INSERT") for query in queries))
        created = WorkspaceAuditEntry.objects.get(action="workspace.created")
        changed = WorkspaceAuditEntry.objects.get(action="workspace.settings_updated")
        for entry in (created, changed):
            self.assertEqual(entry.workspace_id, self.workspace.pk)
            self.assertEqual(entry.actor_membership_id, self.member.pk)
            self.assertEqual(entry.request_id, request_id)
        self.assertEqual(created.occurred_at, self.workspace.created_at)
        self.assertEqual(created.changed_fields, [])
        self.assertEqual(changed.occurred_at, self.workspace.updated_at)
        self.assertEqual(changed.changed_fields, ["currency", "time_zone"])

    def test_schema_rejects_invalid_action_and_duplicate_creation(self):
        self.assertEqual(connection.vendor, "postgresql")
        values = dict(
            workspace=self.workspace,
            actor_membership_id=self.member.pk,
            occurred_at=self.workspace.created_at,
            changed_fields=[],
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            WorkspaceAuditEntry.objects.create(action="unknown", **values)
        WorkspaceAuditEntry.objects.create(action="workspace.created", **values)
        with self.assertRaises(IntegrityError), transaction.atomic():
            WorkspaceAuditEntry.objects.create(action="workspace.created", **values)
        other, _, _ = make_account()
        workspace = Workspace.objects.create(
            owner=other, name="Other", default_locale="ar", currency="EGP", time_zone="Africa/Cairo"
        )
        member = Membership.objects.create(
            workspace=workspace, user=other, role="owner", status="active"
        )
        with transaction.atomic():
            record_workspace_creation(workspace, member, request_id=None)
        self.assertEqual(WorkspaceAuditEntry.objects.count(), 2)

    def test_guards_reject_before_insert(self):
        with self.assertRaises(RuntimeError):
            record_workspace_creation(self.workspace, self.member, request_id=None)
        unsaved_workspace = Workspace(id=self.workspace.pk)
        unsaved_member = Membership(id=self.member.pk, workspace=self.workspace)
        wrong_member = Membership(id=self.member.pk, workspace_id=uuid4())
        wrong_member._state.adding = False
        with transaction.atomic(), CaptureQueriesContext(connection) as queries:
            for workspace, member in (
                (unsaved_workspace, self.member),
                (self.workspace, unsaved_member),
                (self.workspace, wrong_member),
            ):
                with self.assertRaises(ValueError):
                    record_workspace_creation(workspace, member, request_id=None)
            for fields in ([], ["name"], [None]):
                with self.assertRaises(ValueError):
                    record_workspace_settings_change(
                        self.workspace, self.member, changed_fields=fields, request_id=None
                    )
        self.assertEqual(len(queries), 0)
        self.assertFalse(WorkspaceAuditEntry.objects.exists())

    def test_insert_failure_is_mapped(self):
        from unittest.mock import patch

        with (
            transaction.atomic(),
            patch(
                "apps.workspaces.application.audit.WorkspaceAuditEntry.objects.create",
                side_effect=DatabaseError,
            ),
            self.assertRaises(Unavailable),
        ):
            record_workspace_creation(self.workspace, self.member, request_id=None)
        self.assertFalse(WorkspaceAuditEntry.objects.exists())

    @override_settings(
        ALLOWED_HOSTS=["testserver"],
        REGISTRATION_ORIGIN="http://testserver",
        PLATFORM_SESSION_LOOPBACK_HTTP=True,
        CSRF_COOKIE_SECURE=False,
    )
    def test_private_history_stays_scoped_and_preserves_actor(self):
        request_id = uuid4()
        with transaction.atomic():
            record_workspace_creation(self.workspace, self.member, request_id=request_id)
        _, other_token, _ = make_account()
        other = service().create(other_token, "Other", "ar", "other", "local", request_id).body
        settings = settings_service()
        first = settings.read(self.token, self.workspace.pk)
        second = settings.read(other_token, other["id"])
        for token, workspace_id, snapshot in (
            (self.token, self.workspace.pk, first),
            (other_token, other["id"], second),
        ):
            settings.update_workspace_settings(
                token, workspace_id, {"currency": "USD"}, snapshot.etag, "local", request_id
            )
        entries = list(WorkspaceAuditEntry.objects.order_by("id").values())
        self.assertEqual(len(entries), 4)
        expected_members = {member.workspace_id: member.pk for member in Membership.objects.all()}
        for entry in entries:
            self.assertEqual(
                set(entry),
                {
                    "id",
                    "workspace_id",
                    "action",
                    "actor_membership_id",
                    "occurred_at",
                    "request_id",
                    "changed_fields",
                },
            )
            self.assertEqual(entry["actor_membership_id"], expected_members[entry["workspace_id"]])
            self.assertEqual(entry["request_id"], request_id)
            self.assertEqual(
                entry["changed_fields"],
                [] if entry["action"] == "workspace.created" else ["currency"],
            )
        client = Client()
        client.cookies["modora_session"] = self.token

        def submit(workspace_id):
            return client.patch(
                "/v1/workspaces/current",
                data='{"currency":"SAR"}',
                content_type="application/json",
                HTTP_MODORA_WORKSPACE=str(workspace_id),
                HTTP_ORIGIN="http://testserver",
                HTTP_IF_MATCH=first.etag,
            )

        cross, unknown = submit(other["id"]), submit(uuid4())
        self.assertEqual((cross.status_code, unknown.status_code), (404, 404))
        cross_body, unknown_body = cross.json(), unknown.json()
        cross_body.pop("request_id")
        unknown_body.pop("request_id")
        self.assertEqual(cross_body, unknown_body)
        Membership.objects.filter(pk=self.member.pk).update(status="inactive")
        self.assertEqual(submit(self.workspace.pk).status_code, 404)
        session_service().revoke_current(self.token)
        self.assertEqual(submit(self.workspace.pk).status_code, 401)
        self.assertEqual(list(WorkspaceAuditEntry.objects.order_by("id").values()), entries)
