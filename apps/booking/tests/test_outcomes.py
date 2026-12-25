from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from apps.booking.models import Appointment
from apps.booking.tests.test_reservations import COLLECTION, ReservationFixture
from apps.catalog.tests.test_schedules import BROWSER
from apps.integrations.domain.webhooks import validate_event_types
from apps.integrations.models import Event, IdempotencyRecord

ORIGIN = "http://localhost"


class OutcomeFixture(ReservationFixture):
    def setUp(self):
        super().setUp()
        self.write_credential = self.make_credential(["appointments:write", "appointments:read"])
        self.read_credential = self.make_credential(["appointments:read"])

    def make_confirmed(self, *, starts_at=None, status="confirmed"):
        now = timezone.now()
        start = starts_at or self.start
        return Appointment.objects.create(
            workspace_id=self.workspace,
            service_id=self.offering.pk,
            provider_id=self.provider.pk,
            location_id=self.location.pk,
            customer_id=self.customer.pk,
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

    def make_client(self, token=None):
        client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        client.cookies["modora_session"] = token or self.token
        csrf = client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        return client, csrf

    def outcome_session(self, appointment_id, action, *, key=None, client=None, csrf=None):
        headers = {
            "HTTP_MODORA_WORKSPACE": str(self.workspace),
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self.csrf if csrf is None else csrf,
        }
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        return (client or self.client).post(
            f"{COLLECTION}/{appointment_id}/{action}",
            data="",
            content_type="application/json",
            **headers,
        )

    def outcome_bearer(self, appointment_id, action, secret, *, key=None):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {secret}"}
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        return Client(HTTP_HOST="localhost").post(
            f"{COLLECTION}/{appointment_id}/{action}",
            data="",
            content_type="application/json",
            **headers,
        )


@BROWSER
class AppointmentOutcomeApiTests(OutcomeFixture, TestCase):
    def test_check_in_complete_and_no_show_transitions_and_allowlist(self):
        self.assertEqual(
            validate_event_types(
                ["appointment.checked_in", "appointment.completed", "appointment.no_show"]
            ),
            ["appointment.checked_in", "appointment.completed", "appointment.no_show"],
        )
        appt = self.make_confirmed()
        key = f"outcome-{uuid4()}"
        checked = self.outcome_session(appt.pk, "check_in", key=key)
        self.assertEqual(checked.status_code, 200, checked.content)
        self.assertEqual(checked["ETag"], '"v2"')
        self.assertEqual(checked.json()["status"], "checked_in")
        self.assertEqual(
            Event.objects.get(type="appointment.checked_in").data["previous_status"],
            "confirmed",
        )

        replay = self.outcome_session(appt.pk, "check_in", key=key)
        self.assertEqual(replay.status_code, 200, replay.content)
        self.assertEqual(replay["Idempotent-Replayed"], "true")

        reused = self.outcome_session(appt.pk, "complete", key=key)
        self.assertEqual(reused.status_code, 409, reused.content)
        self.assertEqual(reused.json()["code"], "idempotency_key_reused")

        done = self.outcome_bearer(appt.pk, "complete", self.write_credential)
        self.assertEqual(done.status_code, 200, done.content)
        self.assertEqual(done.json()["status"], "completed")
        self.assertEqual(done.json()["version"], 3)

        no_show_appt = self.make_confirmed(starts_at=self.start + timedelta(hours=1))
        self.session.idle_expires_at = no_show_appt.starts_at + timedelta(hours=1)
        self.session.absolute_expires_at = no_show_appt.starts_at + timedelta(hours=1)
        self.session.save(update_fields=["idle_expires_at", "absolute_expires_at"])
        with patch(
            "apps.booking.application.outcomes.timezone.now",
            return_value=no_show_appt.starts_at - timedelta(microseconds=1),
        ):
            early = self.outcome_session(no_show_appt.pk, "no_show")
        self.assertEqual(early.status_code, 409, early.content)
        self.assertEqual(early.json()["code"], "invalid_state_transition")

        with patch(
            "apps.booking.application.outcomes.timezone.now",
            return_value=no_show_appt.starts_at,
        ):
            marked = self.outcome_session(no_show_appt.pk, "no_show")
        self.assertEqual(marked.status_code, 200, marked.content)
        self.assertEqual(marked.json()["status"], "no_show")

    def test_auth_entitlement_and_rollback(self):
        appt = self.make_confirmed()
        self.assertEqual(self.outcome_session(appt.pk, "check_in", csrf="").status_code, 403)
        self.assertEqual(
            self.outcome_bearer(appt.pk, "check_in", self.read_credential).status_code, 403
        )
        self.assertEqual(self.outcome_session(uuid4(), "check_in").status_code, 404)

        key = f"rollback-{uuid4()}"
        with (
            patch(
                "apps.integrations.application.events.Event.objects.create",
                side_effect=RuntimeError("boom"),
            ),
            self.assertRaisesMessage(RuntimeError, "boom"),
        ):
            self.outcome_session(appt.pk, "check_in", key=key)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CONFIRMED)
        self.assertEqual(appt.version, 1)
        self.assertFalse(IdempotencyRecord.objects.filter(operation="appointment.outcome").exists())


@BROWSER
class AppointmentOutcomeContentionTests(OutcomeFixture, TransactionTestCase):
    def test_concurrent_check_in_and_no_show_emit_one_event(self):
        appt = self.make_confirmed(starts_at=timezone.now() - timedelta(minutes=1))
        ready = Barrier(2, timeout=5)

        def run(action):
            try:
                client, csrf = self.make_client()
                ready.wait()
                response = self.outcome_session(appt.pk, action, client=client, csrf=csrf)
                return response.status_code, response.json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = sorted(executor.map(run, ("check_in", "no_show")))
        self.assertEqual([status for status, _ in results], [200, 409], results)
        self.assertEqual(results[1][1]["code"], "invalid_state_transition")
        self.assertEqual(
            Event.objects.filter(
                type__in=("appointment.checked_in", "appointment.no_show")
            ).count(),
            1,
        )
