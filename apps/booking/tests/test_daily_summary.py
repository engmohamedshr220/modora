from datetime import UTC, date, datetime

from django.test import RequestFactory, SimpleTestCase

from apps.booking.api.daily_summary_views import daily_summary_endpoint
from apps.booking.domain.daily_summary import (
    SummaryCounts,
    compute_next_actions,
    day_range_utc,
)


class DailySummaryDomainTests(SimpleTestCase):
    def test_day_range_utc_handles_utc_and_named_timezone(self):
        start, end = day_range_utc(date(2026, 5, 10), "UTC")
        self.assertEqual(start, datetime(2026, 5, 10, 0, 0, tzinfo=UTC))
        self.assertEqual(end, datetime(2026, 5, 11, 0, 0, tzinfo=UTC))

        cairo_start, cairo_end = day_range_utc(date(2026, 5, 10), "Africa/Cairo")
        self.assertLess(cairo_start, cairo_end)
        self.assertEqual((cairo_end - cairo_start).total_seconds(), 86400)

    def test_day_range_utc_falls_back_on_unknown_timezone(self):
        start, end = day_range_utc(date(2026, 5, 10), "Invalid/Zone")
        self.assertEqual(start, datetime(2026, 5, 10, 0, 0, tzinfo=UTC))
        self.assertEqual(end, datetime(2026, 5, 11, 0, 0, tzinfo=UTC))

    def test_summary_counts_total_and_dict(self):
        counts = SummaryCounts(requested=2, confirmed=3, checked_in=1, completed=4)
        data = counts.as_dict()
        self.assertEqual(data["total"], 10)
        self.assertEqual(data["requested"], 2)
        self.assertEqual(data["confirmed"], 3)
        self.assertEqual(data["checked_in"], 1)
        self.assertEqual(data["completed"], 4)
        self.assertEqual(data["no_show"], 0)

    def test_compute_next_actions_orders_by_priority(self):
        counts = SummaryCounts(requested=2, confirmed=1, checked_in=1)
        actions = compute_next_actions(
            counts=counts,
            check_in_due_count=1,
            no_show_candidate_count=1,
            profile_published=False,
            has_availability=False,
        )
        self.assertEqual(
            [a.kind for a in actions],
            [
                "confirm_pending",
                "check_in_due",
                "complete_checked_in",
                "mark_no_show",
                "publish_profile",
                "add_availability",
            ],
        )

    def test_compute_next_actions_empty_when_nothing_pending(self):
        counts = SummaryCounts(completed=3)
        actions = compute_next_actions(
            counts=counts,
            check_in_due_count=0,
            no_show_candidate_count=0,
            profile_published=True,
            has_availability=True,
        )
        self.assertEqual(actions, ())


class DailySummaryViewValidationTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_rejects_non_get_method(self):
        request = self.factory.post("/v1/appointments/daily_summary")
        response = daily_summary_endpoint(request)
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "GET")
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_rejects_invalid_date_query(self):
        request = self.factory.get("/v1/appointments/daily_summary?date=not-a-date")
        response = daily_summary_endpoint(request)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_rejects_unknown_query_param(self):
        request = self.factory.get("/v1/appointments/daily_summary?foo=bar")
        response = daily_summary_endpoint(request)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response["Cache-Control"], "no-store")
