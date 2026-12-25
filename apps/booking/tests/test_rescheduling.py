from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from secrets import token_hex
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from apps.booking.infrastructure.public_booking import guest_access_digest
from apps.booking.models import Appointment, BookingPolicy
from apps.booking.tests.test_reservations import COLLECTION, ReservationFixture
from apps.catalog.models import ProfessionalProfile
from apps.catalog.tests.test_schedules import BROWSER
from apps.customers.models import CustomerIdentityPolicy
from apps.integrations.domain.webhooks import validate_event_types
from apps.integrations.models import Event, IdempotencyRecord
from apps.workspaces.domain.entitlements import PROFESSIONAL_PROFILE, SERVICE_CATALOG
from apps.workspaces.models import WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account

ORIGIN = "http://localhost"
PUBLIC_PROFILE = "/v1/public/profiles/reschedule-test"


class RescheduleFixture(ReservationFixture):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.write_credential = self.make_credential(["appointments:write", "appointments:read"])
        WorkspaceEntitlement.objects.bulk_create(
            [
                WorkspaceEntitlement(
                    workspace_id=self.workspace,
                    module_code=module,
                    unit_limit=limit,
                    is_enabled=True,
                )
                for module, limit in ((PROFESSIONAL_PROFILE, None), (SERVICE_CATALOG, 25))
            ]
        )
        self.profile = ProfessionalProfile.objects.create(
            workspace_id=self.workspace,
            slug="reschedule-test",
            display_name={"en": "Reschedule test", "ar": "إعادة جدولة"},
            status="published",
            published_at=now,
            created_at=now,
            updated_at=now,
        )
        self.policy = BookingPolicy.objects.create(
            workspace_id=self.workspace,
            public_booking_enabled=True,
            approval_required=True,
            approval_timeout_minutes=45,
            public_change_cutoff_minutes=60,
            updated_at=now,
        )
        self.identity_policy = CustomerIdentityPolicy.objects.create(
            workspace_id=self.workspace,
            mode="reuse_existing",
            match_fields=["email", "phone"],
            allow_guest_booking=True,
            created_at=now,
            updated_at=now,
        )
        self.management_code = token_hex(32)
        self.public_client, self.public_csrf = self.make_client()

    def make_client(self, token=None):
        client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        if token is not None:
            client.cookies["modora_session"] = token
        return client, client.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def make_appointment(self, *, starts_at=None, status="confirmed", guest=False, account=None):
        now = timezone.now()
        start = starts_at or self.start
        deadline = min(start, now + timedelta(minutes=45)) if status == "requested" else None
        if guest:
            return Appointment.objects.create(
                workspace_id=self.workspace,
                service_id=self.offering.pk,
                provider_id=self.provider.pk,
                location_id=self.location.pk,
                customer_id=None,
                booked_by_account_id=None,
                guest_full_name="Guest Visitor",
                guest_email="guest@example.invalid",
                guest_access_digest=guest_access_digest(self.workspace, self.management_code),
                starts_at=start,
                ends_at=start + timedelta(minutes=30),
                occupied_start=start,
                occupied_end=start + timedelta(minutes=30),
                status=status,
                approval_expires_at=deadline,
                time_zone=self.location.time_zone,
                source=Appointment.Source.PUBLIC,
                created_at=now,
                updated_at=now,
            )
        return Appointment.objects.create(
            workspace_id=self.workspace,
            service_id=self.offering.pk,
            provider_id=self.provider.pk,
            location_id=self.location.pk,
            customer_id=self.customer.pk,
            booked_by_account_id=account.pk if account else None,
            starts_at=start,
            ends_at=start + timedelta(minutes=30),
            occupied_start=start,
            occupied_end=start + timedelta(minutes=30),
            status=status,
            approval_expires_at=deadline,
            time_zone=self.location.time_zone,
            source=Appointment.Source.PUBLIC if account else Appointment.Source.DASHBOARD,
            created_at=now,
            updated_at=now,
        )

    def private_reschedule(self, appointment_id, starts_at, *, key=None, client=None, csrf=None):
        headers = {
            "HTTP_MODORA_WORKSPACE": str(self.workspace),
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self.csrf if csrf is None else csrf,
        }
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        return (client or self.client).post(
            f"{COLLECTION}/{appointment_id}/reschedule",
            {"starts_at": starts_at.isoformat()},
            content_type="application/json",
            **headers,
        )

    def public_reschedule(
        self,
        appointment_id,
        starts_at,
        *,
        identity="guest",
        management_code=None,
        key=None,
        client=None,
        csrf=None,
    ):
        body = {"starts_at": starts_at.isoformat(), "identity": identity}
        if identity == "guest":
            body["management_code"] = (
                self.management_code if management_code is None else management_code
            )
        return (client or self.public_client).post(
            f"{PUBLIC_PROFILE}/appointments/{appointment_id}/reschedule",
            body,
            content_type="application/json",
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=self.public_csrf if csrf is None else csrf,
            HTTP_IDEMPOTENCY_KEY=key or str(uuid4()),
            REMOTE_ADDR="192.0.2.44",
        )


@BROWSER
class AppointmentRescheduleApiTests(RescheduleFixture, TestCase):
    def test_private_reschedule_self_overlap_deadline_and_event(self):
        self.assertEqual(
            validate_event_types(["appointment.rescheduled"]), ["appointment.rescheduled"]
        )
        appt = self.make_appointment(status="requested")
        target = self.start + timedelta(minutes=15)
        key = f"resched-{uuid4()}"
        response = self.private_reschedule(appt.pk, target, key=key)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["ETag"], '"v2"')
        body = response.json()
        self.assertEqual(body["starts_at"], target.isoformat().replace("+00:00", "Z"))
        self.assertEqual(body["version"], 2)
        event = Event.objects.get(type="appointment.rescheduled")
        self.assertEqual(
            event.data["previous_starts_at"], self.start.isoformat().replace("+00:00", "Z")
        )
        self.assertNotIn("guest_email", event.data)

        replay = self.private_reschedule(appt.pk, target, key=key)
        self.assertEqual(replay.status_code, 200, replay.content)
        self.assertEqual(replay["Idempotent-Replayed"], "true")

        same = self.private_reschedule(appt.pk, target)
        self.assertEqual(same.status_code, 400, same.content)

    def test_public_guest_and_account_reschedule_proof_and_cutoff(self):
        guest_appt = self.make_appointment(guest=True)
        target = self.start + timedelta(minutes=30)

        bad_proof = self.public_reschedule(guest_appt.pk, target, management_code=token_hex(32))
        self.assertEqual(bad_proof.status_code, 404, bad_proof.content)

        ok = self.public_reschedule(guest_appt.pk, target)
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertNotIn(self.management_code, ok.content.decode())

        account, token, session = make_account()
        visitor, csrf = self.make_client(token)
        acct_appt = self.make_appointment(
            starts_at=self.start + timedelta(hours=1), account=account
        )
        session.idle_expires_at = acct_appt.starts_at + timedelta(hours=1)
        session.absolute_expires_at = acct_appt.starts_at + timedelta(hours=1)
        session.save(update_fields=["idle_expires_at", "absolute_expires_at"])
        with patch(
            "apps.booking.application.rescheduling.timezone.now",
            return_value=acct_appt.starts_at - timedelta(minutes=60) + timedelta(microseconds=1),
        ):
            late = self.public_reschedule(
                acct_appt.pk,
                acct_appt.starts_at + timedelta(minutes=30),
                identity="account",
                client=visitor,
                csrf=csrf,
            )
        self.assertEqual(late.status_code, 409, late.content)
        self.assertEqual(late.json()["code"], "invalid_state_transition")

    def test_event_failure_rolls_back_reschedule(self):
        appt = self.make_appointment()
        target = self.start + timedelta(minutes=30)
        key = f"rollback-{uuid4()}"
        with (
            patch(
                "apps.integrations.application.events.Event.objects.create",
                side_effect=RuntimeError("boom"),
            ),
            self.assertRaisesMessage(RuntimeError, "boom"),
        ):
            self.private_reschedule(appt.pk, target, key=key)
        appt.refresh_from_db()
        self.assertEqual(appt.starts_at, self.start)
        self.assertEqual(appt.version, 1)
        self.assertFalse(
            IdempotencyRecord.objects.filter(operation="appointment.reschedule").exists()
        )


@BROWSER
class AppointmentRescheduleContentionTests(RescheduleFixture, TransactionTestCase):
    def test_reschedule_and_reservation_contend_without_losing_original_slot(self):
        appt = self.make_appointment()
        target = self.start + timedelta(minutes=30)
        ready = Barrier(2, timeout=5)

        def run(reschedule):
            try:
                client, csrf = self.make_client(self.token)
                ready.wait()
                if reschedule:
                    response = self.private_reschedule(appt.pk, target, client=client, csrf=csrf)
                else:
                    body = self.payload() | {"starts_at": target.isoformat()}
                    response = client.post(
                        COLLECTION,
                        body,
                        content_type="application/json",
                        HTTP_MODORA_WORKSPACE=str(self.workspace),
                        HTTP_ORIGIN=ORIGIN,
                        HTTP_X_CSRFTOKEN=csrf,
                        HTTP_IDEMPOTENCY_KEY=f"contention-{uuid4()}",
                    )
                return response.status_code, response.json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = sorted(executor.map(run, (True, False)))
        statuses = [status for status, _ in results]
        self.assertIn(409, statuses, results)
        self.assertTrue(statuses in ([200, 409], [201, 409]), results)
        appt.refresh_from_db()
        if statuses == [201, 409]:
            self.assertEqual(appt.starts_at, self.start)
            self.assertEqual(Event.objects.filter(type="appointment.rescheduled").count(), 0)
