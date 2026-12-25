from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import connections
from django.test import Client, SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from apps.catalog.domain.schedules import normalize_weekly_hours
from apps.catalog.models import Location, Provider, ProviderAssignment, ProviderSchedule, Service
from apps.integrations.models import ApiCredential, Event
from apps.integrations.tests.helpers import CredentialFixture
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING
from apps.workspaces.models import Membership, WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account, service

INTERVAL = {"weekday": 1, "start_minute": 540, "end_minute": 720}
SECOND = {"weekday": 1, "start_minute": 720, "end_minute": 1440}
BROWSER = override_settings(
    ALLOWED_HOSTS=["localhost"],
    REGISTRATION_ORIGIN="http://localhost",
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    CATALOG_PROVIDER_RATE_NAMESPACE="modora:test:weekly-hours",
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)


class WeeklyHoursPolicyTests(SimpleTestCase):
    def test_validates_and_sorts(self):
        self.assertEqual(
            normalize_weekly_hours({"weekly_hours": [SECOND, INTERVAL]}), [INTERVAL, SECOND]
        )
        for payload in (
            {},
            {"weekly_hours": [], "unexpected": 1},
            {"weekly_hours": [INTERVAL, INTERVAL]},
            {"weekly_hours": [{**INTERVAL, "start_minute": True}]},
            {"weekly_hours": [{**INTERVAL, "start_minute": -1}]},
            {"weekly_hours": [{**INTERVAL, "weekday": 0}]},
            {"weekly_hours": [{**INTERVAL, "end_minute": 1441}]},
            {"weekly_hours": [{**INTERVAL, "end_minute": 540}]},
            {"weekly_hours": [{**INTERVAL, "extra": None}]},
            {
                "weekly_hours": [
                    {"weekday": 7, "start_minute": n, "end_minute": n + 1} for n in range(9)
                ]
            },
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                normalize_weekly_hours(payload)


class WeeklyScheduleFixture(CredentialFixture):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.grant = WorkspaceEntitlement.objects.create(
            workspace_id=self.workspace, module_code=APPOINTMENT_BOOKING, is_enabled=True
        )
        common = dict(workspace_id=self.workspace, created_at=now, updated_at=now)
        self.provider = Provider.objects.create(display_name={"en": "P"}, **common)
        self.location = Location.objects.create(
            name={"en": "L"}, kind="physical", time_zone="Africa/Cairo", **common
        )
        self.offering = Service.objects.create(
            name={"en": "S"}, duration_minutes=30, currency="EGP", **common
        )
        self.assignment = ProviderAssignment.objects.create(
            workspace_id=self.workspace,
            provider=self.provider,
            location=self.location,
            service=self.offering,
            created_at=now,
        )
        self.path = f"/v1/schedules/{self.provider.pk}/{self.location.pk}"

    def save_hours(self, hours, etag='"v0"'):
        return self.manage("patch", self.path, data={"weekly_hours": hours}, HTTP_IF_MATCH=etag)


@BROWSER
class ScheduleApiTests(WeeklyScheduleFixture, TestCase):
    def test_round_trip_versions_and_atomic_event(self):
        response = self.manage("get", self.path)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response["ETag"], '"v0"')
        self.assertEqual(
            response.json(),
            {
                "provider_id": str(self.provider.pk),
                "location_id": str(self.location.pk),
                "time_zone": "Africa/Cairo",
                "version": 0,
                "weekly_hours": [],
            },
        )
        self.assertEqual(self.save_hours([])["ETag"], '"v0"')
        self.assertFalse(ProviderSchedule.objects.exists())
        self.assertEqual(
            self.manage("patch", self.path, data={"weekly_hours": []}).status_code, 428
        )
        self.assertEqual(self.save_hours([], "*").status_code, 400)
        self.assertEqual(
            self.save_hours([SECOND, INTERVAL]).json()["weekly_hours"], [INTERVAL, SECOND]
        )
        self.assertEqual(self.save_hours([]).status_code, 412)
        self.assertEqual(self.save_hours([INTERVAL, INTERVAL], '"v1"').status_code, 400)
        self.assertEqual(self.save_hours([INTERVAL, SECOND], '"v1"')["ETag"], '"v1"')
        events = Event.objects.filter(workspace_id=self.workspace, type="schedule.updated")
        self.assertEqual(events.count(), 1)
        self.assertEqual(events.get().data["id"], str(ProviderSchedule.objects.get().pk))
        self.assertEqual(self.save_hours([], '"v1"')["ETag"], '"v2"')
        self.assertEqual(events.count(), 2)

    def test_event_failure_does_not_leave_a_schedule(self):
        with (
            patch(
                "apps.catalog.application.schedules.record_event",
                side_effect=RuntimeError("event failed"),
            ),
            self.assertRaisesMessage(RuntimeError, "event failed"),
        ):
            self.save_hours([INTERVAL])
        self.assertFalse(ProviderSchedule.objects.exists())

    def test_access_requires_eligible_pair_entitlement_and_owner(self):
        self.grant.is_enabled = False
        self.grant.save()
        self.assertEqual(self.manage("get", self.path).json()["code"], "entitlement_required")
        _, other_token, _ = make_account()
        other = service().create(other_token, "Other", "en", "key", "local", None).body["id"]
        self.assertEqual(self.manage("get", self.path, workspace=other).status_code, 404)
        self.grant.is_enabled = True
        self.grant.save()
        for record in (self.offering, self.provider, self.location):
            record.is_active = False
            record.save()
            self.assertEqual(self.save_hours([INTERVAL]).status_code, 404)
            record.is_active = True
            record.save()
        self.assignment.delete()
        self.assertEqual(self.manage("get", self.path).status_code, 404)
        self.assertEqual(
            self.manage("get", f"/v1/schedules/{uuid4()}/{self.location.pk}").status_code, 404
        )

    def test_bearer_scopes_workspace_authority_and_revocation(self):
        client = Client(HTTP_HOST="localhost")
        reader = self.issue(scopes=["catalog:read"]).json()
        auth = {"HTTP_AUTHORIZATION": "Bearer " + reader["secret"], "secure": True}
        self.assertEqual(client.get(self.path, **auth).status_code, 200)
        self.assertEqual(
            client.get(self.path, HTTP_MODORA_WORKSPACE=str(self.workspace), **auth).status_code,
            403,
        )

        def write(headers):
            return client.patch(
                self.path,
                data={"weekly_hours": [INTERVAL]},
                content_type="application/json",
                HTTP_IF_MATCH='"v0"',
                **headers,
            )

        self.assertEqual(write(auth).status_code, 403)
        writer = self.issue(scopes=["catalog:write"], key="write").json()
        auth["HTTP_AUTHORIZATION"] = "Bearer " + writer["secret"]
        self.assertEqual(write(auth).status_code, 200)
        ApiCredential.objects.filter(pk=writer["id"]).update(revoked_at=timezone.now())
        self.assertEqual(write(auth).status_code, 401)

    def test_foreign_pair_and_non_owner_are_concealed(self):
        outsider, token, _ = make_account()
        foreign = service().create(token, "Other", "en", "key", "local", None).body["id"]
        now = timezone.now()
        provider = Provider.objects.create(
            workspace_id=foreign,
            display_name={"en": "Other provider"},
            created_at=now,
            updated_at=now,
        )
        location = Location.objects.create(
            workspace_id=foreign,
            name={"en": "Other location"},
            kind="physical",
            time_zone="UTC",
            created_at=now,
            updated_at=now,
        )
        for path in (
            f"/v1/schedules/{provider.id}/{self.location.id}",
            f"/v1/schedules/{self.provider.id}/{location.id}",
        ):
            self.assertEqual(self.manage("get", path).status_code, 404)
            self.assertEqual(
                self.manage(
                    "patch", path, data={"weekly_hours": [INTERVAL]}, HTTP_IF_MATCH='"v0"'
                ).status_code,
                404,
            )

        Membership.objects.create(
            workspace_id=self.workspace, user=outsider, role="staff", status="active"
        )
        self.client.cookies["modora_session"] = token
        self.assertEqual(self.manage("get", self.path).status_code, 404)
        self.assertEqual(self.save_hours([INTERVAL]).status_code, 404)
        self.assertFalse(ProviderSchedule.objects.exists())
        self.assertFalse(Event.objects.filter(type="schedule.updated").exists())

    def test_csrf_query_and_content_type(self):
        self.assertEqual(
            self.manage("patch", self.path, data={}, HTTP_X_CSRFTOKEN="").status_code, 403
        )
        self.assertEqual(self.manage("get", self.path + "?extra=1").status_code, 400)
        self.assertEqual(self.manage("post", self.path, data={}).status_code, 405)
        self.assertEqual(
            self.manage("patch", self.path, data="{}", content_type="text/plain").status_code, 415
        )


@BROWSER
class ScheduleConcurrencyTests(WeeklyScheduleFixture, TransactionTestCase):
    def test_simultaneous_first_edits_serialize(self):
        issued = self.issue(scopes=["catalog:write"]).json()
        gate = Barrier(2, timeout=10)

        def edit(interval):
            connections.close_all()
            try:
                client = Client(HTTP_HOST="localhost")
                gate.wait()
                response = client.patch(
                    self.path,
                    data={"weekly_hours": [interval]},
                    content_type="application/json",
                    secure=True,
                    HTTP_AUTHORIZATION="Bearer " + issued["secret"],
                    HTTP_IF_MATCH='"v0"',
                )
                return response.status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(edit, (INTERVAL, SECOND)))
        self.assertEqual(sorted(statuses), [200, 412])
        self.assertEqual(ProviderSchedule.objects.get().version, 1)
        self.assertEqual(Event.objects.filter(type="schedule.updated").count(), 1)
