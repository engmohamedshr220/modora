from datetime import timedelta
from uuid import uuid4

from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.booking.models import Appointment
from apps.booking.tests.test_reservations import COLLECTION, ReservationFixture
from apps.catalog.tests.test_schedules import BROWSER
from apps.customers.models import Customer
from apps.workspaces.tests.helpers import make_account
from apps.workspaces.tests.helpers import service as workspace_service

CALENDAR = "/v1/appointment_calendar"


@BROWSER
class AppointmentCalendarApiTests(ReservationFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.read_credential = self.make_credential(["appointments:read"])

    def make_appointment(self, offset_minutes, *, status="confirmed", customer=None):
        now = timezone.now()
        start = self.start + timedelta(minutes=offset_minutes)
        return Appointment.objects.create(
            workspace_id=self.workspace,
            service_id=self.offering.pk,
            provider_id=self.provider.pk,
            location_id=self.location.pk,
            customer_id=customer.pk if customer else self.customer.pk,
            starts_at=start,
            ends_at=start + timedelta(minutes=30),
            occupied_start=start,
            occupied_end=start + timedelta(minutes=30),
            status=status,
            time_zone=self.location.time_zone,
            source=Appointment.Source.DASHBOARD,
            created_at=now,
            updated_at=now,
        )

    def test_calendar_range_pagination_filters_and_n_plus_one_prevention(self):
        now = timezone.now()
        for idx in range(10):
            cust = Customer.objects.create(
                workspace_id=self.workspace,
                full_name=f"Customer {idx}",
                created_at=now,
                updated_at=now,
            )
            self.make_appointment(idx * 30, customer=cust)

        start_param = (self.start - timedelta(hours=1)).isoformat()
        end_param = (self.start + timedelta(days=2)).isoformat()
        response = self.client.get(
            CALENDAR,
            {"starts_from": start_param, "starts_to": end_param, "limit": 5},
            HTTP_MODORA_WORKSPACE=str(self.workspace),
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["Cache-Control"], "no-store")
        body = response.json()
        self.assertEqual(len(body["results"]), 5)
        self.assertIsNotNone(body["next"])
        self.assertIn("local_starts_at", body["results"][0])
        self.assertIn("service_name", body["results"][0])
        self.assertNotIn("guest_email", body["results"][0])

        # Constant query count regardless of page size (no N+1)
        with CaptureQueriesContext(connection) as small_ctx:
            small = self.client.get(
                CALENDAR,
                {"starts_from": start_param, "starts_to": end_param, "limit": 2},
                HTTP_MODORA_WORKSPACE=str(self.workspace),
            )
        with CaptureQueriesContext(connection) as large_ctx:
            large = self.client.get(
                CALENDAR,
                {"starts_from": start_param, "starts_to": end_param, "limit": 10},
                HTTP_MODORA_WORKSPACE=str(self.workspace),
            )
        self.assertEqual(small.status_code, 200)
        self.assertEqual(large.status_code, 200)
        self.assertEqual(len(small_ctx), len(large_ctx))
        self.assertLessEqual(len(large_ctx), 6)

        # Filtered /v1/appointments check
        hist = self.client.get(
            COLLECTION,
            {"starts_from": start_param, "starts_to": end_param, "status": "confirmed"},
            HTTP_MODORA_WORKSPACE=str(self.workspace),
        )
        self.assertEqual(hist.status_code, 200, hist.content)
        self.assertEqual(len(hist.json()["results"]), 10)

    def test_validation_and_tenant_isolation(self):
        start_param = self.start.isoformat()
        too_wide = (self.start + timedelta(days=32)).isoformat()
        self.assertEqual(
            self.client.get(
                CALENDAR,
                {"starts_from": start_param, "starts_to": too_wide},
                HTTP_MODORA_WORKSPACE=str(self.workspace),
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get(
                CALENDAR,
                {"starts_from": start_param},
                HTTP_MODORA_WORKSPACE=str(self.workspace),
            ).status_code,
            400,
        )
        _, other_token, _ = make_account()
        other_ws = (
            workspace_service()
            .create(other_token, "Other Cal WS", "en", str(uuid4()), "local", None)
            .body["id"]
        )
        self.make_appointment(0)
        other_client = Client(HTTP_HOST="localhost")
        other_client.cookies["modora_session"] = other_token
        self.assertEqual(
            other_client.get(
                CALENDAR,
                {
                    "starts_from": (self.start - timedelta(hours=1)).isoformat(),
                    "starts_to": (self.start + timedelta(hours=1)).isoformat(),
                },
                HTTP_MODORA_WORKSPACE=str(other_ws),
            ).status_code,
            403,
        )
