from datetime import date, timedelta

from django.test import TestCase
from django.utils import timezone

from apps.catalog.application.appointment_offerings import (
    get_appointment_offering,
    list_appointment_offerings,
)
from apps.catalog.application.schedule_exceptions import effective_provider_schedule_days
from apps.catalog.models import Provider, ProviderAssignment
from apps.catalog.tests.test_schedules import BROWSER, WeeklyScheduleFixture
from apps.workspaces.tests.helpers import make_account, service


@BROWSER
class AppointmentOfferingsTests(WeeklyScheduleFixture, TestCase):
    def test_cursor_is_bounded_workspace_bound_and_uses_one_query(self):
        now = timezone.now()
        providers = Provider.objects.bulk_create(
            Provider(
                workspace_id=self.workspace,
                display_name={"en": f"Provider {index}"},
                created_at=now,
                updated_at=now,
            )
            for index in range(28)
        )
        ProviderAssignment.objects.bulk_create(
            ProviderAssignment(
                workspace_id=self.workspace,
                provider=provider,
                service=self.offering,
                location=self.location,
                created_at=now,
            )
            for provider in providers
        )
        with self.assertNumQueries(1):
            first, next_cursor, previous = list_appointment_offerings(self.workspace, None)
        self.assertEqual(len(first), 25)
        self.assertIsNone(previous)
        self.assertIsNotNone(next_cursor)
        with self.assertNumQueries(1):
            second, after_second, before_second = list_appointment_offerings(
                self.workspace, next_cursor
            )
        self.assertEqual(len(second), 4)
        self.assertIsNone(after_second)
        self.assertTrue(
            {row["provider_id"] for row in first}.isdisjoint(row["provider_id"] for row in second)
        )
        with self.assertNumQueries(1):
            previous_page, _, _ = list_appointment_offerings(self.workspace, before_second)
        self.assertEqual(previous_page, first)

        _, other_token, _ = make_account()
        other_workspace = (
            service().create(other_token, "Other", "en", "key", "local", None).body["id"]
        )
        with self.assertRaisesRegex(ValueError, "cursor"):
            list_appointment_offerings(other_workspace, next_cursor)
        self.assertIsNone(
            get_appointment_offering(
                other_workspace, self.offering.pk, self.provider.pk, self.location.pk
            )
        )

    def test_batched_rules_use_fixed_number_of_queries(self):
        first = date(2030, 1, 7)
        with self.assertNumQueries(3):
            days = effective_provider_schedule_days(
                self.workspace, self.provider.pk, self.location.pk, first, first + timedelta(days=6)
            )
        self.assertEqual(len(days), 7)
        self.assertTrue(all(intervals == [] for intervals in days.values()))
        with self.assertNumQueries(0), self.assertRaisesRegex(ValueError, "date"):
            effective_provider_schedule_days(
                self.workspace, self.provider.pk, self.location.pk, first, first + timedelta(days=7)
            )
