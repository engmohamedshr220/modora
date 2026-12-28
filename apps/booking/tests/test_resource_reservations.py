from datetime import UTC, datetime, time, timedelta

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.booking.models import (
    Appointment,
    AppointmentBuffer,
    AppointmentNotification,
    AppointmentResource,
)
from apps.booking.tests.test_reservations import COLLECTION, ReservationFixture
from apps.catalog.models import BookableResource, Provider, ProviderAssignment, ProviderSchedule
from apps.catalog.tests.test_schedules import BROWSER
from apps.integrations.models import Event
from apps.workspaces.application.entitlements import grant_resource_management
from apps.workspaces.models import Branch, Department, Membership
from apps.workspaces.tests.helpers import make_account


@BROWSER
class ExclusiveResourceReservationTests(ReservationFixture, TestCase):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.second_provider = Provider.objects.create(
            workspace_id=self.workspace,
            display_name={"en": "Referee Tarek", "ar": "الحكم طارق"},
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        ProviderAssignment.objects.create(
            workspace_id=self.workspace,
            provider=self.second_provider,
            service=self.offering,
            location=self.location,
            created_at=now,
        )
        ProviderSchedule.objects.create(
            workspace_id=self.workspace,
            provider=self.second_provider,
            location=self.location,
            weekly_hours=self.schedule.weekly_hours,
            updated_at=now,
        )
        self.pitch1 = BookableResource.objects.create(
            workspace_id=self.workspace,
            location=self.location,
            name={"en": "Pitch 1", "ar": "ملعب 1"},
            code="pitch-1",
            resource_type="court",
            status="active",
            created_at=now,
            updated_at=now,
        )
        self.pitch2 = BookableResource.objects.create(
            workspace_id=self.workspace,
            location=self.location,
            name={"en": "Pitch 2", "ar": "ملعب 2"},
            code="pitch-2",
            resource_type="court",
            status="active",
            created_at=now,
            updated_at=now,
        )
        self.kit = BookableResource.objects.create(
            workspace_id=self.workspace,
            location=self.location,
            name={"en": "Match Kit A", "ar": "طقم مباراة أ"},
            code="kit-a",
            resource_type="equipment",
            status="active",
            created_at=now,
            updated_at=now,
        )
        self.other_location = self.create_second_location()
        self.other_loc_resource = BookableResource.objects.create(
            workspace_id=self.workspace,
            location=self.other_location,
            name={"en": "Other Pitch"},
            code="other-pitch",
            resource_type="court",
            status="active",
            created_at=now,
            updated_at=now,
        )

    def test_entitlement_required_and_backward_compatibility(self):
        # Without resource_management, booking WITHOUT resource_ids works
        no_res = self.reserve(key="no-res-ok")
        self.assertEqual(no_res.status_code, 201, no_res.content)
        self.assertEqual(no_res.json()["resource_ids"], [])

        # With resource_ids non-empty -> 403 entitlement_required
        blocked_create = self.reserve(
            key="res-blocked",
            starts_at=(self.start + timedelta(minutes=60)).isoformat(),
            resource_ids=[str(self.pitch1.pk)],
        )
        self.assertEqual(blocked_create.status_code, 403)
        self.assertEqual(blocked_create.json()["code"], "entitlement_required")

        blocked_avail = self.manage(
            "get",
            f"/v1/appointment_availability?service_id={self.offering.pk}"
            f"&provider_id={self.provider.pk}&location_id={self.location.pk}"
            f"&date={self.day.isoformat()}&resource_ids={self.pitch1.pk}",
        )
        self.assertEqual(blocked_avail.status_code, 403)

        blocked_filter = self.manage("get", f"{COLLECTION}?resource_id={self.pitch1.pk}")
        self.assertEqual(blocked_filter.status_code, 403)

        # Grant entitlement -> resource queries succeed
        grant_resource_management(self.workspace)
        ok_avail = self.manage(
            "get",
            f"/v1/appointment_availability?service_id={self.offering.pk}"
            f"&provider_id={self.provider.pk}&location_id={self.location.pk}"
            f"&date={self.day.isoformat()}&resource_ids={self.pitch1.pk}",
        )
        self.assertEqual(ok_avail.status_code, 200)
        self.assertEqual(ok_avail.json()["resource_ids"], [str(self.pitch1.pk)])

    def test_availability_buffer_and_atomic_conflict_rollback(self):
        grant_resource_management(self.workspace)
        AppointmentBuffer.objects.create(
            workspace_id=self.workspace,
            service=self.offering,
            buffer_before_minutes=0,
            buffer_after_minutes=15,
            updated_at=timezone.now(),
        )
        expected_ids = sorted([str(self.pitch1.pk), str(self.kit.pk)])

        # Reserve pitch1 + kit with provider 1 at self.start
        first = self.reserve(
            key="venue-first",
            resource_ids=[str(self.kit.pk), str(self.pitch1.pk)],
        )
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(first.json()["resource_ids"], expected_ids)

        # Event contains PII-free resource_ids
        created_event = Event.objects.get(type="appointment.created")
        self.assertEqual(created_event.data["resource_ids"], expected_ids)
        self.assertNotIn("name", created_event.data)

        # Idempotency replay with same resource_ids succeeds; different resource_ids -> 409
        replay = self.reserve(
            key="venue-first",
            resource_ids=[str(self.pitch1.pk), str(self.kit.pk)],
        )
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay["Idempotent-Replayed"], "true")

        mismatch = self.reserve(
            key="venue-first",
            resource_ids=[str(self.pitch2.pk)],
        )
        self.assertEqual(mismatch.status_code, 409)
        self.assertEqual(mismatch.json()["code"], "idempotency_key_reused")

        # Provider 2 is FREE, Pitch 2 is FREE, but Kit is OCCUPIED -> ENTIRE reservation rolls back!
        events_before = Event.objects.filter(workspace_id=self.workspace).count()
        notifs_before = AppointmentNotification.objects.filter(workspace_id=self.workspace).count()
        conflict = self.reserve(
            key="venue-conflict",
            provider_id=str(self.second_provider.pk),
            resource_ids=[str(self.pitch2.pk), str(self.kit.pk)],
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["code"], "booking_conflict")
        self.assertEqual(Appointment.objects.filter(workspace_id=self.workspace).count(), 1)
        self.assertEqual(AppointmentResource.objects.filter(workspace_id=self.workspace).count(), 2)
        self.assertEqual(Event.objects.filter(workspace_id=self.workspace).count(), events_before)
        self.assertEqual(
            AppointmentNotification.objects.filter(workspace_id=self.workspace).count(),
            notifs_before,
        )

        # Provider 2 + Pitch 2 (without busy Kit) succeeds at the exact same slot!
        free_ok = self.reserve(
            key="venue-free",
            provider_id=str(self.second_provider.pk),
            resource_ids=[str(self.pitch2.pk)],
        )
        self.assertEqual(free_ok.status_code, 201, free_ok.content)

        # Availability for provider 2 + pitch1 excludes occupied start
        avail = self.manage(
            "get",
            f"/v1/appointment_availability?service_id={self.offering.pk}"
            f"&provider_id={self.second_provider.pk}&location_id={self.location.pk}"
            f"&date={self.day.isoformat()}&resource_ids={self.pitch1.pk}",
        )
        self.assertEqual(avail.status_code, 200)
        slot_starts = {s["starts_at"] for s in avail.json()["slots"]}
        self.assertNotIn(self.start.isoformat().replace("+00:00", "Z"), slot_starts)

    def test_invalid_wrong_location_inactive_and_out_of_scope_resources(self):
        grant_resource_management(self.workspace)
        # Wrong location -> 404
        wrong_loc = self.reserve(key="wrong-loc", resource_ids=[str(self.other_loc_resource.pk)])
        self.assertEqual(wrong_loc.status_code, 404)

        # Inactive resource -> 404
        self.pitch1.status = "inactive"
        self.pitch1.save(update_fields=["status"])
        inactive = self.reserve(key="inactive-res", resource_ids=[str(self.pitch1.pk)])
        self.assertEqual(inactive.status_code, 404)
        self.pitch1.status = "active"
        self.pitch1.save(update_fields=["status"])

        # ActorScope isolation: scoped receptionist cannot book resource in another department
        now = timezone.now()
        branch = Branch.objects.create(
            workspace_id=self.workspace,
            name={"en": "B1"},
            code="b1",
            status="active",
            created_at=now,
            updated_at=now,
        )
        dept1 = Department.objects.create(
            workspace_id=self.workspace,
            branch=branch,
            name={"en": "D1"},
            code="d1",
            status="active",
            created_at=now,
            updated_at=now,
        )
        dept2 = Department.objects.create(
            workspace_id=self.workspace,
            branch=branch,
            name={"en": "D2"},
            code="d2",
            status="active",
            created_at=now,
            updated_at=now,
        )
        self.pitch1.branch_id = branch.pk
        self.pitch1.department_id = dept2.pk
        self.pitch1.save(update_fields=["branch_id", "department_id"])

        staff_acct, staff_token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace,
            user=staff_acct,
            role="receptionist",
            status="active",
            branch=branch,
            department=dept1,
        )
        self.client.cookies["modora_session"] = staff_token
        denied = self.reserve(key="scoped-denied", resource_ids=[str(self.pitch1.pk)])
        self.assertEqual(denied.status_code, 404)

    def test_reschedule_swap_cancel_release_and_calendar_o1_queries(self):
        grant_resource_management(self.workspace)
        created = self.reserve(key="resch-1", resource_ids=[str(self.pitch1.pk)])
        self.assertEqual(created.status_code, 201)
        appt_id = created.json()["id"]

        # Second appointment at self.start + 60m holding pitch2
        later = self.start + timedelta(minutes=60)
        other = self.reserve(
            key="resch-other",
            provider_id=str(self.second_provider.pk),
            starts_at=later.isoformat(),
            resource_ids=[str(self.pitch2.pk)],
        )
        self.assertEqual(other.status_code, 201)

        # Reschedule appt1 to self.start + 15m (overlapping self, omitting resource_ids) -> retains pitch1!
        moved = self.manage(
            "post",
            f"{COLLECTION}/{appt_id}/reschedule",
            data={"starts_at": (self.start + timedelta(minutes=15)).isoformat()},
            key="resch-move-1",
        )
        self.assertEqual(moved.status_code, 200, moved.content)
        self.assertEqual(moved.json()["resource_ids"], [str(self.pitch1.pk)])
        resch_ev = Event.objects.get(type="appointment.rescheduled")
        self.assertEqual(resch_ev.data["previous_resource_ids"], [str(self.pitch1.pk)])
        self.assertEqual(resch_ev.data["resource_ids"], [str(self.pitch1.pk)])

        # Conflict swap to pitch2 at `later` -> 409 preserving original slot & pitch1!
        swap_fail = self.manage(
            "post",
            f"{COLLECTION}/{appt_id}/reschedule",
            data={"starts_at": later.isoformat(), "resource_ids": [str(self.pitch2.pk)]},
            key="resch-swap-fail",
        )
        self.assertEqual(swap_fail.status_code, 409)
        detail = self.manage("get", f"{COLLECTION}/{appt_id}").json()
        self.assertEqual(detail["resource_ids"], [str(self.pitch1.pk)])
        self.assertEqual(
            detail["starts_at"],
            (self.start + timedelta(minutes=15)).isoformat().replace("+00:00", "Z"),
        )

        # Archive pitch1 -> reschedule omitting resource_ids fails with 409 booking_conflict
        self.pitch1.status = "archived"
        self.pitch1.save(update_fields=["status"])
        archived_fail = self.manage(
            "post",
            f"{COLLECTION}/{appt_id}/reschedule",
            data={"starts_at": (self.start + timedelta(minutes=30)).isoformat()},
            key="resch-arch-fail",
        )
        self.assertEqual(archived_fail.status_code, 409)

        # Explicit swap to free kit succeeds!
        swap_ok = self.manage(
            "post",
            f"{COLLECTION}/{appt_id}/reschedule",
            data={
                "starts_at": (self.start + timedelta(minutes=30)).isoformat(),
                "resource_ids": [str(self.kit.pk)],
            },
            key="resch-swap-ok",
        )
        self.assertEqual(swap_ok.status_code, 200, swap_ok.content)
        self.assertEqual(swap_ok.json()["resource_ids"], [str(self.kit.pk)])

        # Calendar includes archived pitch1 label + active kit label in O(1) queries
        starts_from = (
            datetime.combine(self.day, time(0, 0), self.zone)
            .astimezone(UTC)
            .isoformat()
            .replace("+00:00", "Z")
        )
        starts_to = (
            datetime.combine(self.day + timedelta(days=1), time(0, 0), self.zone)
            .astimezone(UTC)
            .isoformat()
            .replace("+00:00", "Z")
        )
        with CaptureQueriesContext(connection) as ctx:
            cal = self.manage(
                "get",
                f"/v1/appointment_calendar?starts_from={starts_from}&starts_to={starts_to}"
                f"&resource_id={self.kit.pk}",
            )
        self.assertEqual(cal.status_code, 200)
        self.assertLessEqual(len(ctx), 7)
        self.assertEqual(len(cal.json()["results"]), 1)
        self.assertEqual(cal.json()["results"][0]["resources"][0]["code"], "kit-a")

        # Cancel releases kit immediately so second_provider can book it at the same slot
        cancelled = self.client.post(
            f"{COLLECTION}/{appt_id}/cancel",
            data="",
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=str(self.workspace),
            HTTP_ORIGIN="http://localhost",
            HTTP_X_CSRFTOKEN=self.csrf,
            HTTP_IDEMPOTENCY_KEY="cancel-rel",
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.content)
        rebooked = self.reserve(
            key="rebook-after-cancel",
            provider_id=str(self.second_provider.pk),
            starts_at=(self.start + timedelta(minutes=30)).isoformat(),
            resource_ids=[str(self.kit.pk)],
        )
        self.assertEqual(rebooked.status_code, 201, rebooked.content)
