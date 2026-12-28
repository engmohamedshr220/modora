from datetime import timedelta
from unittest.mock import patch
from urllib.parse import urlsplit

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.crm.models import FollowUp
from apps.crm.tests.test_follow_up_api import FOLLOW_UP_SETTINGS, FollowUpFixtures
from apps.workspaces.models import Membership, WorkspaceEntitlement


@override_settings(**FOLLOW_UP_SETTINGS)
class FollowUpBrowseTests(FollowUpFixtures, TestCase):
    def test_bidirectional_pages_keep_ties_scope_and_overdue_boundary(self):
        north, south = self.branch("north"), self.branch("south")
        receptionist = self.member("receptionist", branch=north)
        member = Membership.objects.get(workspace_id=self.workspace_id, role="receptionist")
        north_deal, south_deal = self.deal(branch=north), self.deal(branch=south)
        now = timezone.now().replace(second=0, microsecond=0)
        rows = FollowUp.objects.bulk_create(
            [
                FollowUp(
                    workspace_id=self.workspace_id,
                    deal_id=deal,
                    title="Private title",
                    assignee_membership_id=assignee,
                    due_at=now + timedelta(minutes=offset),
                    created_at=now,
                    updated_at=now,
                    created_by_type="member",
                    created_by_id=self.owner.pk,
                )
                for deal, assignee, offset in [
                    (north_deal, member.pk, -1),
                    (north_deal, member.pk, 0),
                    (north_deal, member.pk, 0),
                    (north_deal, member.pk, 0),
                    (north_deal, member.pk, 1),
                    (north_deal, self.owner.pk, 0),
                    (south_deal, self.owner.pk, -1),
                ]
            ]
        )
        ordered = sorted(rows[:5], key=lambda row: (row.due_at, row.pk))
        page_one_path = "/v1/follow_ups?status=open&assigned_to=me&limit=2"
        with patch("apps.crm.application.follow_ups.timezone.now", return_value=now):
            with CaptureQueriesContext(connection) as small:
                one = self.get(page_one_path, client=receptionist)
            with CaptureQueriesContext(connection) as large:
                all_results = self.get(
                    "/v1/follow_ups?status=open&assigned_to=me&limit=100", client=receptionist
                )
            self.assertEqual(len(small), len(large))
            self.assertLessEqual(len(large), 10)
            self.assertEqual(one.status_code, 200, one.content)
            self.assertEqual(all_results.status_code, 200, all_results.content)
            self.assertIsNone(one.json()["previous"])
            two = self.get(one.json()["next"], client=receptionist)
            three = self.get(two.json()["next"], client=receptionist)
            self.assertIsNone(three.json()["next"])
            self.assertEqual(
                self.get(three.json()["previous"], client=receptionist).json()["results"],
                two.json()["results"],
            )
            self.assertEqual(
                self.get(two.json()["previous"], client=receptionist).json()["results"],
                one.json()["results"],
            )
            traversed = [row for page in (one, two, three) for row in page.json()["results"]]
            self.assertEqual([row["id"] for row in traversed], [str(row.pk) for row in ordered])
            self.assertEqual([row["is_overdue"] for row in traversed], [True] * 4 + [False])
            self.assertEqual(urlsplit(one.json()["next"]).netloc, "testserver")

        self.assert_problem(self.get(one.json()["next"]), 400, "validation_error")
        copied = one.json()["next"].replace("status=open", "status=completed")
        self.assert_problem(self.get(copied, client=receptionist), 400, "validation_error")
        self.assert_problem(
            self.get(f"/v1/deals/{south_deal}/follow_ups", client=receptionist), 404, "not_found"
        )
        self.assert_problem(
            self.get(f"/v1/follow_ups?deal_id={south_deal}", client=receptionist), 404, "not_found"
        )
        self.assert_problem(
            self.get(
                f"/v1/follow_ups?assigned_to=me&assignee_membership_id={member.pk}",
                client=receptionist,
            ),
            400,
            "validation_error",
        )
        Membership.objects.filter(pk=member.pk).update(branch=south)
        self.assert_problem(
            self.get(one.json()["next"], client=receptionist), 400, "validation_error"
        )

    def test_resolved_history_and_entitlement_recheck(self):
        deal = self.deal()
        second_deal = self.deal()
        now = timezone.now()
        rows = FollowUp.objects.bulk_create(
            [
                FollowUp(
                    workspace_id=self.workspace_id,
                    deal_id=parent,
                    title="Private title",
                    assignee_membership_id=self.owner.pk,
                    due_at=now - timedelta(days=1),
                    status=status,
                    created_at=now - timedelta(days=1),
                    updated_at=now + timedelta(minutes=offset),
                    resolved_at=now if status != "open" else None,
                    created_by_type="member",
                    created_by_id=self.owner.pk,
                )
                for parent, status, offset in [
                    (deal, "completed", 0),
                    (deal, "completed", 3),
                    (deal, "cancelled", 3),
                    (deal, "open", 0),
                    (second_deal, "completed", 2),
                ]
            ]
        )
        route = f"/v1/deals/{deal}/follow_ups"
        default = self.get(route)
        self.assertEqual([item["id"] for item in default.json()["results"]], [str(rows[3].pk)])
        first = self.get(f"{route}?status=completed&limit=1")
        second = self.get(first.json()["next"])
        self.assertEqual(
            [item["id"] for page in (first, second) for item in page.json()["results"]],
            [str(rows[1].pk), str(rows[0].pk)],
        )
        self.assertTrue(all(not item["is_overdue"] for item in first.json()["results"]))
        WorkspaceEntitlement.objects.filter(
            workspace_id=self.workspace_id, module_code="crm"
        ).update(is_enabled=False)
        self.assert_problem(self.get(second.json()["previous"]), 403, "entitlement_required")

    def test_assignee_cursor_cannot_move_to_another_visible_deal(self):
        self.member("provider")
        first, second = self.deal(), self.deal()
        page = self.get(f"/v1/deals/{first}/follow_up_assignees?limit=1")
        self.assertEqual(page.status_code, 200, page.content)
        moved = page.json()["next"].replace(first, second)
        self.assert_problem(self.get(moved), 400, "validation_error")
