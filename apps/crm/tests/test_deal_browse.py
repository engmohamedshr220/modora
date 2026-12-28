from urllib.parse import urlsplit
from uuid import uuid4

from apps.crm.tests.test_lead_capture import LeadCaptureApiTests


class DealBrowseTests(LeadCaptureApiTests):
    def _convert(self, index):
        lead = self._create(
            {"full_name": f"Lead {index}", "email": f"lead{index}@example.com"}, key=f"lead-{index}"
        ).json()["id"]
        response = self.client.post(
            f"/v1/leads/{lead}/deal",
            data={"title": f"Deal {index}"},
            content_type="application/json",
            **self._headers(key=f"deal-{index}"),
        )
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()["id"]

    def test_paging_filter_detail_and_history(self):
        virtual_default = self.client.get(
            "/v1/deals?stage=qualified", HTTP_MODORA_WORKSPACE=self.workspace_id
        )
        self.assertEqual(virtual_default.status_code, 200, virtual_default.content)
        ids = {self._convert(index) for index in range(6)}
        first = self.client.get(
            "/v1/deals?stage=qualified&limit=2", HTTP_MODORA_WORKSPACE=self.workspace_id
        )
        self.assertEqual(first.status_code, 200, first.content)
        page = first.json()
        self.assertEqual(len(page["results"]), 2)
        self.assertTrue(page["next"])
        first_cursor = urlsplit(page["next"])
        deal_results = list(page["results"])
        while page["next"]:
            cursor = urlsplit(page["next"])
            response = self.client.get(
                f"{cursor.path}?{cursor.query}", HTTP_MODORA_WORKSPACE=self.workspace_id
            )
            self.assertEqual(response.status_code, 200, response.content)
            page = response.json()
            deal_results.extend(page["results"])
        self.assertEqual(len(deal_results), 6)
        self.assertEqual(len({item["id"] for item in deal_results}), 6)
        self.assertEqual({item["id"] for item in deal_results}, ids)
        deal_id = next(iter(ids))
        detail = self.client.get(f"/v1/deals/{deal_id}", HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail["ETag"], '"v1"')
        tag = '"v1"'
        for index, stage in enumerate(
            ("proposal", "negotiation", "qualified", "proposal", "negotiation")
        ):
            moved = self.client.patch(
                f"/v1/deals/{deal_id}/stage",
                data={"stage_code": stage},
                content_type="application/json",
                **self._headers(key=f"history-{index}", if_match=tag),
            )
            self.assertEqual(moved.status_code, 200, moved.content)
            tag = moved["ETag"]
        activity = self.client.get(
            f"/v1/deals/{deal_id}/activity?limit=2",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(activity.status_code, 200, activity.content)
        activity_page = activity.json()
        history_results = list(activity_page["results"])
        next_cursor = activity_page["next"]
        while next_cursor:
            cursor = urlsplit(next_cursor)
            response = self.client.get(
                f"{cursor.path}?{cursor.query}", HTTP_MODORA_WORKSPACE=self.workspace_id
            )
            self.assertEqual(response.status_code, 200, response.content)
            activity_page = response.json()
            history_results.extend(activity_page["results"])
            next_cursor = activity_page["next"]
        self.assertEqual(len(history_results), 6)
        self.assertEqual(len({row["id"] for row in history_results}), 6)
        self.assertEqual(history_results[0]["kind"], "stage_changed")
        self.assertNotIn("title", history_results[0])
        self.assertEqual(
            self.client.get(
                "/v1/deals?stage=missing", HTTP_MODORA_WORKSPACE=self.workspace_id
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get(
                f"/v1/deals/{uuid4()}", HTTP_MODORA_WORKSPACE=self.workspace_id
            ).status_code,
            404,
        )
        reused = self.client.get(
            f"/v1/deals?stage=proposal&limit=2&cursor={first_cursor.query.split('cursor=', 1)[1]}",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(reused.status_code, 400)
