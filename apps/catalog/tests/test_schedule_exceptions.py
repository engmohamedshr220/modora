from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import connections
from django.test import Client, SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from apps.catalog.application.schedule_exceptions import effective_provider_hours
from apps.catalog.domain.schedule_exceptions import effective_hours, normalize_date_rule
from apps.catalog.models import Location, ScheduleException
from apps.catalog.tests.test_schedules import BROWSER, INTERVAL, WeeklyScheduleFixture
from apps.integrations.models import Event
from apps.workspaces.tests.helpers import make_account, service

MONDAY = "2030-01-07"
BREAK = {"weekday": 1, "start_minute": 600, "end_minute": 630}
SLICES = [{"start_minute": 540, "end_minute": 600}, {"start_minute": 630, "end_minute": 720}]
CUSTOM = [{"start_minute": 850, "end_minute": 910}]
CLOSED = {"mode": "closed", "hours": []}
INHERIT = {"mode": "inherit", "hours": []}


class ScheduleRulePolicyTests(SimpleTestCase):
    def test_rule_order_and_clipped_breaks(self):
        self.assertEqual(
            effective_hours(1, [INTERVAL], [BREAK], "inherit", "inherit", []),
            SLICES,
        )
        through_end = {**BREAK, "end_minute": 1440}
        self.assertEqual(
            effective_hours(1, [INTERVAL], [through_end], "inherit", "inherit", []),
            SLICES[:1],
        )
        self.assertEqual(
            effective_hours(1, [INTERVAL], [BREAK], "inherit", "custom", CUSTOM),
            CUSTOM,
        )
        self.assertEqual(effective_hours(1, [INTERVAL], [BREAK], "closed", "custom", CUSTOM), [])
        self.assertEqual(effective_hours(1, [INTERVAL], [BREAK], "inherit", "closed", []), [])

    def test_custom_shape_and_scope(self):
        self.assertEqual(
            normalize_date_rule({"mode": "custom", "hours": CUSTOM}, provider_selected=True),
            ("custom", CUSTOM),
        )
        for payload, provider_selected in (
            ({"mode": "custom", "hours": CUSTOM}, False),
            ({"mode": "closed", "hours": CUSTOM}, True),
            ({"mode": "custom", "hours": []}, True),
            ({"mode": "custom", "hours": CUSTOM * 2}, True),
            ({"mode": "inherit", "hours": [], "unknown": 1}, True),
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                normalize_date_rule(payload, provider_selected=provider_selected)


@BROWSER
class ScheduleRuleApiTests(WeeklyScheduleFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.breaks = self.path + "/breaks"
        self.holiday = f"/v1/schedule_exceptions/{self.location.pk}/{MONDAY}"
        self.exception = self.holiday + f"?provider_id={self.provider.pk}"

    def edit(self, path, payload, etag='"v0"'):
        return self.manage("patch", path, data=payload, HTTP_IF_MATCH=etag)

    def test_breaks_share_weekly_version_and_apply_to_effective_hours(self):
        self.assertEqual(self.save_hours([INTERVAL]).status_code, 200)
        self.assertEqual(self.manage("get", self.breaks)["ETag"], '"v1"')
        self.assertEqual(self.edit(self.breaks, {"weekly_breaks": [BREAK]}).status_code, 412)
        response = self.edit(self.breaks, {"weekly_breaks": [BREAK]}, '"v1"')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["weekly_breaks"], [BREAK])
        self.assertEqual(self.manage("get", self.path)["ETag"], '"v2"')
        self.assertEqual(self.manage("get", self.exception).json()["effective_hours"], SLICES)
        self.assertEqual(
            effective_provider_hours(
                self.workspace, self.provider.pk, self.location.pk, date.fromisoformat(MONDAY)
            ),
            ("Africa/Cairo", SLICES),
        )
        self.assertEqual(self.edit(self.breaks, {"weekly_breaks": [BREAK]}, '"v2"')["ETag"], '"v2"')
        self.assertEqual(Event.objects.filter(type="schedule.updated").count(), 2)
        self.assertEqual(self.edit(self.breaks, {"weekly_breaks": []}, '"v2"')["ETag"], '"v3"')

    def test_holiday_precedence_reset_and_events(self):
        self.assertEqual(self.save_hours([INTERVAL]).status_code, 200)
        result = self.edit(self.exception, {"mode": "custom", "hours": CUSTOM})
        self.assertEqual(result.json()["effective_hours"], CUSTOM)
        self.assertEqual(self.edit(self.holiday, CLOSED)["ETag"], '"v1"')
        self.assertEqual(self.manage("get", self.exception).json()["effective_hours"], [])
        self.assertEqual(self.edit(self.holiday, INHERIT, '"v1"')["ETag"], '"v2"')
        self.assertEqual(self.edit(self.holiday, CLOSED).status_code, 412)
        self.assertEqual(self.manage("get", self.exception).json()["effective_hours"], CUSTOM)
        self.assertEqual(self.edit(self.exception, INHERIT, '"v1"')["ETag"], '"v2"')
        self.assertEqual(
            self.manage("get", self.exception).json()["effective_hours"],
            [{"start_minute": 540, "end_minute": 720}],
        )
        events = Event.objects.filter(
            workspace_id=self.workspace, type__startswith="schedule_exception."
        )
        self.assertEqual(events.filter(type="schedule_exception.created").count(), 2)
        self.assertEqual(events.filter(type="schedule_exception.updated").count(), 2)
        self.assertEqual(events.filter(data__provider_id=str(self.provider.pk)).count(), 2)
        self.assertEqual(self.manage("get", self.exception)["Cache-Control"], "no-store")

    def test_scope_validation_and_unassigned_location(self):
        _, token, _ = make_account()
        foreign = service().create(token, "Foreign", "en", "key", "local", None).body["id"]
        now = timezone.now()
        for workspace, expected in ((foreign, 404), (self.workspace, 200)):
            location = Location.objects.create(
                workspace_id=workspace,
                name={"en": "Empty location"},
                kind="physical",
                time_zone="UTC",
                created_at=now,
                updated_at=now,
            )
            path = f"/v1/schedule_exceptions/{location.pk}/{MONDAY}"
            self.assertEqual(self.edit(path, CLOSED).status_code, expected)
            self.assertEqual(
                self.edit(path + f"?provider_id={self.provider.pk}", CLOSED).status_code, 404
            )
        self.assertEqual(
            self.edit(self.holiday + "?provider_id=" + str(uuid4()), CLOSED).status_code, 404
        )
        self.assertEqual(self.edit(self.holiday + "?unexpected=1", CLOSED).status_code, 400)
        self.assertEqual(
            self.edit(self.holiday.replace(MONDAY, "2030-02-30"), CLOSED).status_code, 400
        )
        self.assertEqual(
            self.edit(self.holiday, {"mode": "custom", "hours": CUSTOM}).status_code, 400
        )
        self.grant.is_enabled = False
        self.grant.save()
        self.assertEqual(self.manage("get", self.breaks).json()["code"], "entitlement_required")
        self.assertEqual(self.edit(self.holiday, CLOSED).json()["code"], "entitlement_required")

    def test_event_failure_rolls_back_date_rule(self):
        with (
            patch(
                "apps.catalog.application.schedule_exceptions.record_event",
                side_effect=RuntimeError("event failed"),
            ),
            self.assertRaisesMessage(RuntimeError, "event failed"),
        ):
            self.edit(self.holiday, CLOSED)
        self.assertFalse(ScheduleException.objects.exists())

    @override_settings(
        CATALOG_PROVIDER_RATE_NAMESPACE="modora:test:schedule-action-admission",
        CATALOG_PROVIDER_LIMITS={
            "read": (("account_workspace", 2, 60),),
            "write": (("account_workspace", 1, 60),),
        },
    )
    def test_read_admission_does_not_spend_write_budget(self):
        for path in (self.path, self.breaks):
            self.assertEqual(self.manage("get", path).status_code, 200)
        self.assertEqual(self.manage("get", self.holiday).status_code, 429)
        self.assertEqual(self.edit(self.holiday, CLOSED).status_code, 200)
        self.assertEqual(self.edit(self.holiday, INHERIT, '"v1"').status_code, 429)


@BROWSER
class ScheduleRuleConcurrencyTests(WeeklyScheduleFixture, TransactionTestCase):
    def test_simultaneous_first_holiday_edits_create_one_rule_and_event(self):
        credential = self.issue(scopes=["catalog:write"]).json()
        gate = Barrier(2, timeout=10)
        path = f"/v1/schedule_exceptions/{self.location.pk}/{MONDAY}"

        def edit():
            connections.close_all()
            try:
                client = Client(HTTP_HOST="localhost")
                gate.wait()
                return client.patch(
                    path,
                    data=CLOSED,
                    content_type="application/json",
                    secure=True,
                    HTTP_AUTHORIZATION="Bearer " + credential["secret"],
                    HTTP_IF_MATCH='"v0"',
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            edits = [pool.submit(edit) for _ in range(2)]
            self.assertEqual(sorted(result.result() for result in edits), [200, 412])
        self.assertEqual(ScheduleException.objects.get().version, 1)
        self.assertEqual(Event.objects.filter(type="schedule_exception.created").count(), 1)
