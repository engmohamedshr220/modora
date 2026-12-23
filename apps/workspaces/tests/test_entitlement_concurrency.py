from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic

from django.db import close_old_connections, connection, connections, models, transaction
from django.test import TransactionTestCase
from django.test.utils import isolate_apps

from apps.workspaces.application.entitlements import require_module_capacity
from apps.workspaces.application.ports import EntitlementRequired, PlanLimitReached
from apps.workspaces.domain.entitlements import SERVICE_CATALOG
from apps.workspaces.models import Workspace, WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account


class EntitlementConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.assertEqual(connection.vendor, "postgresql")
        with isolate_apps():

            class Usage(models.Model):  # noqa: DJ008
                workspace_id = models.UUIDField(db_index=True)

                class Meta:
                    app_label = "synthetic"
                    db_table = "synthetic_entitlement_usage"

            self.usage = Usage
        with connection.schema_editor() as editor:
            editor.create_model(self.usage)
        self.addCleanup(self.drop_table)
        self.workspace = self.make_workspace()
        self.grant = WorkspaceEntitlement.objects.create(
            workspace=self.workspace, module_code=SERVICE_CATALOG, unit_limit=1, is_enabled=True
        )

    def drop_table(self):
        with connection.schema_editor() as editor:
            editor.delete_model(self.usage)

    def make_workspace(self):
        return Workspace.objects.create(
            owner=make_account()[0],
            name="Synthetic",
            default_locale="en",
            currency="EGP",
            time_zone="UTC",
        )

    def count(self, workspace):
        return self.usage.objects.filter(workspace_id=workspace).count()

    def add(self, workspace, count=None):
        require_module_capacity(
            workspace, SERVICE_CATALOG, requested_units=1, count_usage=count or self.count
        )
        self.usage.objects.create(workspace_id=workspace)

    @staticmethod
    def worker(fn):
        close_old_connections()
        try:
            return fn()
        finally:
            connections.close_all()

    def test_final_slot_and_disable(self):
        held, release, started, counted = Event(), Event(), Event(), Event()
        pids = {}

        def pid():
            with connection.cursor() as cursor:
                cursor.execute("select pg_backend_pid()")
                return cursor.fetchone()[0]

        def first():
            with transaction.atomic():
                pids["first"] = pid()
                self.add(self.workspace.pk)
                held.set()
                if not release.wait(10):
                    raise TimeoutError

        def second():
            with transaction.atomic():
                pids["second"] = pid()
                started.set()

                def count(workspace):
                    counted.set()
                    return self.count(workspace)

                self.add(self.workspace.pk, count)

        with ThreadPoolExecutor(max_workers=2) as pool:
            one = pool.submit(self.worker, first)
            try:
                self.assertTrue(held.wait(5))
                two = pool.submit(self.worker, second)
                self.assertTrue(started.wait(5))
                deadline = monotonic() + 4
                blockers = []
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("select pg_blocking_pids(%s)", [pids["second"]])
                        blockers = cursor.fetchone()[0]
                    if pids["first"] in blockers:
                        break
                self.assertIn(pids["first"], blockers)
                self.assertFalse(counted.is_set())
            finally:
                release.set()
            one.result(10)
            with self.assertRaises(PlanLimitReached):
                two.result(10)
        self.assertEqual(self.count(self.workspace.pk), 1)
        WorkspaceEntitlement.objects.filter(pk=self.grant.pk).update(is_enabled=False)
        with transaction.atomic(), self.assertRaises(EntitlementRequired):
            self.add(self.workspace.pk)

    def test_rollback_and_other_workspace(self):
        other = self.make_workspace()
        WorkspaceEntitlement.objects.create(
            workspace=other, module_code=SERVICE_CATALOG, unit_limit=1, is_enabled=True
        )
        with self.assertRaises(RuntimeError), transaction.atomic():
            self.add(self.workspace.pk)
            raise RuntimeError
        self.assertEqual(self.count(self.workspace.pk), 0)
        with transaction.atomic():
            self.add(self.workspace.pk)

            def add_other():
                with transaction.atomic():
                    self.add(other.pk)

            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(self.worker, add_other).result(5)
        self.assertEqual(self.count(self.workspace.pk), 1)
        self.assertEqual(self.count(other.pk), 1)

    def test_waiting_consumer_observes_disabled_grant(self):
        held, release, started, counted = Event(), Event(), Event(), Event()
        pids = {}

        def pid():
            with connection.cursor() as cursor:
                cursor.execute("select pg_backend_pid()")
                return cursor.fetchone()[0]

        def disable():
            with transaction.atomic():
                pids["first"] = pid()
                WorkspaceEntitlement.objects.filter(pk=self.grant.pk).update(is_enabled=False)
                held.set()
                if not release.wait(10):
                    raise TimeoutError

        def consume():
            with transaction.atomic():
                pids["second"] = pid()
                started.set()

                def count(workspace):
                    counted.set()
                    return self.count(workspace)

                self.add(self.workspace.pk, count)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.worker, disable)
            try:
                self.assertTrue(held.wait(5))
                second = pool.submit(self.worker, consume)
                self.assertTrue(started.wait(5))
                deadline = monotonic() + 2
                blockers = []
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("select pg_blocking_pids(%s)", [pids["second"]])
                        blockers = cursor.fetchone()[0]
                    if pids["first"] in blockers:
                        break
                self.assertIn(pids["first"], blockers)
                self.assertFalse(counted.is_set())
            finally:
                release.set()
            first.result(10)
            with self.assertRaises(EntitlementRequired):
                second.result(10)
        self.assertFalse(counted.is_set())
        self.assertEqual(self.count(self.workspace.pk), 0)
