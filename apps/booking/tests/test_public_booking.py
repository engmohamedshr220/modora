from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from secrets import token_hex
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from apps.booking.models import Appointment, BookingPolicy
from apps.booking.tests.test_reservations import COLLECTION, ReservationFixture
from apps.catalog.models import ProfessionalProfile
from apps.catalog.tests.test_schedules import BROWSER
from apps.customers.models import Customer, CustomerIdentityPolicy
from apps.integrations.models import Event, IdempotencyRecord
from apps.workspaces.domain.entitlements import PROFESSIONAL_PROFILE, SERVICE_CATALOG
from apps.workspaces.models import WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account

ORIGIN = "http://localhost"
PUBLIC_PROFILE = "/v1/public/profiles/booking-test"


class PublicBookingFixture(ReservationFixture):
    def setUp(self):
        super().setUp()
        now = timezone.now()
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
            slug="booking-test",
            display_name={"en": "Booking test", "ar": "موعد تجريبي"},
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
        self.key = str(uuid4())
        self.public_client, self.public_csrf = self.make_client()

    def make_client(self, token=None):
        client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        if token is not None:
            client.cookies["modora_session"] = token
        return client, client.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def public_payload(self, *, account=False, **changes):
        body = {k: v for k, v in self.payload().items() if k != "customer_id"} | {
            "identity": "account" if account else "guest",
            "full_name": "Synthetic Visitor",
        }
        if not account:
            body |= {"management_code": self.management_code, "email": "guest@example.invalid"}
        return body | changes

    def public_reserve(self, *, body=None, client=None, csrf=None, key=None, **headers):
        return (client or self.public_client).post(
            PUBLIC_PROFILE + "/appointments",
            body or self.public_payload(),
            content_type="application/json",
            **(
                {
                    "HTTP_ORIGIN": ORIGIN,
                    "HTTP_X_CSRFTOKEN": self.public_csrf if csrf is None else csrf,
                    "HTTP_IDEMPOTENCY_KEY": self.key if key is None else key,
                    "REMOTE_ADDR": "192.0.2.13",
                }
                | headers
            ),
        )

    def availability(self, **changes):
        query = {
            "service_id": str(self.offering.pk),
            "provider_id": str(self.provider.pk),
            "location_id": str(self.location.pk),
            "date": self.day.isoformat(),
        } | changes
        return self.public_client.get(
            PUBLIC_PROFILE + "/appointment_availability",
            query,
            REMOTE_ADDR="192.0.2.12",
        )

    def read_policy(self, path=PUBLIC_PROFILE, **headers):
        return self.public_client.get(
            path + "/appointment_booking", REMOTE_ADDR="192.0.2.12", **headers
        )


@BROWSER
class PublicBookingApiTests(PublicBookingFixture, TestCase):
    def test_guest_receipt_is_safe_and_pending_slot_expires_at_exact_deadline(self):
        self.assertEqual(
            self.read_policy().json(), {"allow_guest_booking": True, "approval_required": True}
        )
        starts_at = self.start.isoformat().replace("+00:00", "Z")
        slots = self.availability().json()["slots"]
        self.assertIn(starts_at, {item["starts_at"] for item in slots})

        response = self.public_reserve()
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response["Cache-Control"], "no-store")
        receipt = response.json()
        self.assertEqual(
            receipt.keys(),
            {
                "id",
                "service_id",
                "provider_id",
                "location_id",
                "starts_at",
                "ends_at",
                "time_zone",
                "status",
                "approval_expires_at",
                "version",
            },
        )
        self.assertEqual(receipt["status"], "requested")
        row = Appointment.objects.get(pk=receipt["id"])
        self.assertEqual(row.source, "public")
        self.assertIsNone(row.customer_id)
        self.assertIsNone(row.booked_by_account_id)
        self.assertEqual(row.guest_full_name, "Synthetic Visitor")
        self.assertEqual(row.guest_email, "guest@example.invalid")
        self.assertTrue(row.guest_access_digest)
        self.assertNotEqual(row.guest_access_digest, self.management_code)
        self.assertEqual(row.approval_expires_at - row.created_at, timedelta(minutes=45))
        self.assertEqual(Customer.objects.filter(workspace_id=self.workspace).count(), 1)
        record = IdempotencyRecord.objects.get(caller_type="public_guest")
        self.assertEqual(record.response_body, receipt)
        event = Event.objects.get(type="appointment.created")
        self.assertEqual(event.actor_type, "public")
        for value in (receipt, record.response_body, event.data):
            for private in (self.management_code, row.guest_email, row.guest_full_name):
                self.assertNotIn(private, str(value))

        replay = self.public_reserve()
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(replay.json(), receipt)
        changed = self.public_reserve(body=self.public_payload(full_name="Changed Guest"))
        self.assertEqual(changed.status_code, 409, changed.content)
        self.assertEqual(changed.json()["code"], "idempotency_key_reused")
        unproven = self.public_reserve(
            body=self.public_payload(management_code=token_hex(32)),
        )
        self.assertEqual(unproven.status_code, 409, unproven.content)
        self.assertNotIn("Idempotent-Replayed", unproven)
        self.assertEqual(unproven.json()["code"], "booking_conflict")
        self.assertEqual(Appointment.objects.count(), 1)
        self.assertEqual(Event.objects.filter(type="appointment.created").count(), 1)

        with patch(
            "apps.booking.application.public_booking.timezone.now",
            return_value=row.approval_expires_at - timedelta(microseconds=1),
        ):
            occupied = self.availability().json()["slots"]
        self.assertNotIn(starts_at, {item["starts_at"] for item in occupied})
        with patch(
            "apps.booking.application.public_booking.timezone.now",
            return_value=row.approval_expires_at,
        ):
            available = self.availability().json()["slots"]
        self.assertIn(starts_at, {item["starts_at"] for item in available})

    def test_verified_account_reuses_only_a_scoped_verified_email_contact(self):
        account, token, session = make_account()
        visitor, csrf = self.make_client(token)
        self.identity_policy.allow_guest_booking = False
        self.identity_policy.save(update_fields=["allow_guest_booking"])
        contact = self.customer
        contact.email = account.email
        contact.normalized_email = account.canonical_email
        contact.save(update_fields=["email", "normalized_email"])
        body = self.public_payload(account=True)
        self.assertEqual(self.public_reserve().status_code, 404)
        self.assertEqual(self.public_reserve(body=body).status_code, 401)
        self.assertEqual(self.public_reserve(body=body, client=visitor, csrf="").status_code, 403)
        self.assertEqual(
            self.public_reserve(
                body=body | {"email": account.email}, client=visitor, csrf=csrf
            ).status_code,
            400,
        )

        response = self.public_reserve(body=body, client=visitor, csrf=csrf)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertNotIn(account.email, response.content.decode())
        row = Appointment.objects.get(pk=response.json()["id"])
        self.assertEqual(row.booked_by_account_id, account.pk)
        self.assertEqual(row.customer_id, contact.pk)
        contact.refresh_from_db()
        self.assertEqual(contact.booking_account_id, account.pk)
        self.assertEqual(contact.full_name, "Synthetic Customer")
        self.assertEqual(Customer.objects.filter(workspace_id=self.workspace).count(), 1)
        session.delete()
        denied = self.public_reserve(body=body, client=visitor, csrf=csrf)
        self.assertEqual(denied.status_code, 401, denied.content)
        self.assertNotIn("Idempotent-Replayed", denied)

    def test_allow_distinct_ignores_email_matches_and_confirms_immediately(self):
        self.policy.approval_required = False
        self.policy.save(update_fields=["approval_required"])
        self.identity_policy.mode = "allow_distinct"
        self.identity_policy.save(update_fields=["mode"])
        account, token, _ = make_account()
        visitor, csrf = self.make_client(token)
        Customer.objects.filter(pk=self.customer.pk).update(
            email=account.email, normalized_email=account.canonical_email
        )
        response = self.public_reserve(
            body=self.public_payload(account=True), client=visitor, csrf=csrf
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["status"], "confirmed")
        self.assertIsNone(response.json()["approval_expires_at"])
        row = Appointment.objects.get(pk=response.json()["id"])
        self.assertNotEqual(row.customer_id, self.customer.pk)
        self.assertEqual(
            Customer.objects.filter(workspace_id=self.workspace, email=account.email).count(), 2
        )
        second = self.public_reserve(
            body=self.public_payload(
                account=True, starts_at=(self.start + timedelta(minutes=30)).isoformat()
            ),
            client=visitor,
            csrf=csrf,
            key=str(uuid4()),
        )
        self.assertEqual(second.status_code, 201, second.content)
        self.assertEqual(
            Appointment.objects.get(pk=second.json()["id"]).customer_id, row.customer_id
        )

    def test_ambiguous_or_inactive_contact_returns_neutral_conflict(self):
        account, token, _ = make_account()
        visitor, csrf = self.make_client(token)
        now = timezone.now()
        Customer.objects.filter(pk=self.customer.pk).update(
            email=account.email, normalized_email=account.canonical_email
        )
        duplicate = Customer.objects.create(
            workspace_id=self.workspace,
            email=account.email,
            normalized_email=account.canonical_email,
            full_name="Separate private contact",
            created_at=now,
            updated_at=now,
        )
        body = self.public_payload(account=True)

        def rejected():
            response = self.public_reserve(body=body, client=visitor, csrf=csrf)
            self.assertEqual(response.status_code, 409, response.content)
            self.assertEqual(response.json()["code"], "booking_identity_unavailable")
            self.assertNotIn(account.email, response.content.decode())
            self.assertNotIn(str(self.customer.pk), response.content.decode())
            self.assertNotIn("Separate private contact", response.content.decode())

        rejected()
        duplicate.delete()
        Customer.objects.filter(pk=self.customer.pk).update(is_active=False)
        rejected()
        self.assertFalse(Appointment.objects.exists())
        self.assertFalse(IdempotencyRecord.objects.filter(caller_type="public_account").exists())

    def test_visibility_entitlement_and_replay_follow_current_public_authority(self):
        self.assertEqual(self.read_policy("/v1/public/profiles/absent").status_code, 404)
        self.assertEqual(
            self.read_policy(HTTP_MODORA_WORKSPACE=str(self.workspace)).status_code, 403
        )
        self.assertEqual(self.read_policy(HTTP_AUTHORIZATION="Bearer sample").status_code, 403)
        self.assertEqual(self.availability(location_id=str(uuid4())).status_code, 404)
        self.location.is_public = False
        self.location.save(update_fields=["is_public"])
        self.assertEqual(self.availability().status_code, 404)
        self.assertEqual(self.public_reserve().status_code, 404)
        self.location.is_public = True
        self.location.save(update_fields=["is_public"])
        self.assertEqual(self.public_reserve().status_code, 201)
        self.grant.is_enabled = False
        self.grant.save(update_fields=["is_enabled"])
        self.assertEqual(self.read_policy().status_code, 404)
        self.assertEqual(self.public_reserve().status_code, 404)
        self.grant.is_enabled = True
        self.grant.save(update_fields=["is_enabled"])
        self.profile.status = "draft"
        self.profile.published_at = None
        self.profile.save(update_fields=["status", "published_at"])
        self.assertEqual(self.read_policy().status_code, 404)
        self.assertEqual(self.availability().status_code, 404)
        self.assertEqual(self.public_reserve().status_code, 404)
        self.assertEqual(Appointment.objects.count(), 1)

    def test_event_failure_rolls_back_public_reservation_and_new_customer(self):
        account, token, _ = make_account()
        visitor, csrf = self.make_client(token)
        body = self.public_payload(account=True)
        create_event = Event.objects.create

        def fail_after_customer(**fields):
            if fields["type"] == "appointment.created":
                raise RuntimeError("event failed")
            return create_event(**fields)

        with (
            patch(
                "apps.integrations.application.events.Event.objects.create",
                side_effect=fail_after_customer,
            ),
            self.assertRaisesMessage(RuntimeError, "event failed"),
        ):
            self.public_reserve(body=body, client=visitor, csrf=csrf)
        self.assertFalse(Appointment.objects.exists())
        self.assertFalse(Customer.objects.filter(booking_account=account).exists())
        self.assertFalse(IdempotencyRecord.objects.filter(caller_type="public_account").exists())
        self.assertFalse(Event.objects.filter(type="customer.created").exists())
        self.assertEqual(self.public_reserve(body=body, client=visitor, csrf=csrf).status_code, 201)

    @override_settings(
        PUBLIC_BOOKING_LIMITS={"read": (("source", 1, 60),), "write": (("source", 1, 60),)}
    )
    def test_shared_rate_limits_keep_reads_and_writes_independent(self):
        source = {"REMOTE_ADDR": "192.0.2.33"}
        path = PUBLIC_PROFILE + "/appointment_booking"
        self.assertEqual(self.public_client.get(path, **source).status_code, 200)
        second = Client(HTTP_HOST="localhost").get(path, **source)
        self.assertEqual(second.status_code, 429, second.content)
        self.assertIn("Retry-After", second)
        self.assertEqual(self.public_reserve(**source).status_code, 201)
        throttled = self.public_reserve(**source)
        self.assertEqual(throttled.status_code, 429, throttled.content)
        self.assertIn("Retry-After", throttled)


@BROWSER
class PublicBookingContentionTests(PublicBookingFixture, TransactionTestCase):
    def test_public_and_private_contend_for_one_buffered_slot(self):
        ready = Barrier(2, timeout=5)

        def create(public):
            try:
                if public:
                    client, proof = self.make_client()
                    ready.wait()
                    response = self.public_reserve(client=client, csrf=proof)
                else:
                    client, proof = self.make_client(self.token)
                    ready.wait()
                    response = client.post(
                        COLLECTION,
                        self.payload(),
                        content_type="application/json",
                        HTTP_MODORA_WORKSPACE=str(self.workspace),
                        HTTP_ORIGIN=ORIGIN,
                        HTTP_X_CSRFTOKEN=proof,
                        HTTP_IDEMPOTENCY_KEY="private-contention",
                    )
                return response.status_code, response.json()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = sorted(executor.map(create, (True, False)))
        self.assertEqual([status for status, _ in results], [201, 409], results)
        self.assertEqual(results[1][1]["code"], "booking_conflict")
        row = Appointment.objects.get(workspace_id=self.workspace)
        self.assertEqual(str(row.pk), results[0][1]["id"])
        self.assertEqual(Event.objects.filter(type="appointment.created").count(), 1)
