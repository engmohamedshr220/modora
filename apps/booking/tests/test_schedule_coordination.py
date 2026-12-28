"""Integration tests for GET /v1/schedule_coordination (P6.03)."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import patch
from uuid import UUID

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.booking.application.authority import BookingAuthority
from apps.booking.application.coordination import ScheduleCoordinationService
from apps.booking.models import Appointment
from apps.catalog.application.providers import shared_provider_context
from apps.catalog.models import Location, Provider, ProviderAssignment, ProviderSchedule, Service
from apps.customers.models import Customer
from apps.integrations.bootstrap import credential_management
from apps.integrations.domain.credentials import APPOINTMENTS_READ
from apps.workspaces.application.ports import Admission
from apps.workspaces.models import Branch, Membership, WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account
from apps.workspaces.tests.helpers import service as workspace_service


class _AllowAll:
    def admit(self, *args, **kwargs):
        return Admission(True)


@override_settings(
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    REGISTRATION_ORIGIN="http://127.0.0.1:5173",
    ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"],
)
class ScheduleCoordinationApiTests(TestCase):
    def setUp(self):
        from apps.identity.bootstrap import session_service

        sessions = session_service()
        self.authority = BookingAuthority(
            sessions.current_account_id, sessions.locked_account_id, _AllowAll()
        )
        self.coord_svc = ScheduleCoordinationService(self.authority)

        self.owner, self.owner_token, _ = make_account()
        self.ws_id = UUID(
            workspace_service()
            .create(self.owner_token, "WS A", "en", "k-sc-a", "127.0.0.1", None)
            .body["id"]
        )
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=self.ws_id,
            module_code="appointment_booking",
            defaults={"is_enabled": True, "unit_limit": None},
        )
        self.owner_mem = Membership.objects.get(workspace_id=self.ws_id, user_id=self.owner.pk)

        self.staff, self.staff_token, _ = make_account()
        now = timezone.now()
        self.b1 = Branch.objects.create(
            workspace_id=self.ws_id,
            name={"en": "Cairo Branch"},
            code="cairo",
            status="active",
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.b2 = Branch.objects.create(
            workspace_id=self.ws_id,
            name={"en": "Dubai Branch"},
            code="dubai",
            status="active",
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.staff_mem = Membership.objects.create(
            workspace_id=self.ws_id,
            user=self.staff,
            role="receptionist",
            status="active",
            branch=self.b1,
            created_at=now,
            updated_at=now,
        )

        # Shared provider account linked to BOTH WS A and WS B
        self.ws_b_owner, self.ws_b_token, _ = make_account()
        self.ws_b_id = UUID(
            workspace_service()
            .create(self.ws_b_token, "Secret WS B", "en", "k-sc-b", "127.0.0.1", None)
            .body["id"]
        )
        self.ws_b_mem = Membership.objects.create(
            workspace_id=self.ws_b_id,
            user=self.owner,
            role="provider",
            status="active",
            created_at=now,
            updated_at=now,
        )

        self.loc1 = Location.objects.create(
            workspace_id=self.ws_id,
            name={"en": "Cairo Room", "ar": "غرفة القاهرة"},
            kind="physical",
            time_zone="Africa/Cairo",
            branch_id=self.b1.pk,
            is_active=True,
            is_public=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.loc2 = Location.objects.create(
            workspace_id=self.ws_id,
            name={"en": "Dubai Room Secret"},
            kind="physical",
            time_zone="Asia/Dubai",
            branch_id=self.b2.pk,
            is_active=True,
            is_public=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.loc_b = Location.objects.create(
            workspace_id=self.ws_b_id,
            name={"en": "Other Tenant Room"},
            kind="physical",
            time_zone="UTC",
            is_active=True,
            is_public=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.svc_a = Service.objects.create(
            workspace_id=self.ws_id,
            name={"en": "Consult"},
            booking_model="appointment",
            duration_minutes=30,
            currency="EGP",
            is_active=True,
            is_public=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.svc_b = Service.objects.create(
            workspace_id=self.ws_b_id,
            name={"en": "Secret Service B"},
            booking_model="appointment",
            duration_minutes=30,
            currency="USD",
            is_active=True,
            is_public=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.prov_a = Provider.objects.create(
            workspace_id=self.ws_id,
            membership_id=self.owner_mem.pk,
            linked_account_id=self.owner.pk,
            display_name={"en": "Dr. Shared", "ar": "د. مشترك"},
            is_active=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.prov_b = Provider.objects.create(
            workspace_id=self.ws_b_id,
            membership_id=self.ws_b_mem.pk,
            linked_account_id=self.owner.pk,
            display_name={"en": "Dr. Shared WS B"},
            is_active=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        for loc in (self.loc1, self.loc2):
            ProviderAssignment.objects.create(
                workspace_id=self.ws_id,
                provider=self.prov_a,
                service=self.svc_a,
                location=loc,
                created_at=now,
            )
            ProviderSchedule.objects.create(
                workspace_id=self.ws_id,
                provider=self.prov_a,
                location=loc,
                weekly_hours=[{"weekday": 2, "start_minute": 540, "end_minute": 1020}],
                weekly_breaks=[],
                version=1,
                updated_at=now,
            )
        self.cust_a = Customer.objects.create(
            workspace_id=self.ws_id, full_name="Patient A", created_at=now, updated_at=now
        )
        self.cust_b = Customer.objects.create(
            workspace_id=self.ws_b_id, full_name="Secret Patient B", created_at=now, updated_at=now
        )
        # Confirmed appointments: 1 in loc1 (B1), 1 in loc2 (B2), 1 in WS B
        self.appt1 = Appointment.objects.create(
            workspace_id=self.ws_id,
            service=self.svc_a,
            provider=self.prov_a,
            location=self.loc1,
            customer=self.cust_a,
            starts_at=datetime(2027, 1, 12, 8, 0, tzinfo=UTC),
            ends_at=datetime(2027, 1, 12, 8, 30, tzinfo=UTC),
            occupied_start=datetime(2027, 1, 12, 8, 0, tzinfo=UTC),
            occupied_end=datetime(2027, 1, 12, 8, 30, tzinfo=UTC),
            status=Appointment.Status.CONFIRMED,
            time_zone="Africa/Cairo",
            source=Appointment.Source.DASHBOARD,
            created_at=now,
            updated_at=now,
        )
        self.appt2 = Appointment.objects.create(
            workspace_id=self.ws_id,
            service=self.svc_a,
            provider=self.prov_a,
            location=self.loc2,
            customer=self.cust_a,
            starts_at=datetime(2027, 1, 12, 9, 0, tzinfo=UTC),
            ends_at=datetime(2027, 1, 12, 9, 30, tzinfo=UTC),
            occupied_start=datetime(2027, 1, 12, 9, 0, tzinfo=UTC),
            occupied_end=datetime(2027, 1, 12, 9, 30, tzinfo=UTC),
            status=Appointment.Status.CONFIRMED,
            time_zone="Asia/Dubai",
            source=Appointment.Source.DASHBOARD,
            created_at=now,
            updated_at=now,
        )
        self.appt_b = Appointment.objects.create(
            workspace_id=self.ws_b_id,
            service=self.svc_b,
            provider=self.prov_b,
            location=self.loc_b,
            customer=self.cust_b,
            starts_at=datetime(2027, 1, 12, 10, 0, tzinfo=UTC),
            ends_at=datetime(2027, 1, 12, 10, 30, tzinfo=UTC),
            occupied_start=datetime(2027, 1, 12, 10, 0, tzinfo=UTC),
            occupied_end=datetime(2027, 1, 12, 10, 30, tzinfo=UTC),
            status=Appointment.Status.CONFIRMED,
            time_zone="UTC",
            source=Appointment.Source.DASHBOARD,
            created_at=now,
            updated_at=now,
        )

    def _patch(self):
        return patch(
            "apps.booking.api.coordination_views.schedule_coordination_service",
            return_value=self.coord_svc,
        )

    def test_owner_and_scoped_staff_views_and_zero_leakage(self):
        owner_client = Client(HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN="http://127.0.0.1:5173")
        owner_client.cookies["modora_session"] = self.owner_token
        staff_client = Client(HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN="http://127.0.0.1:5173")
        staff_client.cookies["modora_session"] = self.staff_token

        url = (
            f"/v1/schedule_coordination?provider_id={self.prov_a.pk}"
            "&start_date=2027-01-12&end_date=2027-01-12"
        )
        with self._patch():
            owner_resp = owner_client.get(url, headers={"Modora-Workspace": str(self.ws_id)})
            self.assertEqual(owner_resp.status_code, 200)
            self.assertEqual(owner_resp["Cache-Control"], "no-store")
            body = owner_resp.json()
            self.assertEqual(len(body["locations"]), 2)
            self.assertEqual(len(body["opaque_busy_intervals"]), 1)
            self.assertEqual(
                set(body["opaque_busy_intervals"][0].keys()),
                {"occupied_start", "occupied_end", "reason"},
            )
            self.assertEqual(body["opaque_busy_intervals"][0]["reason"], "unavailable")
            self.assertTrue(body["locations"][0]["days"][0]["has_conflict"])
            text = owner_resp.content.decode("utf-8")
            for forbidden in (
                str(self.ws_b_id),
                "Secret WS B",
                str(self.loc_b.pk),
                "Other Tenant Room",
                str(self.prov_b.pk),
                str(self.appt_b.pk),
            ):
                self.assertNotIn(forbidden, text)

            # Scoped B1 receptionist sees ONLY loc1, with both loc2 and WS B opaque!
            staff_resp = staff_client.get(url, headers={"Modora-Workspace": str(self.ws_id)})
            self.assertEqual(staff_resp.status_code, 200)
            s_body = staff_resp.json()
            self.assertEqual(
                [loc["location_id"] for loc in s_body["locations"]], [str(self.loc1.pk)]
            )
            self.assertEqual(len(s_body["opaque_busy_intervals"]), 2)
            s_text = staff_resp.content.decode("utf-8")
            for forbidden in (
                str(self.loc2.pk),
                "Dubai Room Secret",
                str(self.appt2.pk),
                str(self.ws_b_id),
                "Secret WS B",
                str(self.appt_b.pk),
            ):
                self.assertNotIn(forbidden, s_text)

            # Out-of-scope location_id -> 404
            oos = staff_client.get(
                url + f"&location_id={self.loc2.pk}",
                headers={"Modora-Workspace": str(self.ws_id)},
            )
            self.assertEqual(oos.status_code, 404)

            # Invalid range (>7 days) -> 400
            bad = owner_client.get(
                f"/v1/schedule_coordination?provider_id={self.prov_a.pk}"
                "&start_date=2027-01-10&end_date=2027-01-17",
                headers={"Modora-Workspace": str(self.ws_id)},
            )
            self.assertEqual(bad.status_code, 400)

    def test_bearer_read_and_unlink_shared_provider(self):
        issued = credential_management().issue_credential(
            self.owner_token,
            str(self.ws_id),
            "127.0.0.1",
            label="Coord Key",
            scopes=[APPOINTMENTS_READ],
            key="cred-coord-1",
            request_id=None,
        )
        client = Client()
        with self._patch():
            resp = client.get(
                f"/v1/schedule_coordination?provider_id={self.prov_a.pk}"
                "&start_date=2027-01-12&end_date=2027-01-12",
                headers={"Authorization": f"Bearer {issued.secret}"},
                secure=True,
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(len(resp.json()["locations"]), 2)

        # Linked account shares both provider IDs; unlinking clears sharing
        linked, shared_ids = shared_provider_context(self.ws_id, self.prov_a.pk)
        self.assertEqual(linked, self.owner.pk)
        self.assertEqual(set(shared_ids), {self.prov_a.pk, self.prov_b.pk})

        Provider.objects.filter(pk=self.prov_a.pk).update(
            membership_id=None, linked_account_id=None
        )
        linked_after, shared_after = shared_provider_context(self.ws_id, self.prov_a.pk)
        self.assertIsNone(linked_after)
        self.assertEqual(shared_after, (self.prov_a.pk,))

    def test_entitlement_disabled_returns_403(self):
        WorkspaceEntitlement.objects.filter(
            workspace_id=self.ws_id, module_code="appointment_booking"
        ).update(is_enabled=False)
        owner_client = Client(HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN="http://127.0.0.1:5173")
        owner_client.cookies["modora_session"] = self.owner_token
        with self._patch():
            resp = owner_client.get(
                f"/v1/schedule_coordination?provider_id={self.prov_a.pk}"
                "&start_date=2027-01-12&end_date=2027-01-12",
                headers={"Modora-Workspace": str(self.ws_id)},
            )
            self.assertEqual(resp.status_code, 403)
