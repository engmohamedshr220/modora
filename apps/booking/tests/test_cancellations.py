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
PUBLIC_PROFILE = "/v1/public/profiles/cancel-test"


class CancellationFixture(ReservationFixture):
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
            slug="cancel-test",
            display_name={"en": "Cancel test", "ar": "إلغاء موعد"},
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

    def private_cancel(self, appointment_id, *, key=None, client=None, csrf=None):
        headers = {
            "HTTP_MODORA_WORKSPACE": str(self.workspace),
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self.csrf if csrf is None else csrf,
        }
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        return (client or self.client).post(
            f"{COLLECTION}/{appointment_id}/cancel",
            data="",
            content_type="application/json",
            **headers,
        )

    def public_cancel(
        self,
        appointment_id,
        *,
        identity="guest",
        management_code=None,
        key=None,
        client=None,
        csrf=None,
    ):
        body = {"identity": identity}
        if identity == "guest":
            body["management_code"] = (
                self.management_code if management_code is None else management_code
            )
        return (client or self.public_client).post(
            f"{PUBLIC_PROFILE}/appointments/{appointment_id}/cancel",
            body,
            content_type="application/json",
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=self.public_csrf if csrf is None else csrf,
            HTTP_IDEMPOTENCY_KEY=key or str(uuid4()),
            REMOTE_ADDR="192.0.2.55",
        )


@BROWSER
class AppointmentCancellationApiTests(CancellationFixture, TestCase):
    def test_private_cancel_once_releases_slot_and_replays_safely(self):
        self.assertEqual(validate_event_types(["appointment.cancelled"]), ["appointment.cancelled"])
        appt = self.make_appointment(status="confirmed")
        key = f"cancel-{uuid4()}"
        response = self.private_cancel(appt.pk, key=key)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["ETag"], '"v2"')
        self.assertEqual(response.json()["status"], "cancelled")
        self.assertEqual(response.json()["version"], 2)
        event = Event.objects.get(type="appointment.cancelled")
        self.assertEqual(event.data["previous_status"], "confirmed")
        self.assertNotIn("guest_email", event.data)

        replay = self.private_cancel(appt.pk, key=key)
        self.assertEqual(replay.status_code, 200, replay.content)
        self.assertEqual(replay["Idempotent-Replayed"], "true")

        second = self.private_cancel(appt.pk, key=f"cancel-{uuid4()}")
        self.assertEqual(second.status_code, 409, second.content)
        self.assertEqual(second.json()["code"], "invalid_state_transition")
        self.assertEqual(Event.objects.filter(type="appointment.cancelled").count(), 1)

    def test_public_guest_and_account_cancel_proof_and_cutoff(self):
        guest_appt = self.make_appointment(guest=True)
        wrong = self.public_cancel(guest_appt.pk, management_code=token_hex(32))
        self.assertEqual(wrong.status_code, 404, wrong.content)
        ok = self.public_cancel(guest_appt.pk)
        self.assertEqual(ok.status_code, 200, ok.content)
        self.assertEqual(ok.json()["status"], "cancelled")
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
            "apps.booking.application.cancellations.timezone.now",
            return_value=acct_appt.starts_at - timedelta(minutes=60) + timedelta(microseconds=1),
        ):
            late = self.public_cancel(acct_appt.pk, identity="account", client=visitor, csrf=csrf)
        self.assertEqual(late.status_code, 409, late.content)
        self.assertEqual(late.json()["code"], "invalid_state_transition")

    def test_event_failure_rolls_back_cancellation(self):
        appt = self.make_appointment()
        key = f"rollback-{uuid4()}"
        with (
            patch(
                "apps.integrations.application.events.Event.objects.create",
                side_effect=RuntimeError("boom"),
            ),
            self.assertRaisesMessage(RuntimeError, "boom"),
        ):
            self.private_cancel(appt.pk, key=key)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CONFIRMED)
        self.assertEqual(appt.version, 1)
        self.assertFalse(IdempotencyRecord.objects.filter(operation="appointment.cancel").exists())


@BROWSER
class AppointmentCancellationContentionTests(CancellationFixture, TransactionTestCase):
    def test_concurrent_cancellations_emit_one_event(self):
        appt = self.make_appointment()
        ready = Barrier(2, timeout=5)

        def run(_):
            try:
                client, csrf = self.make_client(self.token)
                ready.wait()
                response = self.private_cancel(appt.pk, client=client, csrf=csrf)
                return response.status_code, response.json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = sorted(executor.map(run, (1, 2)))
        self.assertEqual([status for status, _ in results], [200, 409], results)
        self.assertEqual(results[1][1]["code"], "invalid_state_transition")
        self.assertEqual(Event.objects.filter(type="appointment.cancelled").count(), 1)
