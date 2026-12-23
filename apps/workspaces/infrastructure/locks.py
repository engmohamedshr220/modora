import hashlib

from django.db import connection


def attempt_lock_id(account_id, key_digest):
    value = f"modora:workspace.provision:{account_id}:{key_digest}".encode()
    return int.from_bytes(hashlib.sha256(value).digest()[:8], "big", signed=True)


class PostgresLocks:
    def try_attempt(self, account_id, key_digest):
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_try_advisory_xact_lock(%s)", [attempt_lock_id(account_id, key_digest)]
            )
            return cursor.fetchone()[0]

    def set_timeout(self):
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '2s'")
