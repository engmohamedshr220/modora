import hashlib

from django.db import connection


def shared_provider_lock_id(account_id) -> int:
    digest = hashlib.sha256(f"modora:booking.shared_provider:{account_id}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


class PostgresLocks:
    def set_timeout(self):
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '2s'")

    def lock_shared_provider(self, account_id) -> None:
        lock_key = shared_provider_lock_id(account_id)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [lock_key])
