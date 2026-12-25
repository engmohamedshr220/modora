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
from apps.workspaces.tests.helpers import make_account
from apps.workspaces.tests.helpers import service as workspace_service

ORIGIN = "http://localhost"


class DecisionFixture(ReservationFixture):
    def setUp(self):
        super().setUp()
        self.write_credential = self.make_credential(["appointments:write", "appointments:read"])
        self.read_credential = self.make_credential(["appointments:read"])

    def make_requested(self, *, workspace_id=None, starts_at=None, timeout_minutes=45):
        now = timezone.now()
        start = starts_at or self.start
        deadline = min(start, now + timedelta(minutes=timeout_minutes))
        return Appointment.objects.create(
            workspace_id=workspace_id or self.workspace,
            service_id=self.offering.pk,
            provider_id=self.provider.pk,
            location_id=self.location.pk,
            customer_id=self.customer.pk,
            booked_by_account_id=self.owner.pk,
            starts_at=start,
            ends_at=start + timedelta(minutes=30),
            occupied_start=start - timedelta(minutes=10),
            occupied_end=start + timedelta(minutes=45),
            status=Appointment.Status.REQUESTED,
            approval_expires_at=deadline,
            time_zone=self.location.time_zone,
            source=Appointment.Source.PUBLIC,
            created_at=now,
            updated_at=now,
        )

    def session_client(self, token=None):
        client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        client.cookies["modora_session"] = token or self.token
        csrf = client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        return client, csrf

    def decide_session(self, appointment_id, decision, *, key=None, client=None, csrf=None):
        headers = {
            "HTTP_MODORA_WORKSPACE": str(self.workspace),
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self.csrf if csrf is None else csrf,
        }
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        return (client or self.client).post(
            f"{COLLECTION}/{appointment_id}/{decision}",
            data="",
            content_type="application/json",
            **headers,
        )

    def decide_bearer(self, appointment_id, decision, secret, *, key=None):
        headers = {"HTTP_AUTHORIZATION": f"Bearer {secret}"}
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        return Client(HTTP_HOST="localhost").post(
            f"{COLLECTION}/{appointment_id}/{decision}",
            data="",
            content_type="application/json",
            **headers,
        )


@BROWSER
class AppointmentDecisionApiTests(DecisionFixture, TestCase):
    def test_list_appointments_paginates_filters_and_isolates_tenants(self):
        first = self.make_requested()
        second = self.make_requested(starts_at=self.start + timedelta(hours=1))
        second.status = Appointment.Status.CONFIRMED
        second.save(update_fields=["status"])

        other_account, other_token, _ = make_account()
        other_ws = (
            workspace_service()
            .create(other_token, "Other WS", "en", str(uuid4()), "local", None)
            .body["id"]
        )
        other_appt = self.make_requested(workspace_id=other_ws)

        response = self.client.get(
            f"{COLLECTION}?limit=1&status=requested",
            HTTP_MODORA_WORKSPACE=str(self.workspace),
        )
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual([item["id"] for item in body["results"]], [str(first.pk)])
        self.assertIn("approval_expires_at", body["results"][0])
        self.assertNotIn(str(other_appt.pk), response.content.decode())

        bearer = Client(HTTP_HOST="localhost").get(
            COLLECTION,
            HTTP_AUTHORIZATION=f"Bearer {self.read_credential}",
        )
        self.assertEqual(bearer.status_code, 200, bearer.content)
        self.assertEqual(len(bearer.json()["results"]), 2)

        bad_filter = self.client.get(
            f"{COLLECTION}?status=invalid",
            HTTP_MODORA_WORKSPACE=str(self.workspace),
        )
        self.assertEqual(bad_filter.status_code, 400)

    def test_confirm_and_decline_happy_paths_and_webhook_allowlist(self):
        self.assertEqual(
            validate_event_types(["appointment.confirmed", "appointment.declined"]),
            ["appointment.confirmed", "appointment.declined"],
        )
        req_one = self.make_requested()
        confirmed = self.decide_session(req_one.pk, "confirm")
        self.assertEqual(confirmed.status_code, 200, confirmed.content)
        self.assertEqual(confirmed["ETag"], '"v2"')
        self.assertEqual(confirmed.json()["status"], "confirmed")
        self.assertEqual(confirmed.json()["version"], 2)
        event_c = Event.objects.get(type="appointment.confirmed")
        self.assertEqual(event_c.data["previous_status"], "requested")
        self.assertEqual(event_c.data["status"], "confirmed")
        self.assertNotIn("guest_email", event_c.data)
        self.assertNotIn("guest_full_name", event_c.data)

        req_two = self.make_requested(starts_at=self.start + timedelta(hours=1))
        declined = self.decide_bearer(req_two.pk, "decline", self.write_credential)
        self.assertEqual(declined.status_code, 200, declined.content)
        self.assertEqual(declined["ETag"], '"v2"')
        self.assertEqual(declined.json()["status"], "declined")
        self.assertEqual(declined.json()["version"], 2)
        self.assertTrue(Event.objects.filter(type="appointment.declined").exists())

    def test_exact_expiry_boundary_and_invalid_prior_states(self):
        req = self.make_requested()
        self.session.idle_expires_at = req.approval_expires_at + timedelta(hours=1)
        self.session.absolute_expires_at = req.approval_expires_at + timedelta(hours=1)
        self.session.save(update_fields=["idle_expires_at", "absolute_expires_at"])
        with patch(
            "apps.booking.application.decisions.timezone.now",
            return_value=req.approval_expires_at,
        ):
            expired = self.decide_session(req.pk, "confirm")
        self.assertEqual(expired.status_code, 409, expired.content)
        self.assertEqual(expired.json()["code"], "invalid_state_transition")
        self.assertFalse(Event.objects.filter(type="appointment.confirmed").exists())

        with patch(
            "apps.booking.application.decisions.timezone.now",
            return_value=req.approval_expires_at - timedelta(microseconds=1),
        ):
            ok = self.decide_session(req.pk, "confirm")
        self.assertEqual(ok.status_code, 200, ok.content)

        again = self.decide_session(req.pk, "decline")
        self.assertEqual(again.status_code, 409, again.content)
        self.assertEqual(again.json()["code"], "invalid_state_transition")

    def test_auth_entitlement_and_idempotency_rules(self):
        req = self.make_requested()
        self.assertEqual(self.decide_session(req.pk, "confirm", csrf="").status_code, 403)
        self.assertEqual(
            self.decide_bearer(req.pk, "confirm", self.read_credential).status_code, 403
        )
        self.assertEqual(self.decide_session(uuid4(), "confirm").status_code, 404)

        key = f"decide-{uuid4()}"
        first = self.decide_session(req.pk, "confirm", key=key)
        self.assertEqual(first.status_code, 200, first.content)
        replay = self.decide_session(req.pk, "confirm", key=key)
        self.assertEqual(replay.status_code, 200, replay.content)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(replay.json(), first.json())
        self.assertEqual(Event.objects.filter(type="appointment.confirmed").count(), 1)

        reused = self.decide_session(req.pk, "decline", key=key)
        self.assertEqual(reused.status_code, 409, reused.content)
        self.assertEqual(reused.json()["code"], "idempotency_key_reused")

        self.grant.is_enabled = False
        self.grant.save(update_fields=["is_enabled"])
        self.assertEqual(self.decide_session(req.pk, "confirm").status_code, 403)

    def test_event_failure_rolls_back_transition_and_idempotency(self):
        req = self.make_requested()
        key = f"rollback-{uuid4()}"
        with (
            patch(
                "apps.integrations.application.events.Event.objects.create",
                side_effect=RuntimeError("boom"),
            ),
            self.assertRaisesMessage(RuntimeError, "boom"),
        ):
            self.decide_session(req.pk, "confirm", key=key)
        req.refresh_from_db()
        self.assertEqual(req.status, Appointment.Status.REQUESTED)
        self.assertEqual(req.version, 1)
        self.assertFalse(
            IdempotencyRecord.objects.filter(operation="appointment.decision").exists()
        )


@BROWSER
class AppointmentDecisionContentionTests(DecisionFixture, TransactionTestCase):
    def test_concurrent_confirm_and_decline_yield_one_transition(self):
        req = self.make_requested()
        ready = Barrier(2, timeout=5)

        def run(decision):
            try:
                if decision == "confirm":
                    client, csrf = self.session_client()
                    ready.wait()
                    response = self.decide_session(req.pk, decision, client=client, csrf=csrf)
                else:
                    ready.wait()
                    response = self.decide_bearer(req.pk, decision, self.write_credential)
                return response.status_code, response.json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = sorted(executor.map(run, ("confirm", "decline")))
        self.assertEqual([status for status, _ in results], [200, 409], results)
        self.assertEqual(results[1][1]["code"], "invalid_state_transition")
        req.refresh_from_db()
        self.assertEqual(req.version, 2)
        self.assertIn(req.status, (Appointment.Status.CONFIRMED, Appointment.Status.DECLINED))
        self.assertEqual(
            Event.objects.filter(
                type__in=("appointment.confirmed", "appointment.declined")
            ).count(),
            1,
        )
