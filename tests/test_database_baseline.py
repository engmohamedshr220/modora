import psycopg
from django.db import connection, transaction
from django.test import TransactionTestCase

from tests.migration_fixture.models import Marker


class DatabaseBaselineTests(TransactionTestCase):
    def test_committed_and_rolled_back_writes_from_independent_session(self):
        settings = connection.settings_dict
        with psycopg.connect(
            dbname=settings["NAME"],
            user=settings["USER"],
            password=settings["PASSWORD"],
            host=settings["HOST"],
            port=settings["PORT"],
            connect_timeout=3,
            autocommit=True,
        ) as reader:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                writer_pid = cursor.fetchone()[0]
            assert reader.execute("SELECT pg_backend_pid()").fetchone()[0] != writer_pid
            with transaction.atomic():
                Marker.objects.create(value="committed")
            with transaction.atomic():
                Marker.objects.create(value="rolled-back")
                transaction.set_rollback(True)
            rows = reader.execute(
                "SELECT value FROM migration_fixture_marker ORDER BY value"
            ).fetchall()
            assert rows == [("committed",)]
