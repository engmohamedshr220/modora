"""Real PostgreSQL TransactionTestCase concurrency tests for P6.01."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import UUID

from cryptography.fernet import Fernet
from django.db import close_old_connections, connection
from django.test import TransactionTestCase

from apps.workspaces.application.permissions import owner_membership_for
from apps.workspaces.application.ports import Admission
from apps.workspaces.application.staff import (
    InvalidStaffTransition,
    StaffConflict,
    StaffManagementService,
    StaffNotFound,
    StaffSessionActor,
)
from apps.workspaces.domain.permissions import WRITE_APPOINTMENTS
from apps.workspaces.infrastructure.locks import PostgresLocks
from apps.workspaces.infrastructure.staff_delivery import (
    StaffInvitationTokenCipher,
    StaffInvitationTokens,
)
from apps.workspaces.models import Membership, StaffInvitation
from apps.workspaces.tests.helpers import make_account
from apps.workspaces.tests.helpers import service as workspace_service

TEST_KEY = Fernet.generate_key().decode("ascii")


class _AllowAll:
    def admit(self, bucket, *, account_id=None, workspace_id=None, source=""):
        return Admission(True)


class _NoopBroker:
    def enqueue(self, invitation_id: str):
        pass


def _build_service():
    from apps.identity.bootstrap import session_service

    sessions = session_service()
    return StaffManagementService(
        current_account_id=sessions.current_account_id,
        locked_account_id=sessions.locked_account_id,
        locked_booking_account=sessions.locked_booking_account,
        admission=_AllowAll(),
        locks=PostgresLocks(),
        tokens=StaffInvitationTokens(),
        token_cipher=StaffInvitationTokenCipher(TEST_KEY),
        broker=_NoopBroker(),
    )


class StaffRevocationConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, "postgresql")
        self.owner, self.owner_token, _ = make_account()
        self.ws_id = UUID(
            workspace_service()
            .create(self.owner_token, "Concurrent Clinic", "en", "k-cc-ws", "127.0.0.1", None)
            .body["id"]
        )
        self.staff_user, self.staff_token, _ = make_account()
        self.staff_own_ws_id = UUID(
            workspace_service()
            .create(self.staff_token, "Staff Own Clinic", "en", "k-cc-own", "127.0.0.1", None)
            .body["id"]
        )
        self.svc = _build_service()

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
            fut_a = pool.submit(wrap, fn_a)
            fut_b = pool.submit(wrap, fn_b)
            return fut_a.result(timeout=15), fut_b.result(timeout=15)

    def test_concurrent_duplicate_invitations_only_one_wins(self):
        actor = StaffSessionActor(self.owner_token, "127.0.0.1")

        def invite(key):
            try:
                self.svc.create_invitation(
                    actor,
                    self.ws_id,
                    email=self.staff_user.email,
                    role="receptionist",
                    idempotency_key=key,
                )
                return "created"
            except StaffConflict:
                return "conflict"

        outcomes = self._run_concurrent(lambda: invite("race-inv-1"), lambda: invite("race-inv-2"))
        self.assertEqual(sorted(outcomes), ["conflict", "created"])
        self.assertEqual(
            StaffInvitation.objects.filter(
                workspace_id=self.ws_id, canonical_email=self.staff_user.canonical_email
            ).count(),
            1,
        )

    def test_concurrent_accept_and_revoke_pending_invitation(self):
        actor = StaffSessionActor(self.owner_token, "127.0.0.1")
        created = self.svc.create_invitation(
            actor,
            self.ws_id,
            email=self.staff_user.email,
            role="receptionist",
            idempotency_key="race-ar-create",
        )
        inv_id = UUID(created.body["id"])
        row = StaffInvitation.objects.get(pk=inv_id)
        token = StaffInvitationTokenCipher(TEST_KEY).reveal(
            str(inv_id), row.canonical_email, row.encrypted_token
        )

        def accept():
            try:
                self.svc.accept_invitation(
                    self.staff_token,
                    "127.0.0.1",
                    invitation_token=token,
                    idempotency_key="race-ar-accept",
                )
                return "accepted"
            except InvalidStaffTransition:
                return "invalid"

        def revoke():
            try:
                self.svc.revoke_invitation(
                    actor, self.ws_id, inv_id, idempotency_key="race-ar-revoke"
                )
                return "revoked"
            except InvalidStaffTransition:
                return "invalid"

        outcomes = self._run_concurrent(accept, revoke)
        self.assertIn("invalid", outcomes)
        self.assertTrue("accepted" in outcomes or "revoked" in outcomes)
        final_status = StaffInvitation.objects.get(pk=inv_id).status
        self.assertIn(final_status, ("accepted", "revoked"))

    def test_concurrent_double_accept_creates_single_membership(self):
        actor = StaffSessionActor(self.owner_token, "127.0.0.1")
        created = self.svc.create_invitation(
            actor,
            self.ws_id,
            email=self.staff_user.email,
            role="receptionist",
            idempotency_key="race-da-create",
        )
        inv_id = UUID(created.body["id"])
        row = StaffInvitation.objects.get(pk=inv_id)
        token = StaffInvitationTokenCipher(TEST_KEY).reveal(
            str(inv_id), row.canonical_email, row.encrypted_token
        )

        def accept(key):
            try:
                self.svc.accept_invitation(
                    self.staff_token,
                    "127.0.0.1",
                    invitation_token=token,
                    idempotency_key=key,
                )
                return "accepted"
            except InvalidStaffTransition:
                return "invalid"

        outcomes = self._run_concurrent(lambda: accept("race-da-1"), lambda: accept("race-da-2"))
        self.assertEqual(sorted(outcomes), ["accepted", "invalid"])
        self.assertEqual(
            Membership.objects.filter(workspace_id=self.ws_id, user_id=self.staff_user.pk).count(),
            1,
        )

    def test_concurrent_revoke_during_staff_authority_check(self):
        from django.db import transaction

        actor = StaffSessionActor(self.owner_token, "127.0.0.1")
        created = self.svc.create_invitation(
            actor,
            self.ws_id,
            email=self.staff_user.email,
            role="receptionist",
            idempotency_key="race-rev-create",
        )
        inv_id = UUID(created.body["id"])
        row = StaffInvitation.objects.get(pk=inv_id)
        token = StaffInvitationTokenCipher(TEST_KEY).reveal(
            str(inv_id), row.canonical_email, row.encrypted_token
        )
        accepted = self.svc.accept_invitation(
            self.staff_token,
            "127.0.0.1",
            invitation_token=token,
            idempotency_key="race-rev-accept",
        )
        membership_id = UUID(accepted.body["membership"]["id"])

        def staff_op():
            with transaction.atomic():
                granted = owner_membership_for(
                    self.staff_user.pk, self.ws_id, WRITE_APPOINTMENTS, lock=True
                )
                return "granted" if granted else "denied"

        def owner_revoke():
            try:
                self.svc.revoke_membership(
                    actor, self.ws_id, membership_id, idempotency_key="race-rev-do"
                )
                return "revoked"
            except StaffNotFound:
                return "not_found"

        staff_res, owner_res = self._run_concurrent(staff_op, owner_revoke)
        self.assertEqual(owner_res, "revoked")
        self.assertIn(staff_res, ("granted", "denied"))

        # Immediately after revocation, authority in target workspace is denied,
        # while staff's own separate workspace remains fully authorized.
        self.assertIsNone(owner_membership_for(self.staff_user.pk, self.ws_id, WRITE_APPOINTMENTS))
        self.assertIsNotNone(
            owner_membership_for(self.staff_user.pk, self.staff_own_ws_id, WRITE_APPOINTMENTS)
        )
