"""Real PostgreSQL contention tests for P13 organization scheduling."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time, timedelta
from threading import Barrier
from threading import Event as ThreadEvent
from unittest.mock import patch

from django.db import connection, connections
from django.test import Client, TransactionTestCase
from django.utils import timezone

from apps.booking.application.authority import BookingSession
from apps.booking.application.reservations import ReservationCommand
from apps.booking.application.transfers import TransferService
from apps.booking.models import Appointment, AppointmentWaitlistEntry, FreeBusyGrant
from apps.booking.tests import test_p6_exit_check as p6_fixture
from apps.booking.tests.test_free_busy_sharing import (
    FreeBusySharingConcurrencyTests,
    _enable_modules,
    _headers,
    _make_client,
    _seed_appointment,
    _seed_catalog_subject,
)
from apps.booking.tests.test_reservations import BROWSER, ReservationFixture
from apps.catalog.infrastructure.locks import PostgresLocks
from apps.catalog.models import (
    BookableResource,
    DepartmentProviderAssignment,
    Provider,
    ProviderAssignment,
    ProviderSchedule,
)
from apps.customers.models import Customer
from apps.integrations.application.idempotency import IdempotencyService
from apps.workspaces.models import Branch, Department, Membership, WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account


@BROWSER
class P13WaitlistRaceTests(ReservationFixture, TransactionTestCase):
    def test_two_promotions_cannot_claim_the_same_provider_and_room(self):
        WorkspaceEntitlement.objects.create(
            workspace_id=self.workspace, module_code="resource_management", is_enabled=True
        )
        now = timezone.now()
        room = BookableResource.objects.create(
            workspace_id=self.workspace,
            location=self.location,
            name={"en": "Room"},
            code="room",
            resource_type="room",
            status="active",
            created_at=now,
            updated_at=now,
        )
        body = {
            "customer_id": str(self.customer.pk),
            "service_id": str(self.offering.pk),
            "location_id": str(self.location.pk),
            "preferred_start": self.start.isoformat(),
            "preferred_end": (self.start + timedelta(days=1)).isoformat(),
        }
        second_customer = Customer.objects.create(
            workspace_id=self.workspace,
            full_name="Second synthetic customer",
            created_at=now,
            updated_at=now,
        )
        operator, operator_token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace,
            user=operator,
            role="receptionist",
            status="active",
            created_at=now,
            updated_at=now,
        )
        entries = [
            self.manage("post", "/v1/appointment_waitlist", data=body, key="entry-1"),
            self.manage(
                "post",
                "/v1/appointment_waitlist",
                data={**body, "customer_id": str(second_customer.pk)},
                key="entry-2",
            ),
        ]
        for response in entries:
            self.assertEqual(response.status_code, 201, response.content)
        ids = [response.json()["id"] for response in entries]
        gate = Barrier(2, timeout=10)

        def promote(pair):
            entry_id, token = pair
            connections.close_all()
            try:
                client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
                client.cookies["modora_session"] = token
                csrf = client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
                gate.wait()
                return client.post(
                    f"/v1/appointment_waitlist/{entry_id}/promote",
                    {
                        "provider_id": str(self.provider.pk),
                        "starts_at": self.start.isoformat(),
                        "resource_ids": [str(room.pk)],
                    },
                    content_type="application/json",
                    HTTP_MODORA_WORKSPACE=str(self.workspace),
                    HTTP_ORIGIN="http://localhost",
                    HTTP_X_CSRFTOKEN=csrf,
                    HTTP_IF_MATCH='"v1"',
                    HTTP_IDEMPOTENCY_KEY=f"promote-{entry_id}",
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(promote, zip(ids, (self.token, operator_token), strict=True)))
        self.assertEqual(sorted(response.status_code for response in responses), [200, 409])
        self.assertEqual(
            next(response for response in responses if response.status_code == 409).json()["code"],
            "booking_conflict",
        )
        self.assertEqual(Appointment.objects.filter(workspace_id=self.workspace).count(), 1)
        self.assertEqual(
            AppointmentWaitlistEntry.objects.filter(pk__in=ids, status="promoted").count(), 1
        )
        self.assertEqual(
            AppointmentWaitlistEntry.objects.filter(pk__in=ids, status="waiting").count(), 1
        )


@BROWSER
class P13RoomSnapshotRaceTests(ReservationFixture, TransactionTestCase):
    def test_membership_change_before_occupancy_read_denies_new_booking_data(self):
        from apps.catalog.application.resources import list_active_resources_for_location

        WorkspaceEntitlement.objects.create(
            workspace_id=self.workspace, module_code="resource_management", is_enabled=True
        )
        now = timezone.now()
        visible = Branch.objects.create(
            workspace_id=self.workspace,
            name={"en": "Visible"},
            code="scope-visible",
            created_at=now,
            updated_at=now,
        )
        hidden = Branch.objects.create(
            workspace_id=self.workspace,
            name={"en": "Other"},
            code="scope-other",
            created_at=now,
            updated_at=now,
        )
        staff, token, _ = make_account()
        membership = Membership.objects.create(
            workspace_id=self.workspace,
            user=staff,
            role="receptionist",
            status="active",
            branch=visible,
            created_at=now,
            updated_at=now,
        )
        self.location.branch_id = visible.pk
        self.location.save(update_fields=["branch_id"])
        room = BookableResource.objects.create(
            workspace_id=self.workspace,
            location=self.location,
            branch_id=visible.pk,
            name={"en": "Room"},
            code="scope-room",
            resource_type="room",
            status="active",
            created_at=now,
            updated_at=now,
        )
        url = f"/v1/room_coordination?location_id={self.location.pk}&start_date={self.day.isoformat()}&end_date={self.day.isoformat()}"
        for index, change in enumerate(("reassign", "revoke")):
            membership.branch = visible
            membership.status = "active"
            membership.save(update_fields=["branch", "status"])
            selected, resume = ThreadEvent(), ThreadEvent()

            def pause_after_scope(*args, selected=selected, resume=resume, **kwargs):
                result = list_active_resources_for_location(*args, **kwargs)
                selected.set()
                if not resume.wait(10):
                    raise TimeoutError("scope test did not resume")
                return result

            def read():
                connections.close_all()
                try:
                    client = Client(HTTP_HOST="localhost")
                    client.cookies["modora_session"] = token
                    return client.get(url, HTTP_MODORA_WORKSPACE=str(self.workspace))
                finally:
                    connections.close_all()

            with (
                patch(
                    "apps.booking.application.room_coordination.list_active_resources_for_location",
                    side_effect=pause_after_scope,
                ),
                ThreadPoolExecutor(max_workers=1) as pool,
            ):
                pending = pool.submit(read)
                try:
                    self.assertTrue(selected.wait(10))
                    if change == "reassign":
                        membership.branch = hidden
                        membership.save(update_fields=["branch"])
                    else:
                        membership.status = "revoked"
                        membership.save(update_fields=["status"])
                    created = self.reserve(
                        key=f"scope-change-{index}",
                        starts_at=(self.start + timedelta(minutes=30 * index)).isoformat(),
                        resource_ids=[str(room.pk)],
                    )
                    self.assertEqual(created.status_code, 201, created.content)
                finally:
                    resume.set()
                self.assertEqual(pending.result(timeout=15).status_code, 404)

    def test_room_query_rechecks_current_location_and_resource_scope(self):
        from apps.catalog.application.resources import list_active_resources_for_location

        WorkspaceEntitlement.objects.create(
            workspace_id=self.workspace, module_code="resource_management", is_enabled=True
        )
        now = timezone.now()
        branch1 = Branch.objects.create(
            workspace_id=self.workspace,
            name={"en": "Visible"},
            code="visible",
            created_at=now,
            updated_at=now,
        )
        branch2 = Branch.objects.create(
            workspace_id=self.workspace,
            name={"en": "Hidden"},
            code="hidden",
            created_at=now,
            updated_at=now,
        )
        staff, token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace,
            user=staff,
            role="receptionist",
            status="active",
            branch=branch1,
            created_at=now,
            updated_at=now,
        )
        self.location.branch_id = branch1.pk
        self.location.save(update_fields=["branch_id"])
        room = BookableResource.objects.create(
            workspace_id=self.workspace,
            location=self.location,
            branch_id=branch1.pk,
            name={"en": "Room"},
            code="room",
            resource_type="room",
            status="active",
            created_at=now,
            updated_at=now,
        )
        original = self.reserve(resource_ids=[str(room.pk)])
        self.assertEqual(original.status_code, 201, original.content)

        def move_after_initial_scope(*args, **kwargs):
            selected = list_active_resources_for_location(*args, **kwargs)
            self.location.branch_id = branch2.pk
            self.location.save(update_fields=["branch_id"])
            room.branch_id = branch2.pk
            room.save(update_fields=["branch_id"])
            return selected

        client = Client(HTTP_HOST="localhost")
        client.cookies["modora_session"] = token
        date = self.day.isoformat()
        url = f"/v1/room_coordination?location_id={self.location.pk}&start_date={date}&end_date={date}"
        with patch(
            "apps.booking.application.room_coordination.list_active_resources_for_location",
            side_effect=move_after_initial_scope,
        ):
            response = client.get(url, HTTP_MODORA_WORKSPACE=str(self.workspace))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["rooms"][0]["appointments"], [])

    def test_room_read_does_not_mix_transfer_snapshots(self):
        WorkspaceEntitlement.objects.create(
            workspace_id=self.workspace, module_code="resource_management", is_enabled=True
        )
        now = timezone.now()
        rooms = [
            BookableResource.objects.create(
                workspace_id=self.workspace,
                location=self.location,
                name={"en": f"Room {number}"},
                code=f"room-{number}",
                resource_type="room",
                status="active",
                created_at=now,
                updated_at=now,
            )
            for number in (1, 2)
        ]
        reservation = self.reserve(resource_ids=[str(rooms[0].pk)])
        self.assertEqual(reservation.status_code, 201, reservation.content)
        appointment_id = reservation.json()["id"]
        started, resume = ThreadEvent(), ThreadEvent()
        date = self.day.isoformat()
        url = f"/v1/room_coordination?location_id={self.location.pk}&start_date={date}&end_date={date}"

        def reader():
            connections.close_all()
            try:
                client = Client(HTTP_HOST="localhost")
                client.cookies["modora_session"] = self.token

                def pause_after_snapshot(execute, sql, params, many, context):
                    result = execute(sql, params, many, context)
                    if (
                        '"booking_appointmentresource"' in sql.lower()
                        and 'join "booking_appointment"' in sql.lower()
                    ):
                        started.set()
                        if not resume.wait(10):
                            raise TimeoutError("room reader did not resume")
                    return result

                with connection.execute_wrapper(pause_after_snapshot):
                    return client.get(url, HTTP_MODORA_WORKSPACE=str(self.workspace))
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(reader)
            try:
                self.assertTrue(started.wait(10))
                transferred = self.manage(
                    "post",
                    f"/v1/appointments/{appointment_id}/transfer",
                    data={
                        "provider_id": str(self.provider.pk),
                        "location_id": str(self.location.pk),
                        "starts_at": self.start.isoformat(),
                        "resource_ids": [str(rooms[1].pk)],
                    },
                )
                self.assertEqual(transferred.status_code, 200, transferred.content)
            finally:
                resume.set()
            before = pending.result(timeout=15)
        self.assertEqual(before.status_code, 200, before.content)
        old = {room["resource_id"]: room["appointments"] for room in before.json()["rooms"]}
        self.assertEqual([row["id"] for row in old[str(rooms[0].pk)]], [appointment_id])
        self.assertEqual(old[str(rooms[1].pk)], [])
        after = self.manage("get", url)
        self.assertEqual(after.status_code, 200, after.content)
        new = {room["resource_id"]: room["appointments"] for room in after.json()["rooms"]}
        self.assertEqual(new[str(rooms[0].pk)], [])
        self.assertEqual([row["id"] for row in new[str(rooms[1].pk)]], [appointment_id])


@BROWSER
class P13CrossWorkspaceRaceTests(p6_fixture.P6ExitCheckTests):
    # The P6 suite is run separately; do not inherit its fixed-date test cases.
    test_exit_check_1_revoke_receptionist_during_use_and_scope = None
    test_exit_check_2_and_3_shared_provider_cross_tenant_conflict_and_zero_leakage = None

    def test_transfer_acquires_two_shared_provider_locks_in_sorted_order(self):
        now = timezone.now()
        day = now.date() + timedelta(days=(1 - now.weekday()) % 7 + 7)
        original_start = datetime.combine(day, time(10), tzinfo=UTC)
        target_start = datetime.combine(day, time(12), tzinfo=UTC)
        second_account, _, _ = make_account()
        membership = Membership.objects.create(
            workspace_id=self.ws_a,
            user=second_account,
            role="provider",
            status="active",
            created_at=now,
            updated_at=now,
        )
        provider = Provider.objects.create(
            workspace_id=self.ws_a,
            membership_id=membership.pk,
            linked_account_id=second_account.pk,
            display_name={"en": "Second shared provider"},
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        ProviderAssignment.objects.create(
            workspace_id=self.ws_a,
            provider=provider,
            service=self.svc_a,
            location=self.loc_a1,
            created_at=now,
        )
        ProviderSchedule.objects.create(
            workspace_id=self.ws_a,
            provider=provider,
            location=self.loc_a1,
            weekly_hours=[{"weekday": 2, "start_minute": 480, "end_minute": 1080}],
            weekly_breaks=[],
            updated_at=now,
        )
        actor = BookingSession(self.owner_a_token, "127.0.0.1")
        original = self.reservations.create(
            actor,
            self.ws_a,
            ReservationCommand(
                self.svc_a.pk, self.prov_a.pk, self.loc_a1.pk, self.cust_a.pk, original_start
            ),
            None,
            "two-provider-source",
        )

        class RecordingLocks(PostgresLocks):
            def __init__(self):
                self.accounts = []

            def lock_shared_provider(self, account_id):
                self.accounts.append(account_id)
                return super().lock_shared_provider(account_id)

        locks = RecordingLocks()
        result = TransferService(self.authority, locks, IdempotencyService()).transfer(
            actor,
            self.ws_a,
            original.body["id"],
            {
                "provider_id": str(provider.pk),
                "location_id": str(self.loc_a1.pk),
                "starts_at": target_start.isoformat(),
            },
            None,
            idempotency_key="two-provider-transfer",
        )
        self.assertEqual(result.status, 200)
        self.assertEqual(locks.accounts, sorted((self.owner_a.pk, second_account.pk), key=str))

    def test_transfer_races_partner_reservation_without_losing_original(self):
        now = timezone.now()
        day = now.date() + timedelta(days=(1 - now.weekday()) % 7 + 7)
        self.target_start = datetime.combine(day, time(10), tzinfo=UTC)
        self.later_start = datetime.combine(day, time(12), tzinfo=UTC)
        branch_b = Branch.objects.create(
            workspace_id=self.ws_b,
            name={"en": "Partner branch"},
            code="partner",
            created_at=now,
            updated_at=now,
        )
        department_a = Department.objects.create(
            workspace_id=self.ws_a,
            branch=self.b1,
            name={"en": "Alpha department"},
            code="alpha",
            created_at=now,
            updated_at=now,
        )
        department_b = Department.objects.create(
            workspace_id=self.ws_b,
            branch=branch_b,
            name={"en": "Partner department"},
            code="partner",
            created_at=now,
            updated_at=now,
        )
        for workspace, provider, branch, department in (
            (self.ws_a, self.prov_a, self.b1, department_a),
            (self.ws_b, self.prov_b, branch_b, department_b),
        ):
            DepartmentProviderAssignment.objects.create(
                workspace_id=workspace,
                provider=provider,
                branch_id=branch.pk,
                department_id=department.pk,
                created_at=now,
                updated_at=now,
            )
        self.loc_a1.department_id = department_a.pk
        self.loc_a1.save(update_fields=["department_id"])
        self.loc_b.branch_id, self.loc_b.department_id = branch_b.pk, department_b.pk
        self.loc_b.save(update_fields=["branch_id", "department_id"])
        for source, target, provider in (
            (self.ws_a, self.ws_b, self.prov_a),
            (self.ws_b, self.ws_a, self.prov_b),
        ):
            FreeBusyGrant.objects.create(
                source_workspace_id=source,
                target_workspace_id=target,
                provider_id=provider.pk,
                status="active",
                accepted_at=now,
                created_at=now,
                updated_at=now,
            )
        actor_a = BookingSession(self.owner_a_token, "127.0.0.1")
        original = self.reservations.create(
            actor_a,
            self.ws_a,
            ReservationCommand(
                self.svc_a.pk, self.prov_a.pk, self.loc_a1.pk, self.cust_a.pk, self.later_start
            ),
            None,
            "p13-original",
        )
        appointment_id = original.body["id"]
        transfers = TransferService(self.authority, self.locks, IdempotencyService())
        body_a = {
            "provider_id": str(self.prov_a.pk),
            "location_id": str(self.loc_a1.pk),
            "starts_at": self.target_start.isoformat(),
        }
        body_b = {
            "provider_id": str(self.prov_b.pk),
            "location_id": str(self.loc_b.pk),
            "service_id": str(self.svc_b.pk),
            "customer_id": str(self.cust_b.pk),
            "starts_at": self.target_start.isoformat(),
        }

        def call(which, language="en"):
            client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
            client.cookies["modora_session"] = (
                self.owner_a_token if which == "transfer" else self.owner_b_token
            )
            csrf = client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            path = (
                f"/v1/appointments/{appointment_id}/transfer"
                if which == "transfer"
                else "/v1/appointments"
            )
            return client.post(
                path,
                body_a if which == "transfer" else body_b,
                content_type="application/json",
                HTTP_ORIGIN="http://localhost",
                HTTP_X_CSRFTOKEN=csrf,
                HTTP_MODORA_WORKSPACE=str(self.ws_a if which == "transfer" else self.ws_b),
                HTTP_IDEMPOTENCY_KEY="p13-" + which,
                HTTP_ACCEPT_LANGUAGE=language,
            )

        with (
            patch(
                "apps.booking.api.org_coordination_views.transfer_service", return_value=transfers
            ),
            patch(
                "apps.booking.api.reservation_views.reservation_service",
                return_value=self.reservations,
            ),
        ):
            transfer_result, booking_result = self._race(
                lambda: call("transfer"), lambda: call("reserve")
            )
            self.assertEqual(
                sorted([transfer_result.status_code, booking_result.status_code]),
                [200, 409] if transfer_result.status_code == 200 else [201, 409],
            )
            loser = "transfer" if transfer_result.status_code == 409 else "reserve"
            winner_ids = (
                (
                    self.ws_b,
                    self.cust_b.pk,
                    self.svc_b.pk,
                    self.loc_b.pk,
                    self.prov_b.pk,
                    booking_result.json()["id"],
                )
                if loser == "transfer"
                else (
                    self.ws_a,
                    self.cust_a.pk,
                    self.svc_a.pk,
                    self.loc_a1.pk,
                    self.prov_a.pk,
                    appointment_id,
                )
            )
            for language in ("en", "ar"):
                response = call(loser, language)
                self.assertEqual(response.status_code, 409, response.content)
                self.assertEqual(response.json()["code"], "booking_conflict")
                for secret in winner_ids:
                    self.assertNotIn(str(secret), response.content.decode())
            self.assertEqual(Appointment.objects.filter(starts_at=self.target_start).count(), 1)
            if loser == "transfer":
                self.assertEqual(
                    Appointment.objects.get(pk=appointment_id).starts_at, self.later_start
                )


class P13GrantRevocationRaceTests(FreeBusySharingConcurrencyTests):
    def test_room_and_free_busy_queries_around_revocation(self):
        tok_a, ws_a, _, tok_b, ws_b = self._setup_pair()
        _enable_modules(ws_b, resources=True)
        loc_a, svc_a, prov_a, room_a = _seed_catalog_subject(ws_a)
        loc_b, _, _, _ = _seed_catalog_subject(ws_b)
        from django.utils import timezone

        now = timezone.now()
        _seed_appointment(
            ws_a, loc_a, svc_a, prov_a, now, now + timedelta(minutes=30), resource=room_a
        )
        grant = FreeBusyGrant.objects.create(
            source_workspace_id=ws_a,
            target_workspace_id=ws_b,
            resource_id=room_a.pk,
            status="active",
            accepted_at=now,
            version=2,
            created_at=now,
            updated_at=now,
        )
        day = now.date().isoformat()
        room_url = f"/v1/room_coordination?location_id={loc_b.pk}&grant_id={grant.pk}&start_date={day}&end_date={day}"
        busy_url = (
            f"/v1/cross_workspace_free_busy?grant_id={grant.pk}&start_date={day}&end_date={day}"
        )
        client_b = _make_client(tok_b)
        initial = client_b.get(room_url, HTTP_MODORA_WORKSPACE=ws_b)
        self.assertEqual(initial.status_code, 200, initial.content)
        interval = initial.json()["opaque_partner_busy_intervals"][0]
        self.assertEqual(set(interval), {"occupied_start", "occupied_end", "reason"})
        for private in (str(ws_a), str(room_a.pk), str(prov_a.pk), "SECRET-PATIENT-ALI"):
            self.assertNotIn(private, initial.content.decode())
        gate = Barrier(3, timeout=10)

        def execute(kind):
            connections.close_all()
            try:
                client = _make_client(tok_a if kind == "revoke" else tok_b)
                headers = _headers(client, ws_a, if_match='"v2"') if kind == "revoke" else {}
                gate.wait()
                if kind == "revoke":
                    return client.post(
                        f"/v1/free_busy_grants/{grant.pk}/revoke",
                        data={},
                        content_type="application/json",
                        **headers,
                    )
                url = room_url if kind == "room" else busy_url
                return client.get(url, HTTP_MODORA_WORKSPACE=ws_b)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=3) as pool:
            revoked, concurrent, concurrent_busy = list(
                pool.map(execute, ("revoke", "room", "busy"))
            )
        self.assertEqual(revoked.status_code, 200)
        self.assertIn(concurrent.status_code, (200, 404))
        self.assertIn(concurrent_busy.status_code, (200, 404))
        for response, field in (
            (concurrent, "opaque_partner_busy_intervals"),
            (concurrent_busy, "opaque_busy_intervals"),
        ):
            if response.status_code == 200:
                for interval in response.json()[field]:
                    self.assertEqual(set(interval), {"occupied_start", "occupied_end", "reason"})
                self.assertNotIn("SECRET-PATIENT-ALI", response.content.decode())
        self.assertEqual(client_b.get(room_url, HTTP_MODORA_WORKSPACE=ws_b).status_code, 404)
        self.assertEqual(client_b.get(busy_url, HTTP_MODORA_WORKSPACE=ws_b).status_code, 404)
