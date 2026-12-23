from concurrent.futures import ThreadPoolExecutor

from django.db import close_old_connections, transaction
from django.test import TransactionTestCase

from apps.workspaces.infrastructure.locks import PostgresLocks


class LockTests(TransactionTestCase):
    def test_nonblocking_and_rollback_release(self):
        locks = PostgresLocks()

        def attempt():
            close_old_connections()
            try:
                with transaction.atomic():
                    return locks.try_attempt("account", "digest")
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                self.assertTrue(locks.try_attempt("account", "digest"))
                self.assertFalse(pool.submit(attempt).result(timeout=5))
                transaction.set_rollback(True)
            self.assertTrue(pool.submit(attempt).result(timeout=5))
