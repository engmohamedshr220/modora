from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class IdentityUpgradeTests(TransactionTestCase):
    def test_additive_upgrade_preserves_auth_and_sessions(self):
        self.assertEqual(connection.vendor, "postgresql")
        target = [("identity", "0001_initial")]
        executor = MigrationExecutor(connection)
        try:
            executor.migrate([("identity", None)])
            user = get_user_model().objects.create_user(
                username="synthetic-upgrade",
                password="synthetic password",  # noqa: S106
            )
            original_hash = user.password
            Session.objects.create(
                session_key="synthetic-upgrade-session",
                session_data="synthetic",
                expire_date=timezone.now(),
            )
            executor = MigrationExecutor(connection)
            executor.migrate(target)
            user.refresh_from_db()
            self.assertEqual(user.password, original_hash)
            self.assertTrue(
                Session.objects.filter(
                    session_key="synthetic-upgrade-session", session_data="synthetic"
                ).exists()
            )
            self.assertEqual(MigrationExecutor(connection).migration_plan(target), [])
        finally:
            restore_latest_schema()


class MigrationUpgradeTests(TransactionTestCase):
    def test_upgrade_preserves_data_and_is_repeatable(self):
        latest = [("migration_fixture", "0002_marker_label")]
        previous = [("migration_fixture", "0001_initial")]
        try:
            executor = MigrationExecutor(connection)
            executor.migrate(previous)
            old_apps = executor.loader.project_state(previous).apps
            old_apps.get_model("migration_fixture", "Marker").objects.create(value="historical")
            executor = MigrationExecutor(connection)
            executor.migrate(latest)
            new_apps = executor.loader.project_state(latest).apps
            marker = new_apps.get_model("migration_fixture", "Marker").objects.get(
                value="historical"
            )
            assert marker.label == "upgraded"
            assert MigrationExecutor(connection).migration_plan(latest) == []
        finally:
            restore_latest_schema()


class PlatformSessionUpgradeTests(TransactionTestCase):
    def test_session_upgrade_preserves_identity(self):
        previous = [("identity", "0001_initial")]
        latest = [("identity", "0002_platformsession")]
        executor = MigrationExecutor(connection)
        try:
            executor.migrate(previous)
            old_apps = executor.loader.project_state(previous).apps
            user = get_user_model().objects.create_user(
                username="synthetic-session-upgrade",
                password="synthetic password",  # noqa: S106
            )
            now = timezone.now()
            account = old_apps.get_model("identity", "PlatformAccount").objects.create(
                credential_id=user.pk,
                email="a@example.com",
                canonical_email="a@example.com",
                verified_at=now,
                created_at=now,
                updated_at=now,
            )
            challenge = old_apps.get_model("identity", "EmailVerificationChallenge").objects.create(
                canonical_email="b@example.com",
                email="b@example.com",
                locale="en",
                encrypted_code="synthetic",
                issued_at=now,
                expires_at=now + timedelta(minutes=15),
                delivery_state="pending",
            )
            Session.objects.create(
                session_key="synthetic-upgrade-02", session_data="synthetic", expire_date=now
            )
            password = user.password
            MigrationExecutor(connection).migrate(latest)
            user.refresh_from_db()
            self.assertEqual(user.password, password)
            self.assertTrue(user.check_password("synthetic password"))
            new_apps = MigrationExecutor(connection).loader.project_state(latest).apps
            self.assertEqual(
                new_apps.get_model("identity", "PlatformAccount")
                .objects.get(pk=account.pk)
                .verified_at,
                now,
            )
            self.assertEqual(
                new_apps.get_model("identity", "EmailVerificationChallenge")
                .objects.get(pk=challenge.pk)
                .encrypted_code,
                "synthetic",
            )
            self.assertTrue(
                Session.objects.filter(
                    session_key="synthetic-upgrade-02", session_data="synthetic"
                ).exists()
            )
            self.assertEqual(MigrationExecutor(connection).migration_plan(latest), [])
        finally:
            restore_latest_schema()


class RecoveryUpgradeTests(TransactionTestCase):
    def test_recovery_upgrade_preserves_identity(self):
        from uuid import uuid4

        previous = [("identity", "0002_platformsession")]
        latest = [("identity", "0003_passwordrecoverychallenge")]
        try:
            executor = MigrationExecutor(connection)
            executor.migrate(previous)
            old = executor.loader.project_state(previous).apps
            now = timezone.now()
            user = get_user_model().objects.create_user(username="synthetic-recovery-upgrade")
            account = old.get_model("identity", "PlatformAccount").objects.create(
                credential_id=user.pk,
                email="a@example.com",
                canonical_email="a@example.com",
                verified_at=now,
                created_at=now,
                updated_at=now,
            )
            session = old.get_model("identity", "PlatformSession").objects.create(
                account_id=account.pk,
                token_digest=uuid4().hex,
                issued_at=now,
                last_activity_at=now,
                idle_expires_at=now + timedelta(minutes=15),
                absolute_expires_at=now + timedelta(hours=8),
            )
            challenge = old.get_model("identity", "EmailVerificationChallenge").objects.create(
                canonical_email="b@example.com",
                email="b@example.com",
                locale="en",
                encrypted_code="synthetic",
                issued_at=now,
                expires_at=now + timedelta(minutes=15),
                delivery_state="pending",
            )
            encoded = user.password
            MigrationExecutor(connection).migrate(latest)
            new = MigrationExecutor(connection).loader.project_state(latest).apps
            user.refresh_from_db()
            self.assertEqual(user.password, encoded)
            self.assertTrue(
                new.get_model("identity", "PlatformAccount").objects.filter(pk=account.pk).exists()
            )
            self.assertTrue(
                new.get_model("identity", "PlatformSession").objects.filter(pk=session.pk).exists()
            )
            self.assertTrue(
                new.get_model("identity", "EmailVerificationChallenge")
                .objects.filter(pk=challenge.pk)
                .exists()
            )
            self.assertEqual(MigrationExecutor(connection).migration_plan(latest), [])
        finally:
            restore_latest_schema()


def restore_latest_schema():
    executor = MigrationExecutor(connection)
    executor.migrate(executor.loader.graph.leaf_nodes())
