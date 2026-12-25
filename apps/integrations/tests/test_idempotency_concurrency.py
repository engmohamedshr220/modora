from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import connections
from django.test import TransactionTestCase

from apps.integrations.application.idempotency import (
    IdempotencyInProgress,
    IdempotencyScope,
    IdempotencyService,
)
from apps.integrations.models import IdempotencyRecord
from apps.workspaces.tests.helpers import make_account, service


class IdempotencyConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.account, token, _ = make_account()
        self.workspace_id = (
            service().create(token, "Conc Studio", "en", "conc-1", "local", None).body["id"]
        )
        self.scope = IdempotencyScope(
            workspace_id=self.workspace_id,
            caller_type="member",
            caller_id=self.account.pk,
            operation="webhooks.create",
            method="POST",
            route="/v1/webhook_endpoints",
        )

    def test_concurrent_same_key_executes_once(self):
        barrier = Barrier(2)
        executions = 0

        def worker():
            nonlocal executions
            try:
                barrier.wait(timeout=5)
                idem = IdempotencyService()

                def action():
                    nonlocal executions
                    executions += 1
                    return 201, {"created": True}

                return idem.run_atomic(self.scope, "race-key-1", {"url": "https://a.test"}, action)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: worker(), range(2)))

        self.assertEqual(executions, 1)
        self.assertEqual(sorted(o.replayed for o in outcomes), [False, True])
        self.assertEqual(IdempotencyRecord.objects.count(), 1)

    def test_failed_mutation_rolls_back_without_orphaned_row(self):
        idem = IdempotencyService()

        def failing():
            raise RuntimeError("boom")

        with self.assertRaises(RuntimeError):
            idem.run_atomic(self.scope, "rollback-key", {"x": 1}, failing)

        self.assertFalse(IdempotencyRecord.objects.exists())

    def test_in_progress_reservation_rejects_concurrent_caller(self):
        idem = IdempotencyService()
        record_id, replay = idem.reserve(self.scope, "inflight-key", {"x": 1})
        self.assertIsNone(replay)
        try:
            with self.assertRaises(IdempotencyInProgress):
                idem.run_atomic(self.scope, "inflight-key", {"x": 1}, lambda: (201, {}))
        finally:
            idem.release(record_id)
