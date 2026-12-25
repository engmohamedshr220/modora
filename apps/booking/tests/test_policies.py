from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.db import connections
from django.test import Client, SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone

from apps.booking.domain.policies import (
    POLICY_DEFAULTS,
    approval_deadline,
    buffered_bounds,
    public_change_allowed,
    validate_buffer_override,
    validate_policy,
)
from apps.booking.models import AppointmentBuffer, BookingPolicy
from apps.catalog.models import Service
from apps.catalog.tests.test_schedules import BROWSER, WeeklyScheduleFixture
from apps.integrations.models import Event
from apps.workspaces.models import Membership
from apps.workspaces.tests.helpers import make_account, service

POLICY = "/v1/booking_policy"


class BookingPolicyRulesTests(SimpleTestCase):
    def test_duration_across_clock_change_and_inclusive_cutoff(self):
        berlin = ZoneInfo("Europe/Berlin")
        start = datetime(2026, 10, 25, 2, 30, tzinfo=berlin, fold=0)
        end = start.replace(fold=1)
        low, high = buffered_bounds(start, end, 15, 30)
        self.assertEqual(high - low, timedelta(minutes=105))
        earlier = start.astimezone(UTC) - timedelta(minutes=5)
        self.assertEqual(approval_deadline(earlier, start, 2), earlier + timedelta(minutes=2))
        self.assertEqual(approval_deadline(earlier, start, 10), start.astimezone(UTC))
        self.assertEqual(approval_deadline(earlier, start, None), start.astimezone(UTC))
        self.assertTrue(public_change_allowed(earlier, start, 5))
        self.assertFalse(public_change_allowed(earlier + timedelta(seconds=1), start, 5))
        self.assertFalse(public_change_allowed(earlier, start, None))
        self.assertFalse(public_change_allowed(start, start, 0))

    def test_policy_and_override_boundaries(self):
        for values in (
            {"buffer_before_minutes": True},
            {"buffer_after_minutes": 1441},
            {"public_booking_enabled": True, "public_change_cutoff_minutes": 0},
            {"public_booking_enabled": True, "approval_timeout_minutes": 1},
            {"public_change_cutoff_minutes": -1},
            {"approval_timeout_minutes": 0},
            {"approval_timeout_minutes": 10081},
            {"approval_required": 1},
            {"extra": 0},
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                validate_policy({**POLICY_DEFAULTS, **values})
        validate_policy(
            {
                **POLICY_DEFAULTS,
                "approval_required": False,
                "public_booking_enabled": True,
                "public_change_cutoff_minutes": 0,
            }
        )
        validate_policy(
            {
                **POLICY_DEFAULTS,
                "buffer_before_minutes": 1440,
                "public_booking_enabled": True,
                "approval_timeout_minutes": 10080,
                "public_change_cutoff_minutes": 10080,
            }
        )
        with self.assertRaises(ValueError):
            validate_buffer_override({"buffer_before_minutes": None, "buffer_after_minutes": 0})


@BROWSER
class BookingPolicyApiTests(WeeklyScheduleFixture, TestCase):
    def save(self, path, payload, version=0):
        return self.manage("patch", path, data=payload, HTTP_IF_MATCH=f'"v{version}"')

    def test_defaults_override_inheritance_stale_and_events(self):
        path = f"/v1/appointment_buffers/{self.offering.id}"
        start = self.manage("get", POLICY)
        self.assertEqual(start.json(), {**POLICY_DEFAULTS, "version": 0})
        self.assertEqual(start["ETag"], '"v0"')
        self.assertEqual(self.save(POLICY, POLICY_DEFAULTS)["ETag"], '"v0"')
        self.assertFalse(BookingPolicy.objects.exists())
        self.assertEqual(self.manage("patch", POLICY, data=POLICY_DEFAULTS).status_code, 428)
        self.assertEqual(
            self.manage("patch", POLICY, data=POLICY_DEFAULTS, HTTP_IF_MATCH="*").status_code, 400
        )
        self.assertEqual(
            self.save(POLICY, {**POLICY_DEFAULTS, "public_booking_enabled": True}).status_code, 400
        )
        values = {**POLICY_DEFAULTS, "buffer_after_minutes": 35}
        self.assertEqual(self.save(POLICY, values)["ETag"], '"v1"')
        self.assertEqual(self.save(POLICY, POLICY_DEFAULTS).status_code, 412)
        self.assertEqual(self.manage("get", path).json()["effective_buffer_after_minutes"], 35)
        override = {"buffer_before_minutes": 10, "buffer_after_minutes": 0}
        self.assertEqual(self.save(path, override).json()["effective_buffer_after_minutes"], 0)
        self.assertEqual(self.save(path, override, 1)["ETag"], '"v1"')
        self.assertEqual(
            self.save(path, dict.fromkeys(override), 1).json()["effective_buffer_after_minutes"], 35
        )
        self.assertEqual(AppointmentBuffer.objects.get().version, 2)
        self.assertEqual(Event.objects.filter(type="booking_policy.updated").count(), 1)
        event = (
            Event.objects.filter(type="appointment_buffer.updated").order_by("-occurred_at").first()
        )
        self.assertEqual(
            event.data,
            {
                "object": "appointment_buffer",
                "id": str(AppointmentBuffer.objects.get().pk),
                "version": 2,
                "service_id": str(self.offering.id),
                "updated_at": event.occurred_at.isoformat().replace("+00:00", "Z"),
            },
        )

    def test_rollback(self):
        with (
            patch(
                "apps.booking.application.policies.record_event",
                side_effect=RuntimeError("event failed"),
            ),
            self.assertRaisesMessage(RuntimeError, "event failed"),
        ):
            self.save(POLICY, {**POLICY_DEFAULTS, "buffer_before_minutes": 3})
        self.assertFalse(BookingPolicy.objects.exists())

    def test_scoped_and_eligible_services(self):
        path = f"/v1/appointment_buffers/{self.offering.id}"
        self.offering.booking_model = "capacity"
        self.offering.save()
        self.assertEqual(self.manage("get", path).status_code, 404)
        self.offering.booking_model, self.offering.is_active = "appointment", False
        self.offering.save()
        self.assertEqual(
            self.save(path, dict(buffer_before_minutes=0, buffer_after_minutes=1)).status_code, 404
        )
        self.assertEqual(self.manage("get", f"/v1/appointment_buffers/{uuid4()}").status_code, 404)
        outsider, token, _ = make_account()
        other = service().create(token, "Other", "en", "key", "local", None).body["id"]
        now = timezone.now()
        foreign_service = Service.objects.create(
            workspace_id=other,
            name={"en": "Foreign appointment"},
            duration_minutes=30,
            currency="EGP",
            created_at=now,
            updated_at=now,
        )
        foreign_path = f"/v1/appointment_buffers/{foreign_service.pk}"
        self.assertEqual(self.manage("get", foreign_path).status_code, 404)
        self.assertEqual(
            self.save(
                foreign_path, dict(buffer_before_minutes=3, buffer_after_minutes=0)
            ).status_code,
            404,
        )
        self.assertFalse(AppointmentBuffer.objects.exists())
        self.grant.is_enabled = False
        self.grant.save()
        self.assertEqual(self.save(POLICY, POLICY_DEFAULTS).json()["code"], "entitlement_required")
        self.assertEqual(self.manage("get", POLICY, workspace=other).status_code, 404)
        Membership.objects.create(
            workspace_id=self.workspace, user=outsider, role="staff", status="active"
        )
        self.client.cookies["modora_session"] = token
        self.assertEqual(self.manage("get", POLICY).status_code, 404)

    def test_credential_scopes_and_csrf(self):
        self.assertEqual(
            self.manage("patch", POLICY, data=POLICY_DEFAULTS, HTTP_X_CSRFTOKEN="").status_code, 403
        )
        reader = self.issue(scopes=["booking_policy:read"]).json()
        external = Client(HTTP_HOST="localhost")
        auth = {"HTTP_AUTHORIZATION": "Bearer " + reader["secret"], "secure": True}
        self.assertEqual(external.get(POLICY, **auth).status_code, 200)

        def update(headers):
            return external.patch(
                POLICY,
                data={**POLICY_DEFAULTS, "buffer_after_minutes": 15},
                content_type="application/json",
                HTTP_IF_MATCH='"v0"',
                **headers,
            )

        self.assertEqual(update(auth).status_code, 403)
        writer = self.issue(scopes=["booking_policy:write"], key="write").json()
        auth["HTTP_AUTHORIZATION"] = "Bearer " + writer["secret"]
        self.assertEqual(update(auth).status_code, 200)
        self.assertEqual(external.get(POLICY, **auth).status_code, 403)
        self.assertEqual(
            external.get(POLICY, HTTP_MODORA_WORKSPACE=str(self.workspace), **auth).status_code, 403
        )


@BROWSER
class BookingPolicyRaceTests(WeeklyScheduleFixture, TransactionTestCase):
    def test_two_first_writes_cannot_both_replace_virtual_version(self):
        credential = self.issue(scopes=["booking_policy:write"]).json()
        gate = Barrier(2, timeout=10)

        def update(minutes):
            connections.close_all()
            try:
                client = Client(HTTP_HOST="localhost")
                gate.wait()
                return client.patch(
                    POLICY,
                    data={**POLICY_DEFAULTS, "buffer_before_minutes": minutes},
                    content_type="application/json",
                    secure=True,
                    HTTP_AUTHORIZATION="Bearer " + credential["secret"],
                    HTTP_IF_MATCH='"v0"',
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertEqual(sorted(workers.map(update, (5, 10))), [200, 412])
        self.assertEqual(BookingPolicy.objects.get().version, 1)
        self.assertEqual(Event.objects.filter(type="booking_policy.updated").count(), 1)
