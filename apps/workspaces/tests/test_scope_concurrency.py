"""Real PostgreSQL TransactionTestCase concurrency tests for P6.02 scoping."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

from cryptography.fernet import Fernet
from django.db import close_old_connections, connection, transaction
from django.test import TransactionTestCase

from apps.workspaces.application.organization import (
    OrganizationService,
    OrgConflict,
    OrgSessionActor,
)
from apps.workspaces.application.permissions import resolve_membership_scope
from apps.workspaces.application.ports import Admission
from apps.workspaces.application.staff import (
    InvalidStaffTransition,
    StaffManagementService,
    StaffSessionActor,
    membership_etag,
)
from apps.workspaces.domain.permissions import WRITE_APPOINTMENTS
from apps.workspaces.infrastructure.locks import PostgresLocks
from apps.workspaces.infrastructure.staff_delivery import (
    StaffInvitationTokenCipher,
    StaffInvitationTokens,
)
from apps.workspaces.models import Branch, Department, Membership, StaffInvitation
from apps.workspaces.tests.helpers import make_account
from apps.workspaces.tests.helpers import service as workspace_service

TEST_KEY = Fernet.generate_key().decode("ascii")


class _AllowAll:
    def admit(self, bucket, *args, **kwargs):
        return Admission(True)


class _NoopBroker:
    def enqueue(self, invitation_id: str):
        pass


def _build_services():
    from apps.identity.bootstrap import session_service

    sessions = session_service()
    locks = PostgresLocks()
    adm = _AllowAll()
    org = OrganizationService(
        current_account_id=sessions.current_account_id,
        locked_account_id=sessions.locked_account_id,
        admission=adm,
        locks=locks,
    )
    staff = StaffManagementService(
        current_account_id=sessions.current_account_id,
        locked_account_id=sessions.locked_account_id,
        locked_booking_account=sessions.locked_booking_account,
        admission=adm,
        locks=locks,
        tokens=StaffInvitationTokens(),
        token_cipher=StaffInvitationTokenCipher(TEST_KEY),
        broker=_NoopBroker(),
    )
    return org, staff


class ScopeConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, "postgresql")
        self.owner, self.owner_token, _ = make_account()
        self.ws_id = UUID(
            workspace_service()
            .create(self.owner_token, "Scope Race Clinic", "en", "k-sr-ws", "127.0.0.1", None)
            .body["id"]
        )
        self.staff_user, self.staff_token, _ = make_account()
        self.org_svc, self.staff_svc = _build_services()

    def _run_concurrent(self, fn_a, fn_b):
        barrier = Barrier(2)

        def wrap(fn):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return fn()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(wrap, fn_a)
            fb = pool.submit(wrap, fn_b)
            return fa.result(timeout=15), fb.result(timeout=15)

    def test_concurrent_duplicate_branch_code_only_one_wins(self):
        actor = OrgSessionActor(self.owner_token, "127.0.0.1")

        def create(key):
            try:
                self.org_svc.create_branch(
                    actor,
                    self.ws_id,
                    name={"en": "Cairo"},
                    code="cairo",
                    idempotency_key=key,
                )
                return "created"
            except OrgConflict:
                return "conflict"

        outcomes = self._run_concurrent(lambda: create("b-race-1"), lambda: create("b-race-2"))
        self.assertEqual(sorted(outcomes), ["conflict", "created"])
        self.assertEqual(Branch.objects.filter(workspace_id=self.ws_id, code="cairo").count(), 1)

    def test_concurrent_archive_department_vs_accept_invitation(self):
        org_actor = OrgSessionActor(self.owner_token, "127.0.0.1")
        staff_actor = StaffSessionActor(self.owner_token, "127.0.0.1")
        b = self.org_svc.create_branch(
            org_actor, self.ws_id, name={"en": "B1"}, code="b1", idempotency_key="sr-b1"
        )
        b_id = UUID(b.body["id"])
        d = self.org_svc.create_department(
            org_actor,
            self.ws_id,
            branch_id=b_id,
            name={"en": "D1"},
            code="d1",
            idempotency_key="sr-d1",
        )
        d_id = UUID(d.body["id"])
        inv = self.staff_svc.create_invitation(
            staff_actor,
            self.ws_id,
            email=self.staff_user.email,
            role="receptionist",
            branch_id=b_id,
            department_id=d_id,
            idempotency_key="sr-inv",
        )
        row = StaffInvitation.objects.get(pk=inv.body["id"])
        token = StaffInvitationTokenCipher(TEST_KEY).reveal(
            str(row.pk), row.canonical_email, row.encrypted_token
        )

        def archive():
            self.org_svc.archive_department(org_actor, self.ws_id, d_id, idempotency_key="sr-arch")
            return "archived"

        def accept():
            try:
                self.staff_svc.accept_invitation(
                    self.staff_token,
                    "127.0.0.1",
                    invitation_token=token,
                    idempotency_key="sr-acc",
                )
                return "accepted"
            except InvalidStaffTransition:
                return "rejected"

        arch_res, acc_res = self._run_concurrent(archive, accept)
        self.assertEqual(arch_res, "archived")
        self.assertEqual(Department.objects.get(pk=d_id).status, "archived")
        # Either acceptance was rejected, or if it won the race, its scope now fails closed!
        if acc_res == "accepted":
            self.assertIsNone(
                resolve_membership_scope(self.staff_user.pk, self.ws_id, WRITE_APPOINTMENTS)
            )
        else:
            self.assertFalse(
                Membership.objects.filter(
                    workspace_id=self.ws_id, user_id=self.staff_user.pk
                ).exists()
            )

    def test_concurrent_scope_narrowing_vs_authority_resolution(self):
        org_actor = OrgSessionActor(self.owner_token, "127.0.0.1")
        staff_actor = StaffSessionActor(self.owner_token, "127.0.0.1")
        b1 = UUID(
            self.org_svc.create_branch(
                org_actor, self.ws_id, name={"en": "B1"}, code="b1", idempotency_key="sn-b1"
            ).body["id"]
        )
        b2 = UUID(
            self.org_svc.create_branch(
                org_actor, self.ws_id, name={"en": "B2"}, code="b2", idempotency_key="sn-b2"
            ).body["id"]
        )
        inv = self.staff_svc.create_invitation(
            staff_actor,
            self.ws_id,
            email=self.staff_user.email,
            role="receptionist",
            branch_id=b1,
            idempotency_key="sn-inv",
        )
        row = StaffInvitation.objects.get(pk=inv.body["id"])
        token = StaffInvitationTokenCipher(TEST_KEY).reveal(
            str(row.pk), row.canonical_email, row.encrypted_token
        )
        accepted = self.staff_svc.accept_invitation(
            self.staff_token,
            "127.0.0.1",
            invitation_token=token,
            idempotency_key="scope-narrow-1",
        )
        mem = Membership.objects.get(pk=accepted.body["membership"]["id"])
        etag = membership_etag(mem.pk, mem.updated_at)

        def narrow():
            self.staff_svc.update_membership_scope(
                staff_actor,
                self.ws_id,
                mem.pk,
                patch={"branch_id": str(b2), "department_id": None},
                expected_etag=etag,
                idempotency_key="sn-patch",
            )
            return "narrowed"

        def check_scope():
            with transaction.atomic():
                scope = resolve_membership_scope(
                    self.staff_user.pk, self.ws_id, WRITE_APPOINTMENTS, lock=True
                )
                return scope.branch_id if scope else None

        narrow_res, seen_branch = self._run_concurrent(narrow, check_scope)
        self.assertEqual(narrow_res, "narrowed")
        self.assertIn(seen_branch, (b1, b2))
        final_scope = resolve_membership_scope(self.staff_user.pk, self.ws_id, WRITE_APPOINTMENTS)
        self.assertEqual(final_scope.branch_id, b2)
