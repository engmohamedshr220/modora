"""Lock-free delivery, retry backoff, suppression, and sweep tests for staff invitations."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from cryptography.fernet import Fernet
from django.db import connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone

from apps.workspaces.application.ports import Admission
from apps.workspaces.application.staff import StaffManagementService, StaffSessionActor
from apps.workspaces.application.staff_delivery import (
    StaffInvitationDeliveryService,
    StaffMailDeliveryFailed,
)
from apps.workspaces.infrastructure.locks import PostgresLocks
from apps.workspaces.infrastructure.staff_delivery import (
    StaffInvitationTokenCipher,
    StaffInvitationTokens,
)
from apps.workspaces.models import StaffInvitation
from apps.workspaces.tests.helpers import make_account
from apps.workspaces.tests.helpers import service as workspace_service

TEST_KEY = Fernet.generate_key().decode("ascii")


class _AllowAll:
    def admit(self, bucket, *, account_id=None, workspace_id=None, source=""):
        return Admission(True)


class _Broker:
    def __init__(self):
        self.ids = []

    def enqueue(self, invitation_id: str):
        self.ids.append(invitation_id)


class _MockMail:
    def __init__(self, fail_code: str | None = None):
        self.fail_code = fail_code
        self.sent = []
        self.saw_atomic = False

    def send(self, *, recipient: str, subject: str, body: str) -> None:
        self.saw_atomic = connection.in_atomic_block
        if self.fail_code:
            raise StaffMailDeliveryFailed(self.fail_code)
        self.sent.append({"recipient": recipient, "subject": subject, "body": body})


class StaffDeliveryTests(TransactionTestCase):
    def setUp(self):
        from apps.identity.bootstrap import session_service

        self.owner, self.owner_token, _ = make_account()
        self.ws_id = UUID(
            workspace_service()
            .create(self.owner_token, "Delivery Clinic", "ar", "k-del-ws", "127.0.0.1", None)
            .body["id"]
        )
        sessions = session_service()
        self.cipher = StaffInvitationTokenCipher(TEST_KEY)
        self.broker = _Broker()
        self.staff = StaffManagementService(
            current_account_id=sessions.current_account_id,
            locked_account_id=sessions.locked_account_id,
            locked_booking_account=sessions.locked_booking_account,
            admission=_AllowAll(),
            locks=PostgresLocks(),
            tokens=StaffInvitationTokens(),
            token_cipher=self.cipher,
            broker=self.broker,
        )

    def _create_invite(self, email="staff@example.com", locale="en", key="del-inv-1"):
        return self.staff.create_invitation(
            StaffSessionActor(self.owner_token, "127.0.0.1"),
            self.ws_id,
            email=email,
            role="receptionist",
            locale=locale,
            idempotency_key=key,
        )

    def test_delivers_outside_transaction_and_wipes_encrypted_token(self):
        inv = self._create_invite(locale="ar")
        mail = _MockMail()
        worker = StaffInvitationDeliveryService(
            token_cipher=self.cipher,
            mail_adapter=mail,
            accept_origin="https://app.modora.example",
        )
        result = worker.deliver(inv.body["id"])
        self.assertEqual(result, "sent")
        self.assertFalse(mail.saw_atomic)
        self.assertEqual(len(mail.sent), 1)
        self.assertIn("#token=msi_", mail.sent[0]["body"])
        self.assertIn("موظف استقبال", mail.sent[0]["body"])

        row = StaffInvitation.objects.get(pk=inv.body["id"])
        self.assertEqual(row.delivery_state, "sent")
        self.assertIsNotNone(row.sent_at)
        self.assertEqual(row.encrypted_token, "")

    def test_retries_with_backoff_and_exhausts_at_five_attempts(self):
        inv = self._create_invite(email="retry@example.com", key="del-inv-retry")
        inv_id = inv.body["id"]
        now = timezone.now()
        mail = _MockMail(fail_code="smtp_unavailable")
        worker = StaffInvitationDeliveryService(
            token_cipher=self.cipher,
            mail_adapter=mail,
            accept_origin="https://app.modora.example",
            clock=lambda: now,
        )
        for attempt in range(1, 5):
            self.assertEqual(worker.deliver(inv_id), "retry")
            row = StaffInvitation.objects.get(pk=inv_id)
            self.assertEqual(row.delivery_state, "pending")
            self.assertEqual(row.delivery_attempt_count, attempt)
            self.assertGreater(row.next_delivery_at, now)
            StaffInvitation.objects.filter(pk=inv_id).update(next_delivery_at=now)
        self.assertEqual(worker.deliver(inv_id), "exhausted")
        row = StaffInvitation.objects.get(pk=inv_id)
        self.assertEqual(row.delivery_state, "exhausted")
        self.assertEqual(row.delivery_attempt_count, 5)
        self.assertEqual(row.encrypted_token, "")

    def test_revoked_invitation_suppresses_delivery_and_sweep_recovers_stale(self):
        inv = self._create_invite(email="sup@example.com", key="del-inv-sup")
        inv_id = UUID(inv.body["id"])
        self.staff.revoke_invitation(
            StaffSessionActor(self.owner_token, "127.0.0.1"),
            self.ws_id,
            inv_id,
            idempotency_key="del-rev-sup",
        )
        mail = _MockMail()
        worker = StaffInvitationDeliveryService(
            token_cipher=self.cipher,
            mail_adapter=mail,
            accept_origin="https://app.modora.example",
        )
        self.assertEqual(worker.deliver(inv_id), "skipped")
        self.assertEqual(mail.sent, [])

        # Stale sending recovery via sweep()
        inv2 = self._create_invite(email="stale@example.com", key="del-inv-stale")
        inv2_id = inv2.body["id"]
        StaffInvitation.objects.filter(pk=inv2_id).update(
            delivery_state="sending",
            next_delivery_at=None,
            last_delivery_attempt_at=timezone.now() - timedelta(seconds=180),
        )
        self.assertEqual(worker.sweep(), 1)
        self.assertEqual(StaffInvitation.objects.get(pk=inv2_id).delivery_state, "sent")

    def test_rolled_back_invite_leaves_zero_rows_and_enqueues_nothing(self):
        self.broker.ids.clear()
        with self.assertRaises(RuntimeError), transaction.atomic():
            self._create_invite(email="rb@example.com", key="del-inv-rb")
            raise RuntimeError("boom")
        self.assertEqual(
            StaffInvitation.objects.filter(canonical_email="rb@example.com").count(), 0
        )
        self.assertEqual(self.broker.ids, [])
