from datetime import timedelta
from uuid import uuid4

from django.db import IntegrityError, connection, transaction
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from apps.integrations.infrastructure.credentials import CredentialCursors, CredentialTokens
from apps.integrations.models import ApiCredential, CredentialLifecycleEntry
from apps.workspaces.tests.helpers import make_account, service


class CredentialAdapterTests(SimpleTestCase):
    def test_tokens_and_scoped_cursors(self):
        tokens = CredentialTokens()
        token, digest = tokens.create()
        self.assertEqual(tokens.digest(token), digest)
        self.assertNotEqual(token, digest)
        for value in (None, "", token + "x", token[1:], "mdc_" + "!" * 43):
            self.assertIsNone(tokens.digest(value))
        cursors = CredentialCursors()
        workspace, identifier = uuid4(), uuid4()
        now = timezone.now()
        cursor = cursors.encode(workspace, "next", now, identifier)
        self.assertEqual(cursors.decode(cursor, workspace), ("next", now, identifier))
        for value, scope in ((cursor, uuid4()), (cursor + "x", workspace), ("x" * 1025, workspace)):
            with self.assertRaises(ValueError):
                cursors.decode(value, scope)


class CredentialStorageTests(TestCase):
    def setUp(self):
        owner, token, _ = make_account()
        self.workspace = service().create(token, "Clinic", "en", "key", "local", None).body["id"]
        self.owner = owner.pk
        self.now = timezone.now()

    def credential(self, **overrides):
        values = dict(
            workspace_id=self.workspace,
            label="Test",
            scope_mask=1,
            secret_digest=uuid4().hex * 2,
            created_at=self.now,
            expires_at=self.now + timedelta(days=90),
        )
        return ApiCredential.objects.create(**(values | overrides))

    def reject(self, **values):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.credential(**values)

    def test_constraints(self):
        self.assertEqual(connection.vendor, "postgresql")
        row = self.credential()
        self.reject(secret_digest=row.secret_digest)
        self.reject(scope_mask=0)
        self.reject(scope_mask=1024)
        self.reject(expires_at=self.now)
        self.reject(revoked_at=self.now - timedelta(seconds=1))
        self.reject(revoked_at=self.now + timedelta(days=90))
        self.credential(scope_mask=2, revoked_at=self.now)
        self.credential(scope_mask=3)
        values = dict(
            workspace_id=self.workspace,
            actor_account_id=self.owner,
            actor_membership_id=uuid4(),
            credential=row,
            occurred_at=self.now,
        )
        CredentialLifecycleEntry.objects.create(
            action="issued", key_digest="a" * 64, fingerprint="b" * 64, **values
        )
        for extra in (
            dict(action="bad"),
            dict(action="issued", key_digest=None, fingerprint="b" * 64),
            dict(
                action="rotated", previous_credential=row, key_digest="c" * 64, fingerprint="b" * 64
            ),
            dict(action="issued", key_digest="a" * 64, fingerprint="b" * 64),
            dict(action="revoked", key_digest="a" * 64),
        ):
            with self.assertRaises(IntegrityError), transaction.atomic():
                CredentialLifecycleEntry.objects.create(**values, **extra)
        previous = self.credential()
        CredentialLifecycleEntry.objects.create(
            action="rotated",
            previous_credential=previous,
            key_digest="c" * 64,
            fingerprint="b" * 64,
            **values,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            CredentialLifecycleEntry.objects.create(
                action="rotated",
                previous_credential=previous,
                key_digest="d" * 64,
                fingerprint="b" * 64,
                **values,
            )
