from django.db import connection


class PostgresLocks:
    def set_timeout(self):
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '2s'")
