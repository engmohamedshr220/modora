from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.db import connections
from django.test import Client, TestCase, TransactionTestCase
from django.utils import timezone

from apps.booking.application.authority import BookingAuthority
from apps.booking.models import Appointment, AppointmentBuffer
from apps.catalog.models import Location, ProviderAssignment, ProviderSchedule
from apps.catalog.tests.test_schedules import BROWSER, WeeklyScheduleFixture
from apps.customers.models import Customer
from apps.integrations.models import ApiCredential, Event, IdempotencyRecord
from apps.workspaces.tests.helpers import make_account, service

COLLECTION = "/v1/appointments"


class ReservationFixture(WeeklyScheduleFixture):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.zone = ZoneInfo(self.location.time_zone)
        today = now.astimezone(self.zone).date()
        self.day = today + timedelta(days=(-today.weekday()) % 7 or 7)
        self.start = datetime.combine(self.day, time(9, 30), self.zone).astimezone(UTC)
        self.schedule = ProviderSchedule.objects.create(
            workspace_id=self.workspace,
            provider=self.provider,
            location=self.location,
            weekly_hours=[{"weekday": 1, "start_minute": 540, "end_minute": 720}],
            updated_at=now,
        )
        self.customer = self.create_customer(self.workspace)

    def create_customer(self, workspace_id):
        now = timezone.now()
        return Customer.objects.create(
            workspace_id=workspace_id,
            full_name="Synthetic Customer",
            email="customer@example.invalid",
            created_at=now,
            updated_at=now,
        )

    def create_second_location(self):
        now = timezone.now()
        location = Location.objects.create(
            workspace_id=self.workspace,
            name={"en": "Other clinic"},
            kind="physical",
            time_zone=self.location.time_zone,
            created_at=now,
            updated_at=now,
        )
        ProviderAssignment.objects.create(
            workspace_id=self.workspace,
            provider=self.provider,
            service=self.offering,
            location=location,
            created_at=now,
        )
        ProviderSchedule.objects.create(
            workspace_id=self.workspace,
            provider=self.provider,
            location=location,
            weekly_hours=self.schedule.weekly_hours,
            updated_at=now,
        )
        return location

    def payload(self, **values):
        return {
            "service_id": str(self.offering.pk),
            "provider_id": str(self.provider.pk),
            "location_id": str(self.location.pk),
            "customer_id": str(self.customer.pk),
            "starts_at": self.start.isoformat(),
        } | values

    def reserve(self, key="reservation", **values):
        return self.manage("post", COLLECTION, data=self.payload(**values), key=key)

    def make_credential(self, scopes, label="Integration"):
        response = self.issue(label=label, scopes=list(scopes), key=f"cred-{uuid4()}")
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()["secret"]


@BROWSER
class ReservationApiTests(ReservationFixture, TestCase):
    def test_create_detail_and_canonical_replay_emit_one_private_event(self):
        response = self.reserve()
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response["ETag"], '"v1"')
        self.assertEqual(response["Cache-Control"], "no-store")
        body = response.json()
        self.assertEqual(response["Location"], f"{COLLECTION}/{body['id']}")
        self.assertEqual(
            body.keys(),
            {
                "id",
                "service_id",
                "provider_id",
                "location_id",
                "customer_id",
                "resource_ids",
                "starts_at",
                "ends_at",
                "time_zone",
                "status",
                "approval_expires_at",
                "source",
                "version",
                "created_at",
                "updated_at",
            },
        )
        self.assertEqual(body["time_zone"], self.location.time_zone)
        self.assertEqual(body["customer_id"], str(self.customer.pk))
        self.assertEqual(body["starts_at"], self.start.isoformat().replace("+00:00", "Z"))
        self.assertEqual(
            datetime.fromisoformat(body["ends_at"]) - datetime.fromisoformat(body["starts_at"]),
            timedelta(minutes=30),
        )
        self.assertEqual(body["status"], "confirmed")
        self.assertEqual(body["source"], "dashboard")
        self.assertNotIn("Idempotent-Replayed", response)

        # Replays still return the initial result when the current appointment has changed.
        Appointment.objects.update(status=Appointment.Status.CANCELLED, version=2)
        self.offering.is_active = False
        self.offering.save(update_fields=["is_active"])
        self.location.time_zone = "UTC"
        self.location.save(update_fields=["time_zone"])
        replay = self.reserve(starts_at=self.start.astimezone(self.zone).isoformat())
        self.assertEqual(replay.status_code, 201, replay.content)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(replay["ETag"], '"v1"')
        self.assertEqual(replay.json(), body)

        latest = self.manage("get", response["Location"])
        self.assertEqual(latest.status_code, 200, latest.content)
        self.assertEqual(latest["Cache-Control"], "no-store")
        self.assertEqual(latest["ETag"], '"v2"')
        self.assertEqual(latest.json(), body | {"status": "cancelled", "version": 2})
        changed = self.reserve(starts_at=(self.start + timedelta(minutes=15)).isoformat())
        self.assertEqual(changed.status_code, 409, changed.content)
        self.assertEqual(changed.json()["code"], "idempotency_key_reused")

        self.assertEqual(Appointment.objects.count(), 1)
        self.assertEqual(
            IdempotencyRecord.objects.filter(operation="appointment.reserve").count(), 1
        )
        event = Event.objects.get(type="appointment.created")
        self.assertEqual(event.workspace_id, self.workspace)
        self.assertEqual(
            event.data,
            {
                "object": "appointment",
                **{
                    key: body[key]
                    for key in (
                        "id",
                        "service_id",
                        "provider_id",
                        "location_id",
                        "resource_ids",
                        "starts_at",
                        "ends_at",
                        "status",
                        "version",
                    )
                },
            },
        )

    def test_cross_location_buffers_and_half_open_boundaries(self):
        other_location = self.create_second_location()
        AppointmentBuffer.objects.create(
            workspace_id=self.workspace,
            service=self.offering,
            buffer_before_minutes=15,
            buffer_after_minutes=15,
            updated_at=timezone.now(),
        )
        first = self.reserve()
        self.assertEqual(first.status_code, 201, first.content)
        blocked = self.reserve(
            "blocked",
            location_id=str(other_location.pk),
            starts_at=(self.start + timedelta(minutes=45)).isoformat(),
        )
        self.assertEqual(blocked.status_code, 409, blocked.content)
        self.assertEqual(blocked.json()["code"], "booking_conflict")
        self.assertNotIn(str(self.customer.pk), blocked.content.decode())
        self.assertEqual(
            IdempotencyRecord.objects.filter(operation="appointment.reserve").count(), 1
        )
        adjacent = self.reserve(
            "blocked",
            location_id=str(other_location.pk),
            starts_at=(self.start + timedelta(hours=1)).isoformat(),
        )
        self.assertEqual(adjacent.status_code, 201, adjacent.content)
        left, right = Appointment.objects.order_by("starts_at")
        self.assertEqual(left.occupied_end, right.occupied_start)
        self.assertEqual(Event.objects.filter(type="appointment.created").count(), 2)

    def test_earlier_occupied_start_and_changed_schedule(self):
        now = timezone.now()
        Appointment.objects.create(
            workspace_id=self.workspace,
            provider=self.provider,
            service=self.offering,
            location=self.location,
            status=Appointment.Status.CONFIRMED,
            starts_at=self.start - timedelta(hours=24),
            ends_at=self.start,
            occupied_start=self.start - timedelta(hours=48),
            occupied_end=self.start + timedelta(minutes=1),
            created_at=now,
            updated_at=now,
        )
        blocked = self.reserve()
        self.assertEqual(blocked.status_code, 409, blocked.content)
        self.assertEqual(blocked.json()["code"], "booking_conflict")
        self.schedule.weekly_hours = []
        self.schedule.save(update_fields=["weekly_hours"])
        closed = self.reserve(starts_at=(self.start + timedelta(minutes=30)).isoformat())
        self.assertEqual(closed.status_code, 409, closed.content)
        self.assertFalse(Event.objects.filter(type="appointment.created").exists())
        self.assertFalse(IdempotencyRecord.objects.filter(operation="appointment.reserve").exists())

    def test_failed_event_rolls_back_booking_and_key(self):
        with (
            patch(
                "apps.booking.application.reservations.record_event",
                side_effect=RuntimeError("event unavailable"),
            ),
            self.assertRaisesMessage(RuntimeError, "event unavailable"),
        ):
            self.reserve()
        self.assertFalse(Appointment.objects.exists())
        self.assertFalse(IdempotencyRecord.objects.filter(operation="appointment.reserve").exists())
        self.assertFalse(Event.objects.filter(type="appointment.created").exists())
        response = self.reserve()
        self.assertEqual(response.status_code, 201, response.content)

    def test_entitlement_and_tenant_boundaries(self):
        _, token, _ = make_account()
        workspace = service().create(token, "Other clinic", "en", "key", "local", None).body["id"]
        foreign = self.create_customer(workspace)
        self.assertEqual(self.reserve(customer_id=str(foreign.pk)).status_code, 404)
        self.assertEqual(self.reserve(customer_id=str(uuid4())).status_code, 404)
        self.assertEqual(self.reserve(location_id=str(uuid4())).status_code, 404)
        self.customer.is_active = False
        self.customer.save(update_fields=["is_active"])
        self.assertEqual(self.reserve().status_code, 404)
        self.customer.is_active = True
        self.customer.save(update_fields=["is_active"])
        response = self.reserve()
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(
            self.manage("get", response["Location"], workspace=workspace).status_code, 404
        )
        self.grant.is_enabled = False
        self.grant.save(update_fields=["is_enabled"])
        denied = self.reserve()
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "entitlement_required")
        self.assertEqual(self.manage("get", response["Location"]).status_code, 403)

    def test_booking_write_scope_and_read_scope_are_independent(self):
        reader = self.issue(scopes=["appointments:read"]).json()["secret"]
        writer = self.issue(scopes=["appointments:write"], key="writer").json()["secret"]
        client = Client(HTTP_HOST="localhost")
        read_headers = {"HTTP_AUTHORIZATION": "Bearer " + reader}
        write_headers = {"HTTP_AUTHORIZATION": "Bearer " + writer}
        for headers, expected in ((read_headers, 403), (write_headers, 201)):
            response = client.post(
                COLLECTION,
                self.payload(),
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY="reservation",
                secure=True,
                **headers,
            )
            self.assertEqual(response.status_code, expected, response.content)
        body = response.json()
        self.assertEqual(body["source"], "api")
        path = response["Location"]
        self.assertEqual(client.get(path, secure=True, **read_headers).json(), body)
        self.assertEqual(client.get(path, secure=True, **write_headers).status_code, 403)
        self.assertEqual(
            client.get(
                path, secure=True, HTTP_MODORA_WORKSPACE=str(self.workspace), **read_headers
            ).status_code,
            403,
        )

    def test_revocation_after_initial_authorization_denies_locked_replay(self):
        issued = self.issue(scopes=["appointments:write"]).json()
        client = Client(HTTP_HOST="localhost")
        headers = {
            "HTTP_AUTHORIZATION": "Bearer " + issued["secret"],
            "HTTP_IDEMPOTENCY_KEY": "reservation",
        }
        original = client.post(
            COLLECTION, self.payload(), content_type="application/json", secure=True, **headers
        )
        self.assertEqual(original.status_code, 201, original.content)
        authorize = BookingAuthority.authorize

        def revoke_after_initial_check(authority, actor, workspace_id, permission, **options):
            result = authorize(authority, actor, workspace_id, permission, **options)
            if not options.get("lock"):
                ApiCredential.objects.filter(pk=issued["id"], workspace_id=workspace_id).update(
                    revoked_at=timezone.now()
                )
            return result

        with patch.object(BookingAuthority, "authorize", new=revoke_after_initial_check):
            denied = client.post(
                COLLECTION, self.payload(), content_type="application/json", secure=True, **headers
            )
        self.assertEqual(denied.status_code, 401)
        self.assertNotIn("Idempotent-Replayed", denied)
        self.assertEqual(Appointment.objects.count(), 1)
        self.assertEqual(Event.objects.filter(type="appointment.created").count(), 1)
        receipt = IdempotencyRecord.objects.get(operation="appointment.reserve")
        self.assertEqual(receipt.response_body, original.json())

    def test_rejects_invalid_transport_and_local_instant(self):
        self.assertEqual(self.manage("post", COLLECTION, data=self.payload()).status_code, 400)
        self.assertEqual(self.reserve(key="not valid").status_code, 400)
        self.assertEqual(
            self.manage(
                "post", COLLECTION, key="missing-csrf", data=self.payload(), HTTP_X_CSRFTOKEN=""
            ).status_code,
            403,
        )
        self.assertEqual(
            self.manage(
                "post", COLLECTION + "?extra=1", key="query", data=self.payload()
            ).status_code,
            400,
        )
        for invalid in (
            self.start.replace(tzinfo=None).isoformat(),
            (self.start + timedelta(minutes=1)).isoformat(),
            (self.start + timedelta(seconds=1)).isoformat(),
            self.start.isoformat(timespec="seconds").replace("+00:00", ".0000001Z"),
            "0001-01-01T00:00:00+23:00",
            "2030-01-01T09:00:00+00:60",
            (timezone.now() - timedelta(days=1)).isoformat(),
        ):
            with self.subTest(invalid=invalid):
                response = self.reserve(starts_at=invalid)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(response.json()["errors"][0]["field"], "starts_at")
        self.assertFalse(Appointment.objects.exists())
        missing = f"{COLLECTION}/{uuid4()}"
        self.assertEqual(self.manage("get", missing).status_code, 404)
        self.assertEqual(self.manage("get", missing + "?extra=1").status_code, 400)
        response = self.client.generic(
            "GET",
            missing,
            data="{}",
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=str(self.workspace),
        )
        self.assertEqual(response.status_code, 400)


@BROWSER
class ReservationRaceTests(ReservationFixture, TransactionTestCase):
    def test_browser_and_credential_cannot_both_commit_overlapping_slots(self):
        credential = self.issue(scopes=["appointments:write"]).json()["secret"]
        other = self.create_second_location()
        gate = Barrier(2, timeout=10)

        def reserve(browser):
            connections.close_all()
            try:
                client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
                if browser:
                    client.cookies["modora_session"] = self.token
                    csrf = client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
                    headers = {
                        "HTTP_MODORA_WORKSPACE": str(self.workspace),
                        "HTTP_ORIGIN": "http://localhost",
                        "HTTP_X_CSRFTOKEN": csrf,
                    }
                    payload = self.payload()
                else:
                    headers = {"HTTP_AUTHORIZATION": "Bearer " + credential}
                    payload = self.payload(
                        location_id=str(other.pk),
                        starts_at=(self.start + timedelta(minutes=15)).isoformat(),
                    )
                gate.wait()
                return client.post(
                    COLLECTION,
                    payload,
                    content_type="application/json",
                    HTTP_IDEMPOTENCY_KEY="same-key-different-actors",
                    secure=not browser,
                    **headers,
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            responses = list(workers.map(reserve, (True, False)))
        self.assertEqual(sorted(response.status_code for response in responses), [201, 409])
        loser = next(response for response in responses if response.status_code == 409)
        self.assertEqual(loser.json()["code"], "booking_conflict")
        self.assertEqual(Appointment.objects.count(), 1)
        self.assertEqual(Event.objects.filter(type="appointment.created").count(), 1)
        self.assertEqual(
            IdempotencyRecord.objects.filter(operation="appointment.reserve").count(), 1
        )
