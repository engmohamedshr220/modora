from unittest.mock import patch

from django.db import DatabaseError

from apps.crm.models import Deal, DealActivity, Pipeline
from apps.crm.tests.test_lead_capture import LeadCaptureApiTests
from apps.integrations.models import Event, IdempotencyRecord
from apps.workspaces.models import WorkspaceAuditEntry


class DealConversionTests(LeadCaptureApiTests):
    def test_conversion_replays_and_conflicts_without_duplicate_effects(self):
        lead = self._create().json()["id"]
        url = f"/v1/leads/{lead}/deal"

        def convert(key, title="Private opportunity"):
            return self.client.post(
                url,
                data={"title": title},
                content_type="application/json",
                **self._headers(key=key),
            )

        first = convert("deal-convert-1")
        self.assertEqual(first.status_code, 201, first.content)
        replay = convert("deal-convert-1")
        self.assertEqual(replay.json(), first.json())
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(convert("deal-convert-2").status_code, 409)
        self.assertEqual(convert("deal-convert-1", "Changed").status_code, 409)
        self.assertEqual(Deal.objects.count(), 1)
        self.assertEqual(DealActivity.objects.count(), 1)

    def test_event_failure_rolls_back_conversion_and_pipeline(self):
        lead = self._create().json()["id"]
        with patch(
            "apps.crm.application.deals.record_event", side_effect=DatabaseError("injected")
        ):
            response = self.client.post(
                f"/v1/leads/{lead}/deal",
                data={"title": "Private"},
                content_type="application/json",
                **self._headers(key="deal-rollback"),
            )
        self.assertEqual(response.status_code, 503)
        self.assertFalse(Deal.objects.exists())
        self.assertFalse(DealActivity.objects.exists())
        self.assertFalse(Pipeline.objects.exists())

    def test_persistence_failures_leave_no_partial_conversion_state(self):
        failure_points = (
            "apps.crm.application.deals.Deal.objects.create",
            "apps.crm.application.deals.DealActivity.objects.create",
            "apps.crm.application.deals.record_deal_pipeline_audit",
            "apps.crm.application.deals.record_event",
            "apps.integrations.application.idempotency.IdempotencyRecord.objects.create",
        )
        for index, target in enumerate(failure_points):
            with self.subTest(target=target):
                lead = self._create().json()["id"]
                with patch(target, side_effect=DatabaseError("injected")):
                    response = self.client.post(
                        f"/v1/leads/{lead}/deal",
                        data={"title": "Private"},
                        content_type="application/json",
                        **self._headers(key=f"deal-persistence-failure-{index}"),
                    )
                self.assertEqual(response.status_code, 503, response.content)
                self.assertFalse(Deal.objects.filter(lead_id=lead).exists())
                self.assertFalse(DealActivity.objects.exists())
                self.assertFalse(Pipeline.objects.exists())
                self.assertFalse(Event.objects.filter(type="deal.created").exists())
                self.assertFalse(WorkspaceAuditEntry.objects.filter(action="deal.created").exists())
                self.assertFalse(
                    IdempotencyRecord.objects.filter(operation="crm.deals.convert").exists()
                )

    def test_completed_receipt_failure_rolls_back_conversion_side_effects(self):
        lead = self._create().json()["id"]
        save = IdempotencyRecord.save

        def fail_completed_receipt(record, *args, **kwargs):
            if record.operation == "crm.deals.convert" and record.status == "completed":
                raise DatabaseError("injected completed-receipt failure")
            return save(record, *args, **kwargs)

        with patch(
            "apps.integrations.application.idempotency.IdempotencyRecord.save",
            new=fail_completed_receipt,
        ):
            response = self.client.post(
                f"/v1/leads/{lead}/deal",
                data={"title": "Private"},
                content_type="application/json",
                **self._headers(key="deal-completed-receipt-failure"),
            )
        self.assertEqual(response.status_code, 503, response.content)
        self.assertFalse(Deal.objects.filter(lead_id=lead).exists())
        self.assertFalse(DealActivity.objects.exists())
        self.assertFalse(Pipeline.objects.exists())
        self.assertFalse(Event.objects.filter(type="deal.created").exists())
        self.assertFalse(WorkspaceAuditEntry.objects.filter(action="deal.created").exists())
        self.assertFalse(IdempotencyRecord.objects.filter(operation="crm.deals.convert").exists())
