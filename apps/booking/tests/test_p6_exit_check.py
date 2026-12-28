"""Real PostgreSQL P6 Exit Check tests covering all 3 milestone exit invariants."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID

from cryptography.fernet import Fernet
from django.db import close_old_connections, connection
from django.test import TransactionTestCase
from django.utils import timezone

from apps.booking.application.authority import BookingAuthority, BookingNotFound, BookingSession
from apps.booking.application.availability import AvailabilityQuery, AvailabilityService
from apps.booking.application.coordination import (
    ScheduleCoordinationQuery,
    ScheduleCoordinationService,
)
from apps.booking.application.decisions import DecisionService
from apps.booking.application.rescheduling import RescheduleService
from apps.booking.application.reservations import (
    BookingConflict,
    ReservationCommand,
    ReservationService,
)
from apps.booking.models import Appointment, BookingPolicy
from apps.catalog.infrastructure.locks import PostgresLocks
from apps.catalog.models import Location, Provider, ProviderAssignment, ProviderSchedule, Service
from apps.customers.models import Customer
from apps.integrations.application.idempotency import IdempotencyService
from apps.integrations.models import Event
from apps.workspaces.application.ports import Admission
from apps.workspaces.application.staff import StaffManagementService, StaffSessionActor
from apps.workspaces.infrastructure.staff_delivery import (
    StaffInvitationTokenCipher,
    StaffInvitationTokens,
)
from apps.workspaces.models import Branch, Membership, WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account
from apps.workspaces.tests.helpers import service as workspace_service

TEST_KEY = Fernet.generate_key().decode("ascii")


class _AllowAll:
    def admit(self, *args, **kwargs):
        return Admission(True)


class _NoopBroker:
    def enqueue(self, invitation_id: str):
        pass


class P6ExitCheckTests(TransactionTestCase):
    def setUp(self):
        from apps.identity.bootstrap import session_service

        self.assertEqual(connection.vendor, "postgresql")
        sessions = session_service()
        self.locks = PostgresLocks()
        self.adm = _AllowAll()
        self.authority = BookingAuthority(
            sessions.current_account_id, sessions.locked_account_id, self.adm
        )
        self.staff_svc = StaffManagementService(
            current_account_id=sessions.current_account_id,
            locked_account_id=sessions.locked_account_id,
            locked_booking_account=sessions.locked_booking_account,
            admission=self.adm,
            locks=self.locks,
            tokens=StaffInvitationTokens(),
            token_cipher=StaffInvitationTokenCipher(TEST_KEY),
            broker=_NoopBroker(),
        )
        self.reservations = ReservationService(self.authority, self.locks, IdempotencyService())
        self.decisions = DecisionService(self.authority, self.locks, IdempotencyService())
        self.reschedules = RescheduleService(self.authority, self.locks, IdempotencyService())
        self.availability = AvailabilityService(self.authority)
        self.coordination = ScheduleCoordinationService(self.authority)

        now = timezone.now()
        self.owner_a, self.owner_a_token, _ = make_account()
        self.ws_a = UUID(
            workspace_service()
            .create(self.owner_a_token, "Tenant Alpha", "en", "p6-exit-a", "127.0.0.1", None)
            .body["id"]
        )
        self.owner_b, self.owner_b_token, _ = make_account()
        self.ws_b = UUID(
            workspace_service()
            .create(self.owner_b_token, "Tenant Beta Secret", "en", "p6-exit-b", "127.0.0.1", None)
            .body["id"]
        )
        for ws in (self.ws_a, self.ws_b):
            WorkspaceEntitlement.objects.update_or_create(
                workspace_id=ws,
                module_code="appointment_booking",
                defaults={"is_enabled": True, "unit_limit": None},
            )
            BookingPolicy.objects.create(
                workspace_id=ws,
                buffer_before_minutes=0,
                buffer_after_minutes=0,
                public_booking_enabled=False,
                approval_required=True,
                approval_timeout_minutes=60,
                public_change_cutoff_minutes=60,
                version=1,
                updated_at=now,
            )

        self.owner_a_mem = Membership.objects.get(workspace_id=self.ws_a, user_id=self.owner_a.pk)
        self.shared_mem_b = Membership.objects.create(
            workspace_id=self.ws_b,
            user=self.owner_a,
            role="provider",
            status="active",
            created_at=now,
            updated_at=now,
        )

        # Two branches inside Tenant Alpha
        self.b1 = Branch.objects.create(
            workspace_id=self.ws_a,
            name={"en": "Branch 1"},
            code="b1",
            status="active",
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.b2 = Branch.objects.create(
            workspace_id=self.ws_a,
            name={"en": "Branch 2 Secret"},
            code="b2",
            status="active",
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.recep, self.recep_token, _ = make_account()
        self.recep_mem = Membership.objects.create(
            workspace_id=self.ws_a,
            user=self.recep,
            role="receptionist",
            status="active",
            branch=self.b1,
            created_at=now,
            updated_at=now,
        )

        self.loc_a1 = Location.objects.create(
            workspace_id=self.ws_a,
            name={"en": "Alpha Branch 1"},
            kind="physical",
            time_zone="UTC",
            branch_id=self.b1.pk,
            is_active=True,
            is_public=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.loc_a2 = Location.objects.create(
            workspace_id=self.ws_a,
            name={"en": "Alpha Branch 2 Secret"},
            kind="physical",
            time_zone="UTC",
            branch_id=self.b2.pk,
            is_active=True,
            is_public=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.loc_b = Location.objects.create(
            workspace_id=self.ws_b,
            name={"en": "Beta Secret Room"},
            kind="physical",
            time_zone="UTC",
            is_active=True,
            is_public=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.svc_a = Service.objects.create(
            workspace_id=self.ws_a,
            name={"en": "Alpha Service"},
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
            workspace_id=self.ws_b,
            name={"en": "Beta Secret Service"},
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
            workspace_id=self.ws_a,
            membership_id=self.owner_a_mem.pk,
            linked_account_id=self.owner_a.pk,
            display_name={"en": "Shared Dr Alpha"},
            is_active=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        self.prov_b = Provider.objects.create(
            workspace_id=self.ws_b,
            membership_id=self.shared_mem_b.pk,
            linked_account_id=self.owner_a.pk,
            display_name={"en": "Shared Dr Beta"},
            is_active=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        # Future Tuesday 2027-01-12
        self.target_start = datetime(2027, 1, 12, 10, 0, tzinfo=UTC)
        self.later_start = datetime(2027, 1, 12, 12, 0, tzinfo=UTC)
        for ws, svc, prov, loc in (
            (self.ws_a, self.svc_a, self.prov_a, self.loc_a1),
            (self.ws_a, self.svc_a, self.prov_a, self.loc_a2),
            (self.ws_b, self.svc_b, self.prov_b, self.loc_b),
        ):
            ProviderAssignment.objects.create(
                workspace_id=ws, provider=prov, service=svc, location=loc, created_at=now
            )
            ProviderSchedule.objects.create(
                workspace_id=ws,
                provider=prov,
                location=loc,
                weekly_hours=[{"weekday": 2, "start_minute": 480, "end_minute": 1080}],
                weekly_breaks=[],
                version=1,
                updated_at=now,
            )
        self.cust_a = Customer.objects.create(
            workspace_id=self.ws_a, full_name="Cust Alpha", created_at=now, updated_at=now
        )
        self.cust_b = Customer.objects.create(
            workspace_id=self.ws_b, full_name="Cust Beta", created_at=now, updated_at=now
        )

    def _race(self, fn_a, fn_b):
        barrier = Barrier(2)

        def run(fn):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return fn()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(run, fn_a)
            fb = pool.submit(run, fn_b)
            return fa.result(timeout=20), fb.result(timeout=20)

    def test_exit_check_1_revoke_receptionist_during_use_and_scope(self):
        now = timezone.now()
        appt_a1 = Appointment.objects.create(
            workspace_id=self.ws_a,
            service=self.svc_a,
            provider=self.prov_a,
            location=self.loc_a1,
            customer=self.cust_a,
            starts_at=self.target_start,
            ends_at=self.target_start + timedelta(minutes=30),
            occupied_start=self.target_start,
            occupied_end=self.target_start + timedelta(minutes=30),
            status=Appointment.Status.REQUESTED,
            approval_expires_at=self.target_start - timedelta(hours=1),
            time_zone="UTC",
            source=Appointment.Source.DASHBOARD,
            created_at=now,
            updated_at=now,
        )
        appt_a2 = Appointment.objects.create(
            workspace_id=self.ws_a,
            service=self.svc_a,
            provider=self.prov_a,
            location=self.loc_a2,
            customer=self.cust_a,
            starts_at=self.later_start,
            ends_at=self.later_start + timedelta(minutes=30),
            occupied_start=self.later_start,
            occupied_end=self.later_start + timedelta(minutes=30),
            status=Appointment.Status.REQUESTED,
            approval_expires_at=self.later_start - timedelta(hours=1),
            time_zone="UTC",
            source=Appointment.Source.DASHBOARD,
            created_at=now,
            updated_at=now,
        )
        recep_actor = BookingSession(self.recep_token, "127.0.0.1")
        # Before revocation, out-of-scope Branch 2 is denied with zero events
        with self.assertRaises(BookingNotFound):
            self.decisions.decide(recep_actor, self.ws_a, appt_a2.pk, "confirm", None)
        self.assertEqual(
            Event.objects.filter(workspace_id=self.ws_a, type="appointment.confirmed").count(), 0
        )

        owner_actor = StaffSessionActor(self.owner_a_token, "127.0.0.1")

        def confirm():
            try:
                self.decisions.decide(recep_actor, self.ws_a, appt_a1.pk, "confirm", None)
                return "confirmed"
            except BookingNotFound:
                return "denied"

        def revoke():
            self.staff_svc.revoke_membership(
                owner_actor, self.ws_a, self.recep_mem.pk, idempotency_key="exit-rev-1"
            )
            return "revoked"

        confirm_res, rev_res = self._race(confirm, revoke)
        self.assertEqual(rev_res, "revoked")
        self.assertIn(confirm_res, ("confirmed", "denied"))
        if confirm_res == "denied":
            self.assertEqual(
                Event.objects.filter(workspace_id=self.ws_a, type="appointment.confirmed").count(),
                0,
            )
        # Very next request is immediately denied
        with self.assertRaises(BookingNotFound):
            self.coordination.read(
                recep_actor,
                self.ws_a,
                ScheduleCoordinationQuery(
                    provider_id=self.prov_a.pk,
                    start_date=self.target_start.date(),
                    end_date=self.target_start.date(),
                ),
            )
        with self.assertRaises(BookingNotFound):
            self.decisions.list_appointments(recep_actor, self.ws_a)

    def test_exit_check_2_and_3_shared_provider_cross_tenant_conflict_and_zero_leakage(self):
        actor_a = BookingSession(self.owner_a_token, "127.0.0.1")
        actor_b = BookingSession(self.owner_b_token, "127.0.0.1")

        def book_a():
            try:
                self.reservations.create(
                    actor_a,
                    self.ws_a,
                    ReservationCommand(
                        self.svc_a.pk,
                        self.prov_a.pk,
                        self.loc_a1.pk,
                        self.cust_a.pk,
                        self.target_start,
                    ),
                    None,
                    "exit-book-a",
                )
                return "created"
            except BookingConflict:
                return "conflict"

        def book_b():
            try:
                self.reservations.create(
                    actor_b,
                    self.ws_b,
                    ReservationCommand(
                        self.svc_b.pk,
                        self.prov_b.pk,
                        self.loc_b.pk,
                        self.cust_b.pk,
                        self.target_start,
                    ),
                    None,
                    "exit-book-b",
                )
                return "created"
            except BookingConflict:
                return "conflict"

        res_a, res_b = self._race(book_a, book_b)
        self.assertEqual(sorted([res_a, res_b]), ["conflict", "created"])
        self.assertEqual(Appointment.objects.filter(occupied_start=self.target_start).count(), 1)

        # Losing tenant's availability omits the occupied slot with zero winning-tenant leakage
        loser_ws, loser_actor, loser_svc, loser_prov, loser_loc, loser_cust = (
            (self.ws_b, actor_b, self.svc_b, self.prov_b, self.loc_b, self.cust_b)
            if res_a == "created"
            else (self.ws_a, actor_a, self.svc_a, self.prov_a, self.loc_a1, self.cust_a)
        )
        avail = self.availability.availability(
            loser_actor,
            loser_ws,
            AvailabilityQuery(loser_svc.pk, loser_prov.pk, loser_loc.pk, self.target_start.date()),
        )
        slot_starts = {slot["starts_at"] for slot in avail["slots"]}
        self.assertNotIn("2027-01-12T10:00:00Z", slot_starts)

        # Rescheduling an appointment in the losing tenant onto the winning tenant's slot fails cleanly
        later_outcome = self.reservations.create(
            loser_actor,
            loser_ws,
            ReservationCommand(
                loser_svc.pk, loser_prov.pk, loser_loc.pk, loser_cust.pk, self.later_start
            ),
            None,
            "exit-later",
        )
        later_id = UUID(later_outcome.body["id"])
        with self.assertRaises(BookingConflict):
            self.reschedules.reschedule(
                loser_actor,
                loser_ws,
                later_id,
                self.target_start,
                None,
                idempotency_key="exit-resched-conflict",
            )
        # Original slot preserved intact!
        self.assertEqual(Appointment.objects.get(pk=later_id).starts_at, self.later_start)

        # Verify zero cross-tenant metadata in losing tenant's coordination payload
        coord = self.coordination.read(
            loser_actor,
            loser_ws,
            ScheduleCoordinationQuery(
                provider_id=loser_prov.pk,
                start_date=self.target_start.date(),
                end_date=self.target_start.date(),
            ),
        )
        self.assertEqual(len(coord["opaque_busy_intervals"]), 1)
        self.assertEqual(
            coord["opaque_busy_intervals"][0],
            {
                "occupied_start": "2027-01-12T10:00:00Z",
                "occupied_end": "2027-01-12T10:30:00Z",
                "reason": "unavailable",
            },
        )
