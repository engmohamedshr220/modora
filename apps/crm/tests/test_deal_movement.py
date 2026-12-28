from unittest.mock import patch

from django.db import DatabaseError

from apps.crm.models import Deal, DealActivity
from apps.crm.tests.test_deal_browse import DealBrowseTests
from apps.integrations.models import Event


class DealMovementTests(DealBrowseTests):
    def _move(self, deal_id, stage, key, version='"v1"'):
        return self.client.patch(
            f"/v1/deals/{deal_id}/stage",
            data={"stage_code": stage},
            content_type="application/json",
            **self._headers(key=key, if_match=version),
        )

    def test_move_replay_stale_noop_and_terminal(self):
        deal_id = self._convert(1)
        first = self._move(deal_id, "proposal", "move-first")
        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(first["ETag"], '"v2"')
        replay = self._move(deal_id, "proposal", "move-first")
        self.assertEqual(replay.json(), first.json())
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(self._move(deal_id, "negotiation", "move-stale").status_code, 412)
        no_op = self._move(deal_id, "proposal", "move-noop", '"v2"')
        self.assertEqual(no_op.status_code, 200)
        self.assertEqual(no_op["ETag"], '"v2"')
        self.assertEqual(DealActivity.objects.filter(deal_id=deal_id).count(), 2)
        self.assertEqual(Event.objects.filter(type="deal.stage_changed").count(), 1)
        self.assertEqual(self._move(deal_id, "won", "move-won", '"v2"').status_code, 200)
        self.assertEqual(self._move(deal_id, "qualified", "move-invalid", '"v3"').status_code, 409)
        self.assertEqual(DealActivity.objects.filter(deal_id=deal_id).count(), 3)

    def test_outbox_failure_rolls_back_move(self):
        deal_id = self._convert(1)
        with patch(
            "apps.crm.application.deals.record_event", side_effect=DatabaseError("injected")
        ):
            result = self._move(deal_id, "proposal", "move-rollback")
        self.assertEqual(result.status_code, 503)
        deal = Deal.objects.select_related("stage").get(pk=deal_id)
        self.assertEqual((deal.version, deal.stage.code), (1, "qualified"))
        self.assertEqual(DealActivity.objects.filter(deal_id=deal_id).count(), 1)
        self.assertEqual(self._move(deal_id, "proposal", "move-rollback").status_code, 200)
