from datetime import timedelta
from uuid import uuid4

from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone

from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyKeyInvalid,
    IdempotencyKeyReused,
    IdempotencyScope,
    IdempotencyService,
    purge_expired_idempotency_records,
)
from apps.integrations.domain.idempotency import hash_key, request_fingerprint, validate_key
from apps.integrations.models import IdempotencyRecord
from apps.integrations.tasks import purge_expired_idempotency_records_task
from apps.workspaces.tests.helpers import make_account, service


class IdempotencyDomainAndServiceTests(TestCase):
    def setUp(self):
        self.account, token, _ = make_account()
        self.workspace_id = (
            service().create(token, "Idem Studio", "en", "ws-k1", "local", None).body["id"]
        )
        self.scope = IdempotencyScope(
            workspace_id=self.workspace_id,
            caller_type="member",
            caller_id=self.account.pk,
            operation="webhooks.create",
            method="POST",
            route="/v1/webhook_endpoints",
        )
        self.idem = IdempotencyService()

    def test_domain_key_validation_and_canonical_fingerprint(self):
        self.assertEqual(validate_key("key-123_ABC"), "key-123_ABC")
        for bad in ("", "has space", "bad\nkey", "a" * 256, None):
            with self.assertRaises(ValueError):
                validate_key(bad)

        fp1 = request_fingerprint("post", "/v1/items", {"b": 2, "a": 1})
        fp2 = request_fingerprint("POST", "/v1/items", {"a": 1, "b": 2})
        fp3 = request_fingerprint("PATCH", "/v1/items", {"a": 1, "b": 2})
        self.assertEqual(fp1, fp2)
        self.assertNotEqual(fp1, fp3)

    def test_replay_key_reuse_and_no_raw_key_stored(self):
        calls = 0

        def action():
            nonlocal calls
            calls += 1
            return 201, {"id": "item-1", "count": calls}

        raw_key = "client-secret-idem-key-001"
        first = self.idem.run_atomic(self.scope, raw_key, {"a": 1, "b": 2}, action)
        second = self.idem.run_atomic(self.scope, raw_key, {"b": 2, "a": 1}, action)

        self.assertFalse(first.replayed)
        self.assertTrue(second.replayed)
        self.assertEqual(first.status, 201)
        self.assertEqual(second.status, 201)
        self.assertEqual(first.body, second.body)
        self.assertEqual(calls, 1)

        record = IdempotencyRecord.objects.get()
        self.assertEqual(record.key_digest, hash_key(raw_key))
        self.assertNotIn(raw_key, str(record.__dict__))

        with self.assertRaises(IdempotencyKeyReused):
            self.idem.run_atomic(self.scope, raw_key, {"a": 1, "b": 999}, action)

        with self.assertRaises(IdempotencyKeyInvalid):
            self.idem.run_atomic(self.scope, "bad key", {"a": 1}, action)

    def test_scope_isolation_across_operation_and_caller(self):
        other_op = IdempotencyScope(
            workspace_id=self.workspace_id,
            caller_type="member",
            caller_id=self.account.pk,
            operation="webhooks.rotate",
            method="POST",
            route="/v1/webhook_endpoints/1/rotate_secret",
        )
        other_caller = IdempotencyScope(
            workspace_id=self.workspace_id,
            caller_type="api_credential",
            caller_id=uuid4(),
            operation="webhooks.create",
            method="POST",
            route="/v1/webhook_endpoints",
        )
        r1 = self.idem.run_atomic(self.scope, "shared-key", {"x": 1}, lambda: (201, {"n": 1}))
        r2 = self.idem.run_atomic(other_op, "shared-key", {"x": 2}, lambda: (200, {"n": 2}))
        r3 = self.idem.run_atomic(other_caller, "shared-key", {"x": 3}, lambda: (201, {"n": 3}))
        self.assertFalse(r1.replayed)
        self.assertFalse(r2.replayed)
        self.assertFalse(r3.replayed)
        self.assertEqual(IdempotencyRecord.objects.count(), 3)

    def test_reserve_in_progress_complete_and_release(self):
        record_id, replay = self.idem.reserve(self.scope, "res-key-1", {"k": "v"})
        self.assertIsNone(replay)
        with self.assertRaises(IdempotencyInProgress):
            self.idem.reserve(self.scope, "res-key-1", {"k": "v"})
        self.idem.complete(record_id, 202, {"queued": True})
        _, replay2 = self.idem.reserve(self.scope, "res-key-1", {"k": "v"})
        self.assertTrue(replay2.replayed)
        self.assertEqual(replay2.status, 202)
        self.assertEqual(replay2.body, {"queued": True})

        rec2, _ = self.idem.reserve(self.scope, "res-key-2", {"k": "v"})
        self.idem.release(rec2)
        self.assertFalse(IdempotencyRecord.objects.filter(pk=rec2).exists())

    def test_db_constraints_enforce_valid_shape_and_expiry(self):
        now = timezone.now()
        with self.assertRaises(IntegrityError):
            IdempotencyRecord.objects.create(
                workspace_id=self.workspace_id,
                caller_type="member",
                caller_id=self.account.pk,
                operation="op",
                key_digest="a" * 64,
                fingerprint="b" * 64,
                status="completed",
                response_status=None,
                response_body=None,
                created_at=now,
                completed_at=None,
                expires_at=now + timedelta(hours=24),
            )

    def test_bounded_purge_task_removes_only_expired_rows(self):
        now = timezone.now()
        for idx in range(5):
            IdempotencyRecord.objects.create(
                workspace_id=self.workspace_id,
                caller_type="member",
                caller_id=self.account.pk,
                operation=f"expired-{idx}",
                key_digest=f"{idx:064x}",
                fingerprint="b" * 64,
                status="completed",
                response_status=200,
                response_body={"ok": True},
                created_at=now - timedelta(hours=48),
                completed_at=now - timedelta(hours=48),
                expires_at=now - timedelta(hours=1),
            )
        IdempotencyRecord.objects.create(
            workspace_id=self.workspace_id,
            caller_type="member",
            caller_id=self.account.pk,
            operation="active",
            key_digest="f" * 64,
            fingerprint="b" * 64,
            status="completed",
            response_status=200,
            response_body={"ok": True},
            created_at=now,
            completed_at=now,
            expires_at=now + timedelta(hours=24),
        )
        deleted = purge_expired_idempotency_records(now=now, batch_size=2, max_batches=2)
        self.assertEqual(deleted, 4)
        self.assertEqual(IdempotencyRecord.objects.count(), 2)
        remaining_deleted = purge_expired_idempotency_records_task()
        self.assertEqual(remaining_deleted, 1)
        self.assertEqual(IdempotencyRecord.objects.count(), 1)
