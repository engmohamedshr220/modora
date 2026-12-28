from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connections
from django.test import Client, TransactionTestCase, override_settings

from apps.crm.models import DealActivity, FollowUp
from apps.crm.tests.test_follow_up_api import FOLLOW_UP_SETTINGS, FollowUpFixtures
from apps.integrations.models import Event, IdempotencyRecord
from apps.workspaces.models import WorkspaceAuditEntry


@override_settings(**FOLLOW_UP_SETTINGS)
class FollowUpConcurrencyTests(FollowUpFixtures, TransactionTestCase):
    def concurrent(self, first, second):
        self.assertEqual(connections["default"].vendor, "postgresql")
        ready = Barrier(2)

        def run(operation):
            browser = Client(enforce_csrf_checks=True)
            browser.cookies["modora_session"] = self.token
            try:
                ready.wait(timeout=5)
                return operation(browser)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run, operation) for operation in (first, second)]
            return [future.result(timeout=15) for future in futures]

    def test_same_create_key_on_two_connections(self):
        deal = self.deal()

        def create(browser):
            return self.create(deal, client=browser, key="competing-create")

        first, second = self.concurrent(create, create)
        self.assertEqual([first.status_code, second.status_code], [201, 201])
        self.assertEqual(first.json(), second.json())
        self.assertEqual(
            sum(response.get("Idempotent-Replayed") == "true" for response in (first, second)), 1
        )
        self.assertEqual(FollowUp.objects.count(), 1)
        self.assertEqual(Event.objects.filter(type="follow_up.created").count(), 1)
        self.assertEqual(DealActivity.objects.filter(kind="follow_up_created").count(), 1)
        self.assertEqual(WorkspaceAuditEntry.objects.filter(action="follow_up.created").count(), 1)
        self.assertEqual(
            IdempotencyRecord.objects.filter(operation="crm.follow_ups.create").count(), 1
        )

    def test_competing_completion_and_cancellation(self):
        created = self.create(self.deal())
        self.assertEqual(created.status_code, 201, created.content)
        route = created["Location"]
        first, second = self.concurrent(
            lambda browser: self.update(route, {"status": "completed"}, client=browser),
            lambda browser: self.update(route, {"status": "cancelled"}, client=browser),
        )
        self.assertEqual(sorted((first.status_code, second.status_code)), [200, 412])
        final = FollowUp.objects.get(pk=created.json()["id"])
        self.assertIn(final.status, ("completed", "cancelled"))
        self.assertEqual(final.version, 2)
        self.assertEqual(Event.objects.filter(type=f"follow_up.{final.status}").count(), 1)
        self.assertEqual(DealActivity.objects.filter(kind=f"follow_up_{final.status}").count(), 1)
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(action=f"follow_up.{final.status}").count(), 1
        )
        self.assertEqual(Event.objects.filter(type__startswith="follow_up.").count(), 2)
        self.assertEqual(
            IdempotencyRecord.objects.filter(operation="crm.follow_ups.update").count(), 1
        )
