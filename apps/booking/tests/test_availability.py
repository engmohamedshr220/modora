from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from apps.booking.domain.availability import available_slots, candidate_slots
from apps.booking.models import Appointment, AppointmentBuffer
from apps.catalog.models import Location, Provider, ProviderAssignment, ProviderSchedule
from apps.catalog.tests.test_schedules import BROWSER, WeeklyScheduleFixture
from apps.workspaces.domain.entitlements import APPOINTMENT_BOOKING
from apps.workspaces.models import WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account, service

AVAILABILITY = "/v1/appointment_availability"
OFFERINGS = "/v1/appointment_offerings"


def _day_intervals(*ranges):
    return [{"start_minute": start, "end_minute": end} for start, end in ranges]


class AvailabilityPolicyTests(SimpleTestCase):
    def test_spring_gap_omits_nonexistent_times_and_preserves_elapsed_duration(self):
        zone = ZoneInfo("Europe/Berlin")
        day = date(2026, 3, 29)
        now = datetime(2026, 3, 28, tzinfo=UTC)
        candidates = candidate_slots(day, zone, 60, 0, 0, now)
        slots = list(available_slots(candidates, zone, {day: _day_intervals((60, 240))}, ()))
        localized_starts = [slot.start.astimezone(zone) for slot in slots]
        self.assertNotIn(2, {start.hour for start in localized_starts})
        spanning = next(
            slot for slot in slots if slot.start.astimezone(zone).strftime("%H:%M") == "01:45"
        )
        self.assertEqual(spanning.end.astimezone(zone).isoformat(), "2026-03-29T03:45:00+02:00")
        self.assertEqual(spanning.end - spanning.start, timedelta(hours=1))

    def test_fall_fold_keeps_both_instants_and_reapplies_working_minutes(self):
        zone = ZoneInfo("Europe/Berlin")
        day = date(2026, 10, 25)
        now = datetime(2026, 10, 24, tzinfo=UTC)
        candidates = candidate_slots(day, zone, 30, 0, 0, now)
        slots = list(available_slots(candidates, zone, {day: _day_intervals((150, 180))}, ()))
        self.assertEqual(
            [slot.start.astimezone(zone).isoformat() for slot in slots],
            ["2026-10-25T02:30:00+02:00", "2026-10-25T02:30:00+01:00"],
        )
        self.assertEqual([slot.end - slot.start for slot in slots], [timedelta(minutes=30)] * 2)

    def test_buffers_can_cross_contiguous_midnight_and_overlap_is_half_open(self):
        day = date(2030, 1, 7)
        previous_day = day - timedelta(days=1)
        midnight = datetime.combine(day, time.min, UTC)
        candidates = candidate_slots(day, UTC, 30, 15, 15, midnight - timedelta(hours=1))
        schedule = {
            previous_day: _day_intervals((1425, 1440)),
            day: _day_intervals((0, 120)),
        }
        occupied = ((midnight + timedelta(minutes=45), midnight + timedelta(minutes=60)),)
        starts = {slot.start for slot in available_slots(candidates, UTC, schedule, occupied)}
        self.assertIn(midnight, starts)
        self.assertNotIn(midnight + timedelta(minutes=15), starts)

        schedule.pop(previous_day)
        starts = {slot.start for slot in available_slots(candidates, UTC, schedule, ())}
        self.assertNotIn(midnight, starts)
        equal_to_now = candidate_slots(day, UTC, 30, 0, 0, midnight)
        self.assertNotIn(midnight, {slot.start for slot in equal_to_now})


@BROWSER
class AvailabilityApiTests(WeeklyScheduleFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.zone = ZoneInfo(self.location.time_zone)
        self.now = timezone.now()
        today = self.now.astimezone(self.zone).date()
        self.day = today + timedelta(days=(-today.weekday()) % 7 or 7)
        self.start = datetime.combine(self.day, time(9), self.zone).astimezone(UTC)
        ProviderSchedule.objects.create(
            workspace_id=self.workspace,
            provider=self.provider,
            location=self.location,
            weekly_hours=[{"weekday": 1, "start_minute": 540, "end_minute": 720}],
            weekly_breaks=[{"weekday": 1, "start_minute": 600, "end_minute": 630}],
            updated_at=self.now,
        )

    def query(self, **overrides):
        return {
            "service_id": str(self.offering.pk),
            "provider_id": str(self.provider.pk),
            "location_id": str(self.location.pk),
            "date": self.day.isoformat(),
        } | overrides

    def starts(self):
        response = self.manage("get", AVAILABILITY, **{"query_params": self.query()})
        self.assertEqual(response.status_code, 200, response.content)
        return {
            datetime.fromisoformat(row["starts_at"]).astimezone(self.zone).strftime("%H:%M")
            for row in response.json()["slots"]
        }

    def test_break_and_service_buffers_change_the_response(self):
        response = self.manage("get", AVAILABILITY, query_params=self.query())
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response["Cache-Control"], "no-store")
        result = response.json()
        self.assertEqual(result["time_zone"], self.zone.key)
        self.assertEqual(result["duration_minutes"], 30)
        slot = result["slots"][0]
        self.assertEqual(
            slot,
            {
                "starts_at": self.start.isoformat().replace("+00:00", "Z"),
                "ends_at": (self.start + timedelta(minutes=30)).isoformat().replace("+00:00", "Z"),
                "local_starts_at": self.start.astimezone(self.zone).isoformat(),
                "local_ends_at": (self.start + timedelta(minutes=30))
                .astimezone(self.zone)
                .isoformat(),
            },
        )
        self.assertEqual(
            self.starts(), {"09:00", "09:15", "09:30", "10:30", "10:45", "11:00", "11:15", "11:30"}
        )
        AppointmentBuffer.objects.create(
            workspace_id=self.workspace,
            service=self.offering,
            buffer_before_minutes=15,
            buffer_after_minutes=15,
            updated_at=self.now,
        )
        self.assertEqual(self.starts(), {"09:15", "10:45", "11:00", "11:15"})

    def test_cross_location_occupancy_requested_expiry_and_terminal_rows(self):
        elsewhere = Location.objects.create(
            workspace_id=self.workspace,
            name={"en": "Other location"},
            kind="physical",
            time_zone="UTC",
            created_at=self.now,
            updated_at=self.now,
        )
        for offset, status, deadline in (
            (0, Appointment.Status.CONFIRMED, None),
            (90, Appointment.Status.REQUESTED, self.now + timedelta(hours=1)),
            (120, Appointment.Status.REQUESTED, self.now - timedelta(minutes=1)),
            (150, Appointment.Status.CANCELLED, None),
        ):
            start = self.start + timedelta(minutes=offset)
            end = start + timedelta(minutes=30)
            Appointment.objects.create(
                workspace_id=self.workspace,
                provider=self.provider,
                service=self.offering,
                location=elsewhere,
                starts_at=start,
                ends_at=end,
                occupied_start=start - timedelta(days=2) if offset == 0 else start,
                occupied_end=end,
                status=status,
                approval_expires_at=deadline,
                created_at=self.now - timedelta(hours=2),
                updated_at=self.now,
            )
        self.assertEqual(self.starts(), {"09:30", "11:00", "11:15", "11:30"})

    def test_location_holiday_overrides_custom_provider_day(self):
        date_rule = f"/v1/schedule_exceptions/{self.location.pk}/{self.day.isoformat()}"
        custom = self.manage(
            "patch",
            date_rule + f"?provider_id={self.provider.pk}",
            data={"mode": "custom", "hours": _day_intervals((780, 840))},
            HTTP_IF_MATCH='"v0"',
        )
        self.assertEqual(custom.status_code, 200, custom.content)
        self.assertEqual(self.starts(), {"13:00", "13:15", "13:30"})
        holiday = self.manage(
            "patch", date_rule, data={"mode": "closed", "hours": []}, HTTP_IF_MATCH='"v0"'
        )
        self.assertEqual(holiday.status_code, 200, holiday.content)
        self.assertEqual(self.starts(), set())

    @override_settings(CATALOG_PROVIDER_LIMITS={"read": (("account_workspace", 1, 60),)})
    def test_session_availability_reads_share_bounded_admission(self):
        self.assertEqual(self.manage("get", OFFERINGS).status_code, 200)
        denied = self.manage("get", AVAILABILITY, query_params=self.query())
        self.assertEqual(denied.status_code, 429)
        self.assertEqual(denied.json()["code"], "rate_limited")
        self.assertGreater(int(denied["Retry-After"]), 0)

    def test_invalid_requests_missing_offerings_and_entitlement(self):
        for params, expected in (
            ({}, 400),
            (self.query(date="20300107"), 400),
            (self.query(date="0001-01-01"), 400),
            (self.query(date=["2030-01-07", "2030-01-08"]), 400),
            (self.query(provider_id="{" + str(self.provider.pk) + "}"), 400),
            (self.query(provider_id=str(uuid4())), 404),
        ):
            response = self.manage("get", AVAILABILITY, query_params=params)
            self.assertEqual(response.status_code, expected, response.content)

        past = self.manage("get", AVAILABILITY, query_params=self.query(date="2000-01-01"))
        self.assertEqual((past.status_code, past.json()["slots"]), (200, []))
        body = self.client.generic(
            "GET",
            OFFERINGS,
            data=b"{}",
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=str(self.workspace),
        )
        self.assertEqual(body.status_code, 400)
        blocked = self.manage("post", OFFERINGS, data={})
        self.assertEqual(blocked.status_code, 405)
        self.assertEqual(blocked["Allow"], "GET")

        self.offering.booking_model = "capacity"
        self.offering.save(update_fields=["booking_model"])
        self.assertEqual(
            self.manage("get", AVAILABILITY, query_params=self.query()).status_code, 404
        )
        self.assertEqual(self.manage("get", OFFERINGS).json()["results"], [])
        self.grant.is_enabled = False
        self.grant.save(update_fields=["is_enabled"])
        self.assertEqual(self.manage("get", OFFERINGS).status_code, 403)

    def test_offering_pages_and_cursor_are_workspace_bound(self):
        extra_providers = Provider.objects.bulk_create(
            [
                Provider(
                    workspace_id=self.workspace,
                    display_name={"en": f"Provider {i}"},
                    created_at=self.now,
                    updated_at=self.now,
                )
                for i in range(26)
            ]
        )
        ProviderAssignment.objects.bulk_create(
            [
                ProviderAssignment(
                    workspace_id=self.workspace,
                    provider=provider,
                    location=self.location,
                    service=self.offering,
                    created_at=self.now,
                )
                for provider in extra_providers
            ]
        )
        page = self.manage("get", OFFERINGS).json()
        self.assertEqual(len(page["results"]), 25)
        following = urlsplit(page["next"])
        self.assertEqual(following.netloc, "localhost")
        self.assertEqual(following.path, OFFERINGS)
        path = following.path + "?" + following.query
        second = self.manage("get", path).json()
        self.assertEqual(len(second["results"]), 2)
        self.assertIsNone(second["next"])
        self.assertIsNotNone(second["previous"])
        self.assertEqual(self.manage("get", OFFERINGS, query_params={"limit": 1}).status_code, 400)
        self.assertEqual(
            self.manage("get", OFFERINGS, query_params={"cursor": "invalid"}).status_code, 400
        )

        _, token, _ = make_account()
        foreign = service().create(token, "Other", "en", "key", "local", None).body["id"]
        WorkspaceEntitlement.objects.create(
            workspace_id=foreign, module_code=APPOINTMENT_BOOKING, is_enabled=True
        )
        self.assertEqual(self.manage("get", OFFERINGS, workspace=foreign).status_code, 404)
        self.client.cookies["modora_session"] = token
        self.assertEqual(self.manage("get", path, workspace=foreign).status_code, 400)
        self.assertEqual(
            self.manage(
                "get", AVAILABILITY, workspace=foreign, query_params=self.query()
            ).status_code,
            404,
        )

    def test_bearer_scope_is_independent_from_policy_and_mixed_transport_is_refused(self):
        lookup = Client(HTTP_HOST="localhost")
        policy = self.issue(scopes=["booking_policy:read"]).json()
        self.assertEqual(
            lookup.get(
                OFFERINGS, secure=True, HTTP_AUTHORIZATION="Bearer " + policy["secret"]
            ).status_code,
            403,
        )
        granted = self.issue(scopes=["appointments:read"], key="availability").json()
        headers = {"HTTP_AUTHORIZATION": "Bearer " + granted["secret"]}
        result = lookup.get(AVAILABILITY, secure=True, query_params=self.query(), **headers)
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(
            result.json()["slots"],
            self.manage("get", AVAILABILITY, query_params=self.query()).json()["slots"],
        )
        self.assertEqual(lookup.get(OFFERINGS, **headers).status_code, 200)
        with self.settings(PLATFORM_SESSION_LOOPBACK_HTTP=False):
            self.assertEqual(lookup.get(OFFERINGS, **headers).status_code, 403)
        self.assertEqual(
            lookup.get(
                OFFERINGS, secure=True, HTTP_MODORA_WORKSPACE=str(self.workspace), **headers
            ).status_code,
            403,
        )
        self.assertEqual(lookup.get("/v1/booking_policy", secure=True, **headers).status_code, 403)

    def test_appointment_constraints_reject_invalid_bounds_status_and_deadline(self):
        end = self.start + timedelta(minutes=30)
        defaults = {
            "workspace_id": self.workspace,
            "provider": self.provider,
            "location": self.location,
            "service": self.offering,
            "starts_at": self.start,
            "ends_at": end,
            "occupied_start": self.start,
            "occupied_end": end,
            "status": Appointment.Status.CONFIRMED,
            "created_at": self.now,
            "updated_at": self.now,
        }
        for invalid in (
            {"occupied_start": self.start + timedelta(minutes=1)},
            {"ends_at": self.start},
            {"occupied_end": self.start},
            {"occupied_end": self.start + timedelta(hours=72, seconds=1)},
            {"status": "unrecognized"},
            {"status": Appointment.Status.REQUESTED},
            {"status": Appointment.Status.REQUESTED, "approval_expires_at": end},
            {"version": 0},
        ):
            with (
                self.subTest(invalid=invalid),
                self.assertRaises(IntegrityError),
                transaction.atomic(),
            ):
                Appointment.objects.create(**(defaults | invalid))
