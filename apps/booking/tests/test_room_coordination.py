"""PostgreSQL-backed room coordination and scope coverage."""

from datetime import timedelta
from unittest.mock import Mock, patch

from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.booking.application.authority import BookingNotFound, BookingSession
from apps.booking.application.free_busy import CrossWorkspaceFreeBusyQuery, FreeBusyService
from apps.booking.application.room_coordination import RoomCoordinationService
from apps.booking.application.transfers import TransferService
from apps.booking.application.waitlist import WaitlistService
from apps.booking.models import (
    Appointment,
    AppointmentResource,
    AppointmentWaitlistEntry,
    FreeBusyGrant,
)
from apps.booking.tests.test_schedule_coordination import ScheduleCoordinationApiTests
from apps.catalog.infrastructure.locks import PostgresLocks
from apps.catalog.models import BookableResource
from apps.integrations.application.idempotency import IdempotencyService
from apps.integrations.bootstrap import credential_management
from apps.workspaces.models import WorkspaceEntitlement


class RoomCoordinationApiTests(ScheduleCoordinationApiTests):
    def setUp(self):
        super().setUp()
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=self.ws_id,
            module_code="resource_management",
            defaults={"is_enabled": True, "unit_limit": None},
        )
        now = timezone.now()
        self.room = BookableResource.objects.create(
            workspace_id=self.ws_id,
            location=self.loc1,
            code="room-1",
            resource_type="room",
            name={"en": "Room"},
            status="active",
            branch_id=self.b1.pk,
            created_at=now,
            updated_at=now,
        )
        AppointmentResource.objects.create(
            workspace_id=self.ws_id, appointment=self.appt1, resource_id=self.room.pk
        )
        self.room_service = RoomCoordinationService(self.authority)

    def test_room_occupancy_and_out_of_scope(self):
        client = Client(HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN="http://127.0.0.1:5173")
        client.cookies["modora_session"] = self.staff_token
        url = f"/v1/room_coordination?location_id={self.loc1.pk}&start_date=2027-01-12&end_date=2027-01-12"
        with patch(
            "apps.booking.api.room_coordination_views.room_coordination_service",
            return_value=self.room_service,
        ):
            response = client.get(url, headers={"Modora-Workspace": str(self.ws_id)})
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response["Cache-Control"], "no-store")
            self.assertEqual(
                response.json()["rooms"][0]["appointments"][0]["id"], str(self.appt1.pk)
            )
            other = client.get(
                url.replace(str(self.loc1.pk), str(self.loc2.pk)),
                headers={"Modora-Workspace": str(self.ws_id)},
            )
            self.assertEqual(other.status_code, 404)

    def test_room_view_requires_resource_entitlement(self):
        WorkspaceEntitlement.objects.filter(
            workspace_id=self.ws_id, module_code="resource_management"
        ).update(is_enabled=False)
        client = Client(HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN="http://127.0.0.1:5173")
        client.cookies["modora_session"] = self.owner_token
        url = f"/v1/room_coordination?location_id={self.loc1.pk}&start_date=2027-01-12&end_date=2027-01-12"
        with patch(
            "apps.booking.api.room_coordination_views.room_coordination_service",
            return_value=self.room_service,
        ):
            response = client.get(url, headers={"Modora-Workspace": str(self.ws_id)})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "entitlement_required")

    def test_room_view_bearer_access(self):
        issued = credential_management().issue_credential(
            self.owner_token,
            str(self.ws_id),
            "127.0.0.1",
            label="Room reader",
            scopes=["appointments:read"],
            key="room-reader",
            request_id=None,
        )
        url = f"/v1/room_coordination?location_id={self.loc1.pk}&start_date=2027-01-12&end_date=2027-01-12"
        with patch(
            "apps.booking.api.room_coordination_views.room_coordination_service",
            return_value=self.room_service,
        ):
            response = Client().get(
                url, headers={"Authorization": f"Bearer {issued.secret}"}, secure=True
            )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["rooms"][0]["resource_id"], str(self.room.pk))

    def test_room_limit_fails_without_partial_result(self):
        now = timezone.now()
        BookableResource.objects.bulk_create(
            [
                BookableResource(
                    workspace_id=self.ws_id,
                    location=self.loc1,
                    code=f"r-{i}",
                    resource_type="room",
                    name={"en": "Room"},
                    status="active",
                    branch_id=self.b1.pk,
                    created_at=now,
                    updated_at=now,
                )
                for i in range(100)
            ]
        )
        client = Client(HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN="http://127.0.0.1:5173")
        client.cookies["modora_session"] = self.owner_token
        url = f"/v1/room_coordination?location_id={self.loc1.pk}&start_date=2027-01-12&end_date=2027-01-12"
        with patch(
            "apps.booking.api.room_coordination_views.room_coordination_service",
            return_value=self.room_service,
        ):
            response = client.get(url, headers={"Modora-Workspace": str(self.ws_id)})
            self.assertEqual(response.status_code, 400, response.content)
            self.assertNotIn("rooms", response.json())
            narrowed = client.get(
                url + f"&resource_id={self.room.pk}", headers={"Modora-Workspace": str(self.ws_id)}
            )
            self.assertEqual(narrowed.status_code, 200, narrowed.content)
            self.assertEqual(len(narrowed.json()["rooms"]), 1)

    def test_room_occupancy_query_count_is_constant(self):
        client = Client(HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN="http://127.0.0.1:5173")
        client.cookies["modora_session"] = self.owner_token
        url = f"/v1/room_coordination?location_id={self.loc1.pk}&start_date=2027-01-12&end_date=2027-01-12"
        with patch(
            "apps.booking.api.room_coordination_views.room_coordination_service",
            return_value=self.room_service,
        ):
            with CaptureQueriesContext(connection) as baseline:
                response = client.get(url, headers={"Modora-Workspace": str(self.ws_id)})
            self.assertEqual(response.status_code, 200)
            occupancy = [
                q["sql"].lower()
                for q in baseline
                if '"booking_appointmentresource"' in q["sql"].lower()
            ]
            self.assertEqual(len(occupancy), 1)
            self.assertIn('join "booking_appointment"', occupancy[0])
            now = timezone.now()
            BookableResource.objects.bulk_create(
                [
                    BookableResource(
                        workspace_id=self.ws_id,
                        location=self.loc1,
                        code=f"extra-{i}",
                        resource_type="room",
                        name={"en": "Room"},
                        status="active",
                        branch_id=self.b1.pk,
                        created_at=now,
                        updated_at=now,
                    )
                    for i in range(10)
                ]
            )
            with CaptureQueriesContext(connection) as enlarged:
                response = client.get(url, headers={"Modora-Workspace": str(self.ws_id)})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(baseline), len(enlarged))

    def test_partner_intervals_are_opaque_and_revocation_is_enforced(self):
        now = timezone.now()
        partner_room = BookableResource.objects.create(
            workspace_id=self.ws_b_id,
            location=self.loc_b,
            code="secret-room",
            resource_type="room",
            name={"en": "Secret room"},
            status="active",
            created_at=now,
            updated_at=now,
        )
        AppointmentResource.objects.create(
            workspace_id=self.ws_b_id, appointment=self.appt_b, resource_id=partner_room.pk
        )
        grant = FreeBusyGrant.objects.create(
            source_workspace_id=self.ws_b_id,
            target_workspace_id=self.ws_id,
            resource_id=partner_room.pk,
            status="active",
            created_at=now,
            updated_at=now,
        )
        client = Client(HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN="http://127.0.0.1:5173")
        client.cookies["modora_session"] = self.owner_token
        url = (
            f"/v1/room_coordination?location_id={self.loc1.pk}&grant_id={grant.pk}"
            "&start_date=2027-01-12&end_date=2027-01-12"
        )
        with patch(
            "apps.booking.api.room_coordination_views.room_coordination_service",
            return_value=self.room_service,
        ):
            response = client.get(url, headers={"Modora-Workspace": str(self.ws_id)})
            self.assertEqual(response.status_code, 200, response.content)
            interval = response.json()["opaque_partner_busy_intervals"][0]
            self.assertEqual(set(interval), {"occupied_start", "occupied_end", "reason"})
            self.assertEqual(interval["reason"], "unavailable")
            for secret in (
                str(self.ws_b_id),
                str(self.appt_b.pk),
                str(partner_room.pk),
                "Secret room",
            ):
                self.assertNotIn(secret, response.content.decode())
            grant.status = "revoked"
            grant.save(update_fields=["status"])
            self.assertEqual(
                client.get(url, headers={"Modora-Workspace": str(self.ws_id)}).status_code, 404
            )

    def test_grant_expiry_during_both_reads_is_denied(self):
        now = timezone.now()
        partner_room = BookableResource.objects.create(
            workspace_id=self.ws_b_id,
            location=self.loc_b,
            code="expiring-room",
            resource_type="room",
            name={"en": "Partner room"},
            status="active",
            created_at=now,
            updated_at=now,
        )
        room_grant = FreeBusyGrant.objects.create(
            source_workspace_id=self.ws_b_id,
            target_workspace_id=self.ws_id,
            resource_id=partner_room.pk,
            status="active",
            expires_at=now + timedelta(seconds=1),
            created_at=now,
            updated_at=now,
        )
        self.room_service.clock = Mock(side_effect=[now, now, now + timedelta(seconds=2)])
        client = Client(HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN="http://127.0.0.1:5173")
        client.cookies["modora_session"] = self.owner_token
        url = f"/v1/room_coordination?location_id={self.loc1.pk}&grant_id={room_grant.pk}&start_date=2027-01-12&end_date=2027-01-12"
        with patch(
            "apps.booking.api.room_coordination_views.room_coordination_service",
            return_value=self.room_service,
        ):
            self.assertEqual(
                client.get(url, headers={"Modora-Workspace": str(self.ws_id)}).status_code, 404
            )
        provider_grant = FreeBusyGrant.objects.create(
            source_workspace_id=self.ws_b_id,
            target_workspace_id=self.ws_id,
            provider_id=self.prov_b.pk,
            status="active",
            expires_at=now + timedelta(seconds=1),
            created_at=now,
            updated_at=now,
        )
        service = FreeBusyService(
            self.authority,
            PostgresLocks(),
            IdempotencyService(),
            clock=Mock(side_effect=[now, now + timedelta(seconds=2)]),
        )
        with self.assertRaises(BookingNotFound):
            service.query_free_busy(
                BookingSession(self.owner_token, "127.0.0.1"),
                self.ws_id,
                CrossWorkspaceFreeBusyQuery(provider_grant.pk, now.date(), now.date()),
            )

    def test_overlapping_partner_rows_do_not_disclose_raw_count(self):
        now = timezone.now()
        partner_room = BookableResource.objects.create(
            workspace_id=self.ws_b_id,
            location=self.loc_b,
            code="high-volume",
            resource_type="room",
            name={"en": "Partner room"},
            status="active",
            created_at=now,
            updated_at=now,
        )
        rows = [
            Appointment(
                workspace_id=self.ws_b_id,
                location=self.loc_b,
                service=self.svc_b,
                provider=self.prov_b,
                customer=self.cust_b,
                starts_at=self.appt_b.starts_at,
                ends_at=self.appt_b.ends_at,
                occupied_start=self.appt_b.occupied_start,
                occupied_end=self.appt_b.occupied_end,
                status="confirmed",
                created_at=now,
                updated_at=now,
            )
            for _ in range(1001)
        ]
        Appointment.objects.bulk_create(rows)
        AppointmentResource.objects.bulk_create(
            [
                AppointmentResource(
                    workspace_id=self.ws_b_id, appointment=row, resource_id=partner_room.pk
                )
                for row in rows
            ]
        )
        grant = FreeBusyGrant.objects.create(
            source_workspace_id=self.ws_b_id,
            target_workspace_id=self.ws_id,
            resource_id=partner_room.pk,
            status="active",
            created_at=now,
            updated_at=now,
        )
        client = Client(HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN="http://127.0.0.1:5173")
        client.cookies["modora_session"] = self.owner_token
        url = f"/v1/room_coordination?location_id={self.loc1.pk}&grant_id={grant.pk}&start_date=2027-01-12&end_date=2027-01-12"
        with patch(
            "apps.booking.api.room_coordination_views.room_coordination_service",
            return_value=self.room_service,
        ):
            response = client.get(url, headers={"Modora-Workspace": str(self.ws_id)})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(len(response.json()["opaque_partner_busy_intervals"]), 1)

    def test_waitlist_location_move_revokes_old_scope(self):
        now = timezone.now()

        entry = AppointmentWaitlistEntry.objects.create(
            workspace_id=self.ws_id,
            customer_id=self.cust_a.pk,
            service_id=self.svc_a.pk,
            location_id=self.loc1.pk,
            branch_id=self.b1.pk,
            preferred_start=now,
            preferred_end=now + timedelta(hours=1),
            created_at=now,
            updated_at=now,
        )
        client = Client(HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN="http://127.0.0.1:5173")
        client.cookies["modora_session"] = self.staff_token
        service = WaitlistService(self.authority, PostgresLocks(), IdempotencyService())
        with patch(
            "apps.booking.api.org_coordination_views.waitlist_service", return_value=service
        ):
            url = f"/v1/appointment_waitlist/{entry.pk}"
            self.assertEqual(
                client.get(url, headers={"Modora-Workspace": str(self.ws_id)}).status_code, 200
            )
            self.loc1.branch_id = self.b2.pk
            self.loc1.save(update_fields=["branch_id"])
            self.assertEqual(
                client.get(url, headers={"Modora-Workspace": str(self.ws_id)}).status_code, 404
            )
            response = client.get(
                "/v1/appointment_waitlist", headers={"Modora-Workspace": str(self.ws_id)}
            )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["results"], [])

    def test_idempotent_replay_rechecks_current_scope(self):
        actor = BookingSession(self.staff_token, "127.0.0.1")
        waitlist = WaitlistService(self.authority, PostgresLocks(), IdempotencyService())
        start = timezone.now().replace(hour=8, minute=0, second=0, microsecond=0)
        start += timedelta(days=(1 - start.weekday()) % 7 + 7)
        self.appt1.starts_at = self.appt1.occupied_start = start
        self.appt1.ends_at = self.appt1.occupied_end = start + timedelta(minutes=30)
        self.appt1.save(update_fields=["starts_at", "ends_at", "occupied_start", "occupied_end"])
        body = {
            "customer_id": str(self.cust_a.pk),
            "service_id": str(self.svc_a.pk),
            "location_id": str(self.loc1.pk),
            "preferred_start": start.isoformat(),
            "preferred_end": (start + timedelta(days=1)).isoformat(),
        }
        first = waitlist.create_entry(actor, self.ws_id, body, None, idempotency_key="scope-wait")
        self.assertEqual(first.status, 201)
        transfer = TransferService(self.authority, PostgresLocks(), IdempotencyService())
        target = {
            "provider_id": str(self.prov_a.pk),
            "location_id": str(self.loc1.pk),
            "starts_at": (start + timedelta(minutes=30)).isoformat(),
        }
        result = transfer.transfer(
            actor, self.ws_id, self.appt1.pk, target, None, idempotency_key="scope-transfer"
        )
        self.assertEqual(result.status, 200)
        self.staff_mem.branch = self.b2
        self.staff_mem.save(update_fields=["branch"])
        with self.assertRaises(BookingNotFound):
            waitlist.create_entry(actor, self.ws_id, body, None, idempotency_key="scope-wait")
        with self.assertRaises(BookingNotFound):
            transfer.transfer(
                actor, self.ws_id, self.appt1.pk, target, None, idempotency_key="scope-transfer"
            )

    def test_transfer_requires_both_source_and_destination_scope(self):
        actor = BookingSession(self.staff_token, "127.0.0.1")
        transfer = TransferService(self.authority, PostgresLocks(), IdempotencyService())
        body = {
            "provider_id": str(self.prov_a.pk),
            "location_id": str(self.loc2.pk),
            "starts_at": (self.appt1.starts_at + timedelta(minutes=30)).isoformat(),
        }
        with self.assertRaises(BookingNotFound):
            transfer.transfer(actor, self.ws_id, self.appt1.pk, body, None)
        body["location_id"] = str(self.loc1.pk)
        with self.assertRaises(BookingNotFound):
            transfer.transfer(actor, self.ws_id, self.appt2.pk, body, None)
