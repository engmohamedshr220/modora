from unittest.mock import patch
from uuid import uuid4

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.crm.models import DealActivity, FollowUp
from apps.crm.tests.test_deal_api import ORIGIN, ApiFixtures
from apps.integrations.models import Event, IdempotencyRecord
from apps.workspaces.models import Branch, Department, Membership, Workspace, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service

FOLLOW_UP_SETTINGS = {
    "ALLOWED_HOSTS": ["testserver"],
    "REGISTRATION_ORIGIN": ORIGIN,
    "PLATFORM_SESSION_LOOPBACK_HTTP": True,
    "CSRF_COOKIE_SECURE": False,
    "PASSWORD_HASHERS": ["django.contrib.auth.hashers.MD5PasswordHasher"],
}


class FollowUpFixtures(ApiFixtures):
    def setUp(self):
        super().setUp()
        self.owner = Membership.objects.get(workspace_id=self.workspace_id, user=self.account)
        self.zone = self.owner.workspace.time_zone

    def branch(self, code):
        now = timezone.now()
        return Branch.objects.create(
            workspace_id=self.workspace_id,
            code=code,
            name={"en": code, "ar": code},
            created_at=now,
            updated_at=now,
        )

    def department(self, branch, code):
        now = timezone.now()
        return Department.objects.create(
            workspace_id=self.workspace_id,
            branch=branch,
            code=code,
            name={"en": code, "ar": code},
            created_at=now,
            updated_at=now,
        )

    def deal(self, *, branch=None, department=None):
        lead = self.lead(branch=branch)
        if department is not None:
            lead.department = department
            lead.save(update_fields=["department"])
        response = self.convert(lead, key=str(uuid4()))
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()["id"]

    def body(self, **changes):
        return {
            "title": "Private follow up",
            "assignee_membership_id": str(self.owner.pk),
            "due_local": "2027-01-11T09:30",
            "time_zone": self.zone,
            **changes,
        }

    def create(self, deal, *, client=None, key=None, **changes):
        client = client or self.client
        return client.post(
            f"/v1/deals/{deal}/follow_ups",
            self.body(**changes),
            content_type="application/json",
            **self.headers(client=client, key=key or str(uuid4())),
        )

    def update(self, route, body, *, client=None, key=None, etag='"v1"'):
        client = client or self.client
        return client.patch(
            route,
            body,
            content_type="application/json",
            **self.headers(client=client, key=key or str(uuid4()), etag=etag),
        )

    def get(self, route, *, client=None, **headers):
        return (client or self.client).get(
            route, HTTP_MODORA_WORKSPACE=self.workspace_id, **headers
        )

    def assert_problem(self, response, status, code):
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(response.json()["code"], code)


@override_settings(**FOLLOW_UP_SETTINGS)
class FollowUpApiTests(FollowUpFixtures, TestCase):
    def test_create_read_replay_and_private_side_effects(self):
        deal = self.deal()
        response = self.create(deal, key="follow-up")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response["ETag"], '"v1"')
        self.assertEqual(response["Cache-Control"], "no-store")
        replay = self.create(deal, key="follow-up")
        self.assertEqual(replay.status_code, 201, replay.content)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(replay.json(), response.json())
        self.assertEqual(FollowUp.objects.count(), 1)
        self.assertEqual(DealActivity.objects.filter(kind="follow_up_created").count(), 1)
        event = Event.objects.get(type="follow_up.created")
        audit = WorkspaceAuditEntry.objects.get(action="follow_up.created")
        self.assertEqual(set(event.data), {"object", "id", "deal_id", "version"})
        self.assertEqual(set(audit.changed_fields), {"id", "deal_id", "version", "actor_type"})
        receipt = IdempotencyRecord.objects.get(operation="crm.follow_ups.create").response_body
        self.assertNotIn("assignee_label", receipt)
        detail = self.get(response["Location"])
        self.assertEqual(detail.status_code, 200, detail.content)
        self.assertEqual(detail.json()["id"], response.json()["id"])
        different = self.create(deal, key="follow-up", title="A different title")
        self.assert_problem(different, 409, "idempotency_key_reused")

    def test_replay_masks_revoked_member_label(self):
        deal = self.deal()
        provider = self.member("provider")
        member = Membership.objects.get(workspace_id=self.workspace_id, role="provider")
        created = self.create(deal, key="retry", assignee_membership_id=str(member.pk))
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.json()["assignee_label"], member.user.email)
        Membership.objects.filter(pk=member.pk).update(status="revoked", revoked_at=timezone.now())
        replay = self.create(deal, key="retry", assignee_membership_id=str(member.pk))
        self.assertEqual(replay.status_code, 201, replay.content)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertFalse(replay.json()["assignee_available"])
        self.assertNotIn(member.user.email, replay.content.decode())
        self.assertEqual(replay.json()["assignee_membership_id"], str(member.pk))
        detail = self.get(created["Location"], HTTP_ACCEPT_LANGUAGE="ar")
        self.assertEqual(detail.json()["assignee_label"], "عضو فريق المبيعات")
        self.assertEqual(self.get(created["Location"], client=provider).status_code, 404)

    def test_reassignment_completion_no_op_and_terminal_history(self):
        deal = self.deal()
        assigned = self.member("provider")
        first = Membership.objects.get(workspace_id=self.workspace_id, role="provider")
        other = self.member("provider")
        created = self.create(deal)
        self.assertEqual(created.status_code, 201, created.content)
        route = created["Location"]
        no_op = self.update(route, {"title": "  Private follow up  "})
        self.assertEqual(no_op["ETag"], '"v1"')
        edited_values = {
            "title": "Call again",
            "assignee_membership_id": str(first.pk),
            "due_local": "2027-01-12T09:30",
            "time_zone": self.zone,
        }
        edited = self.update(route, edited_values, key="edit")
        self.assertEqual(edited.status_code, 200, edited.content)
        self.assertEqual(edited["ETag"], '"v2"')
        denied = self.update(route, {"status": "completed"}, client=other, etag='"v2"')
        self.assert_problem(denied, 403, "follow_up_not_assigned")
        denied = self.update(route, {"status": "cancelled"}, client=assigned, etag='"v2"')
        self.assert_problem(denied, 403, "permission_denied")
        completed = self.update(route, {"status": "completed"}, client=assigned, etag='"v2"')
        self.assertEqual(completed.status_code, 200, completed.content)
        self.assertEqual(completed.json()["status"], "completed")
        self.assertEqual(completed["ETag"], '"v3"')
        self.assertIsNotNone(completed.json()["resolved_at"])
        self.assert_problem(
            self.update(route, {"status": "cancelled"}, etag='"v2"'), 412, "precondition_failed"
        )
        self.assert_problem(
            self.update(route, {"title": "Closed"}, etag='"v3"'), 409, "follow_up_terminal"
        )
        replay = self.update(route, edited_values, key="edit")
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(replay.json(), edited.json())
        activity = self.get(f"/v1/deals/{deal}/activity")
        items = [item for item in activity.json()["results"] if item.get("follow_up_id")]
        self.assertEqual(
            [item["kind"] for item in items],
            ["follow_up_completed", "follow_up_updated", "follow_up_created"],
        )
        self.assertTrue(all(item["follow_up_id"] == created.json()["id"] for item in items))
        self.assertNotIn("Call again", activity.content.decode())
        self.assertEqual(Event.objects.filter(type__startswith="follow_up.").count(), 3)
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(action__startswith="follow_up.").count(), 3
        )

    def test_provider_reads_other_visible_follow_ups_but_cannot_complete_them(self):
        deal = self.deal()
        assigned_client = self.member("provider")
        assigned = Membership.objects.filter(
            workspace_id=self.workspace_id, role="provider"
        ).latest("created_at")
        other_client = self.member("provider")
        created = self.create(deal, assignee_membership_id=str(assigned.pk), key="provider-visible")
        self.assertEqual(created.status_code, 201, created.content)

        self.assertEqual(self.get(created["Location"], client=assigned_client).status_code, 200)
        other_detail = self.get(created["Location"], client=other_client)
        self.assertEqual(other_detail.status_code, 200, other_detail.content)
        other_page = self.get("/v1/follow_ups", client=other_client)
        self.assertEqual(other_page.status_code, 200, other_page.content)
        self.assertEqual(len(other_page.json()["results"]), 1)
        own_page = self.get("/v1/follow_ups?assigned_to=me", client=other_client)
        self.assertEqual(own_page.status_code, 200, own_page.content)
        self.assertEqual(own_page.json()["results"], [])
        self.assert_problem(
            self.update(created["Location"], {"status": "completed"}, client=other_client),
            403,
            "follow_up_not_assigned",
        )

    def test_bearer_scopes_and_queue_filters(self):
        deal = self.deal()
        bearer = Client()
        reader = self.credential(["follow_ups:read"])
        writer = self.credential(["follow_ups:write"])
        completer = self.credential(["follow_ups:complete"])

        def auth(secret):
            return {"HTTP_AUTHORIZATION": f"Bearer {secret}", "secure": True}

        route = f"/v1/deals/{deal}/follow_ups"
        denied = bearer.get(f"/v1/deals/{deal}/follow_up_assignees", **auth(reader))
        self.assert_problem(denied, 403, "permission_denied")
        created = bearer.post(
            route,
            self.body(),
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY="bearer-create",
            **auth(writer),
        )
        self.assertEqual(created.status_code, 201, created.content)
        detail = created["Location"]
        self.assertEqual(bearer.get(detail, **auth(reader)).status_code, 200)
        self.assert_problem(
            bearer.get("/v1/follow_ups?assigned_to=me", **auth(reader)), 400, "validation_error"
        )
        queue = bearer.get(f"/v1/follow_ups?assignee_membership_id={self.owner.pk}", **auth(reader))
        self.assertEqual(len(queue.json()["results"]), 1)
        for secret, body in (
            (writer, {"status": "completed"}),
            (completer, {"status": "cancelled"}),
        ):
            denied = bearer.patch(
                detail,
                body,
                content_type="application/json",
                HTTP_IF_MATCH='"v1"',
                HTTP_IDEMPOTENCY_KEY="bearer-resolve",
                **auth(secret),
            )
            self.assert_problem(denied, 403, "permission_denied")
        completed = bearer.patch(
            detail,
            {"status": "completed"},
            content_type="application/json",
            HTTP_IF_MATCH='"v1"',
            HTTP_IDEMPOTENCY_KEY="bearer-resolve",
            **auth(completer),
        )
        self.assertEqual(completed.status_code, 200, completed.content)

    def test_scoped_assignment_and_archived_deal(self):
        branch = self.branch("first")
        department = self.department(branch, "first")
        other_department = self.department(branch, "second")
        deal = self.deal(branch=branch, department=department)
        operator = self.member("receptionist", branch=branch)
        outside = self.member("provider", branch=branch)
        member = Membership.objects.get(workspace_id=self.workspace_id, role="provider")
        Membership.objects.filter(pk=member.pk).update(department=other_department)
        eligible = self.get(f"/v1/deals/{deal}/follow_up_assignees", client=operator)
        self.assertEqual(eligible.status_code, 200, eligible.content)
        self.assertNotIn(str(member.pk), [row["id"] for row in eligible.json()["results"]])
        self.assert_problem(
            self.create(deal, client=operator, assignee_membership_id=str(member.pk)),
            422,
            "assignee_unavailable",
        )
        self.assert_problem(
            self.get(f"/v1/deals/{deal}/follow_ups", client=outside), 404, "not_found"
        )
        foreign, token, _ = make_account()
        other_workspace = (
            service()
            .create(token, "Foreign", "en", "foreign-follow-up", "local", str(uuid4()))
            .body["id"]
        )
        foreign_member = Membership.objects.get(workspace_id=other_workspace, user=foreign)
        self.assert_problem(
            self.create(deal, assignee_membership_id=str(foreign_member.pk)),
            422,
            "assignee_unavailable",
        )
        created = self.create(deal, client=operator)
        self.assertEqual(created.status_code, 201, created.content)
        Branch.objects.filter(pk=branch.pk).update(status="archived")
        self.assert_problem(self.create(deal), 422, "assignee_out_of_scope")
        self.assertEqual(self.get(created["Location"]).status_code, 200)
        cancelled = self.update(created["Location"], {"status": "cancelled"})
        self.assertEqual(cancelled.status_code, 200, cancelled.content)

    def test_dst_and_time_zone_change_keep_original_instant(self):
        deal = self.deal()
        self.zone = "America/New_York"
        Workspace.objects.filter(pk=self.workspace_id).update(time_zone=self.zone)
        self.assert_problem(
            self.create(deal, due_local="2024-03-10T02:30"), 422, "nonexistent_local_time"
        )
        ambiguous = self.create(deal, due_local="2024-11-03T01:30")
        self.assert_problem(ambiguous, 422, "ambiguous_local_time")
        self.assertEqual(ambiguous.json()["allowed_offsets"], [-300, -240])
        created = self.create(deal, due_local="2024-11-03T01:30", utc_offset_minutes=-300)
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created.json()["due_at"], "2024-11-03T06:30:00Z")
        Workspace.objects.filter(pk=self.workspace_id).update(time_zone="UTC")
        self.assert_problem(
            self.update(
                created["Location"], {"due_local": "2027-03-10T09:00", "time_zone": self.zone}
            ),
            409,
            "workspace_time_zone_changed",
        )
        detail = self.get(created["Location"]).json()
        self.assertEqual(detail["due_at"], "2024-11-03T06:30:00Z")
        self.assertEqual(detail["workspace_time_zone"], "UTC")
        self.assertEqual(detail["version"], 1)

    def test_failed_create_rolls_back_each_write_boundary(self):
        deal = self.deal()
        for target in (
            "apps.crm.application.follow_ups.FollowUp.objects.create",
            "apps.crm.application.follow_ups.DealActivity.objects.create",
            "apps.crm.application.follow_ups.record_follow_up_audit",
            "apps.crm.application.follow_ups.record_event",
        ):
            with self.subTest(target=target):
                with patch(target, side_effect=RuntimeError("test")):
                    response = self.create(deal)
                self.assert_problem(response, 500, "internal_error")
                self.assertFalse(FollowUp.objects.exists())
                self.assertFalse(DealActivity.objects.filter(kind="follow_up_created").exists())
                self.assertFalse(Event.objects.filter(type="follow_up.created").exists())
                self.assertFalse(
                    WorkspaceAuditEntry.objects.filter(action="follow_up.created").exists()
                )
                self.assertFalse(
                    IdempotencyRecord.objects.filter(operation="crm.follow_ups.create").exists()
                )

    def test_failed_receipt_completion_rolls_back_follow_up_and_side_effects(self):
        deal = self.deal()
        original_save = IdempotencyRecord.save

        def fail_on_completion(record, *args, **kwargs):
            if record.status == "completed":
                raise RuntimeError("receipt")
            return original_save(record, *args, **kwargs)

        with patch.object(IdempotencyRecord, "save", autospec=True, side_effect=fail_on_completion):
            response = self.create(deal)
        self.assert_problem(response, 500, "internal_error")
        self.assertFalse(FollowUp.objects.exists())
        self.assertFalse(DealActivity.objects.filter(kind="follow_up_created").exists())
        self.assertFalse(Event.objects.filter(type="follow_up.created").exists())
        self.assertFalse(WorkspaceAuditEntry.objects.filter(action="follow_up.created").exists())
        self.assertFalse(
            IdempotencyRecord.objects.filter(operation="crm.follow_ups.create").exists()
        )

    def test_deal_outcome_leaves_follow_up_open(self):
        deal = self.deal()
        created = self.create(deal)
        self.assertEqual(created.status_code, 201, created.content)
        response = self.client.patch(
            f"/v1/deals/{deal}/stage",
            {"stage_code": "won"},
            content_type="application/json",
            **self.headers(key="won", etag='"v1"'),
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.get(created["Location"]).json(), created.json())
