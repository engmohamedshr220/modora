from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import UUID

from django.db import connections
from django.test import Client, TransactionTestCase
from django.utils import timezone

from apps.booking.models import Appointment, AppointmentNotification, AppointmentResource
from apps.booking.tests.test_reservations import COLLECTION, ReservationFixture
from apps.catalog.models import BookableResource, Provider, ProviderAssignment, ProviderSchedule
from apps.catalog.tests.test_schedules import BROWSER
from apps.integrations.models import Event
from apps.workspaces.application.entitlements import grant_resource_management


@BROWSER
class P7ExitCheckTests(ReservationFixture, TransactionTestCase):
    """P7 Exit Check: A conflicting resource prevents the entire reservation. Verify a venue workflow."""

    def setUp(self):
        super().setUp()
        grant_resource_management(self.workspace)
        now = timezone.now()
        self.referee = Provider.objects.create(
            workspace_id=self.workspace,
            display_name={"en": "Referee Tarek", "ar": "الحكم طارق"},
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        ProviderAssignment.objects.create(
            workspace_id=self.workspace,
            provider=self.referee,
            service=self.offering,
            location=self.location,
            created_at=now,
        )
        ProviderSchedule.objects.create(
            workspace_id=self.workspace,
            provider=self.referee,
            location=self.location,
            weekly_hours=self.schedule.weekly_hours,
            updated_at=now,
        )
        self.pitch1 = BookableResource.objects.create(
            workspace_id=self.workspace,
            location=self.location,
            name={"en": "Pitch 1", "ar": "ملعب 1"},
            code="pitch-1",
            resource_type="court",
            status="active",
            created_at=now,
            updated_at=now,
        )
        self.pitch2 = BookableResource.objects.create(
            workspace_id=self.workspace,
            location=self.location,
            name={"en": "Pitch 2", "ar": "ملعب 2"},
            code="pitch-2",
            resource_type="court",
            status="active",
            created_at=now,
            updated_at=now,
        )
        self.kit = BookableResource.objects.create(
            workspace_id=self.workspace,
            location=self.location,
            name={"en": "Match Kit A", "ar": "طقم مباراة أ"},
            code="kit-a",
            resource_type="equipment",
            status="active",
            created_at=now,
            updated_at=now,
        )

    def _bearer_post(self, secret, url, data, *, key=None):
        client = Client()
        headers = {"secure": True, "HTTP_AUTHORIZATION": f"Bearer {secret}"}
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        return client.post(url, data=data, content_type="application/json", **headers)

    def test_exit_check_concurrent_different_providers_same_resource(self):
        cred1 = self.make_credential(["appointments:write"], label="Coach API")
        cred2 = self.make_credential(["appointments:write"], label="Referee API")

        p1_payload = self.payload(
            provider_id=str(self.provider.pk),
            resource_ids=[str(self.pitch1.pk), str(self.kit.pk)],
        )
        p2_payload = self.payload(
            provider_id=str(self.referee.pk),
            resource_ids=[str(self.pitch2.pk), str(self.kit.pk)],
        )

        def run_attempt(args):
            secret, payload, key = args
            try:
                return self._bearer_post(secret, COLLECTION, payload, key=key).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(
                pool.map(
                    run_attempt,
                    [
                        (cred1, p1_payload, "exit-race-1"),
                        (cred2, p2_payload, "exit-race-2"),
                    ],
                )
            )

        self.assertEqual(statuses, [201, 409])
        self.assertEqual(Appointment.objects.filter(workspace_id=self.workspace).count(), 1)
        self.assertEqual(AppointmentResource.objects.filter(workspace_id=self.workspace).count(), 2)
        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace, type="appointment.created").count(),
            1,
        )
        self.assertEqual(
            AppointmentNotification.objects.filter(workspace_id=self.workspace).count(),
            1,
        )

    def test_exit_check_resource_deactivation_vs_reservation_race(self):
        res_cred = self.make_credential(["catalog:write"], label="Catalog Writer")
        appt_cred = self.make_credential(["appointments:write"], label="Appt Writer")

        def deactivate():
            try:
                return self._bearer_post(
                    res_cred,
                    f"/v1/resources/{self.pitch1.pk}/deactivate",
                    {},
                    key="deact-race",
                ).status_code
            finally:
                connections.close_all()

        def reserve():
            try:
                return self._bearer_post(
                    appt_cred,
                    COLLECTION,
                    self.payload(resource_ids=[str(self.pitch1.pk)]),
                    key="reserve-deact-race",
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_deact = pool.submit(deactivate)
            f_res = pool.submit(reserve)
            deact_status = f_deact.result()
            res_status = f_res.result()

        self.assertEqual(deact_status, 200)
        self.assertIn(res_status, (201, 404))
        self.assertEqual(
            Appointment.objects.filter(workspace_id=self.workspace).count(),
            1 if res_status == 201 else 0,
        )

    def test_exit_check_end_to_end_venue_workflow(self):
        api_cred = self.make_credential(
            ["appointments:read", "appointments:write"], label="Venue API"
        )
        secret = api_cred

        # 1. Book Pitch 1 + Match Kit A via dashboard session
        first = self.reserve(
            key="venue-wf-1",
            provider_id=str(self.provider.pk),
            resource_ids=[str(self.pitch1.pk), str(self.kit.pk)],
        )
        self.assertEqual(first.status_code, 201, first.content)
        appt_id = first.json()["id"]

        # 2. Competing Bearer API booking for free Referee + [Pitch 2, busy Match Kit A] -> 409
        competing = self._bearer_post(
            secret,
            COLLECTION,
            self.payload(
                provider_id=str(self.referee.pk),
                resource_ids=[str(self.pitch2.pk), str(self.kit.pk)],
            ),
            key="venue-wf-conflict",
        )
        self.assertEqual(competing.status_code, 409)
        self.assertEqual(competing.json()["code"], "booking_conflict")

        # 3. Referee + free Pitch 2 succeeds via Bearer API
        second = self._bearer_post(
            secret,
            COLLECTION,
            self.payload(
                provider_id=str(self.referee.pk),
                resource_ids=[str(self.pitch2.pk)],
            ),
            key="venue-wf-2",
        )
        self.assertEqual(second.status_code, 201, second.content)

        # 4. Reschedule Pitch 1 + Kit booking forward by 30m cleanly
        moved = self.manage(
            "post",
            f"{COLLECTION}/{appt_id}/reschedule",
            data={"starts_at": (self.start + timedelta(minutes=30)).isoformat()},
            key="venue-wf-resch",
        )
        self.assertEqual(moved.status_code, 200, moved.content)

        # 5. Cancel Pitch 1 + Kit booking -> releases Pitch 1 + Kit
        cancelled = self.client.post(
            f"{COLLECTION}/{appt_id}/cancel",
            data="",
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=str(self.workspace),
            HTTP_ORIGIN="http://localhost",
            HTTP_X_CSRFTOKEN=self.csrf,
            HTTP_IDEMPOTENCY_KEY="venue-wf-cancel",
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.content)

        # 6. Rebook Pitch 1 + Kit via Bearer API at the original slot
        rebooked = self._bearer_post(
            secret,
            COLLECTION,
            self.payload(
                provider_id=str(self.provider.pk),
                resource_ids=[str(self.pitch1.pk), str(self.kit.pk)],
            ),
            key="venue-wf-rebook",
        )
        self.assertEqual(rebooked.status_code, 201, rebooked.content)

        # 7. Verify PII-free outbox events match committed venue workflow
        event_types = list(
            Event.objects.filter(
                workspace_id=UUID(str(self.workspace)), type__startswith="appointment."
            )
            .order_by("occurred_at")
            .values_list("type", flat=True)
        )
        self.assertEqual(
            event_types,
            [
                "appointment.created",
                "appointment.created",
                "appointment.rescheduled",
                "appointment.cancelled",
                "appointment.created",
            ],
        )
