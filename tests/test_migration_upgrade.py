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


class WorkspaceUpgradeTests(TransactionTestCase):
    def test_existing_accounts_are_not_provisioned(self):
        from apps.workspaces.models import Membership, ProvisioningReceipt, Workspace

        executor = MigrationExecutor(connection)
        try:
            executor.migrate([("workspaces", None)])
            previous = [("identity", "0003_passwordrecoverychallenge")]
            old = MigrationExecutor(connection).loader.project_state(previous).apps
            now = timezone.now()
            user = get_user_model().objects.create(username="synthetic-workspace-upgrade")
            account = old.get_model("identity", "PlatformAccount").objects.create(
                credential_id=user.pk,
                email="upgrade@example.com",
                canonical_email="upgrade@example.com",
                verified_at=now,
                created_at=now,
                updated_at=now,
            )
            restore_latest_schema()
            self.assertTrue(
                Workspace._meta.get_field("owner")
                .remote_field.model.objects.filter(pk=account.pk)
                .exists()
            )
            self.assertFalse(Workspace.objects.exists())
            self.assertFalse(Membership.objects.exists())
            self.assertFalse(ProvisioningReceipt.objects.exists())
            self.assertEqual(
                MigrationExecutor(connection).migration_plan(
                    MigrationExecutor(connection).loader.graph.leaf_nodes()
                ),
                [],
            )
        finally:
            restore_latest_schema()


class EntitlementUpgradeTests(TransactionTestCase):
    def test_upgrade_preserves_workspace_records(self):
        previous = [("workspaces", "0001_initial"), ("integrations", "0001_initial")]
        latest = [("workspaces", "0002_workspaceentitlement")]
        try:
            executor = MigrationExecutor(connection)
            executor.migrate(previous)
            old = executor.loader.project_state(previous).apps
            now = timezone.now()
            user = get_user_model().objects.create(username="synthetic-entitlement-upgrade")
            account = old.get_model("identity", "PlatformAccount").objects.create(
                credential_id=user.pk,
                email="upgrade@example.com",
                canonical_email="upgrade@example.com",
                verified_at=now,
                created_at=now,
                updated_at=now,
            )
            workspace = old.get_model("workspaces", "Workspace").objects.create(
                owner_id=account.pk,
                name="Synthetic",
                default_locale="en",
                currency="EGP",
                time_zone="UTC",
            )
            membership = old.get_model("workspaces", "Membership").objects.create(
                workspace_id=workspace.pk, user_id=account.pk, role="owner", status="active"
            )
            receipt = old.get_model("workspaces", "ProvisioningReceipt").objects.create(
                account_id=account.pk,
                workspace_id=workspace.pk,
                key_digest="a" * 64,
                fingerprint="b" * 64,
                response_body={"id": str(workspace.pk)},
            )
            events = []
            for kind in ("workspace.created", "workspace.updated"):
                events.append(
                    old.get_model("integrations", "Event")
                    .objects.create(
                        workspace_id=workspace.pk,
                        type=kind,
                        version=1,
                        occurred_at=now,
                        actor_type="member",
                        actor_id=membership.pk,
                        data={},
                    )
                    .pk
                )
            MigrationExecutor(connection).migrate(latest)
            from apps.integrations.models import Event
            from apps.workspaces.models import (
                Membership,
                ProvisioningReceipt,
                Workspace,
                WorkspaceEntitlement,
            )

            self.assertTrue(Workspace.objects.filter(pk=workspace.pk).exists())
            self.assertTrue(Membership.objects.filter(pk=membership.pk).exists())
            self.assertEqual(
                ProvisioningReceipt.objects.get(pk=receipt.pk).response_body, receipt.response_body
            )
            self.assertEqual(Event.objects.filter(pk__in=events).count(), 2)
            self.assertFalse(WorkspaceEntitlement.objects.exists())
            self.assertEqual(MigrationExecutor(connection).migration_plan(latest), [])
        finally:
            restore_latest_schema()


class AuditUpgradeTests(TransactionTestCase):
    def test_upgrade_preserves_history_and_captures_only_new_changes(self):
        from apps.identity.bootstrap import session_service
        from apps.identity.models import PlatformSession
        from apps.integrations.models import Event
        from apps.workspaces.models import (
            Membership,
            ProvisioningReceipt,
            Workspace,
            WorkspaceAuditEntry,
            WorkspaceEntitlement,
        )
        from apps.workspaces.tests.test_settings import settings_service

        previous = [("workspaces", "0002_workspaceentitlement"), ("integrations", "0001_initial")]
        try:
            executor = MigrationExecutor(connection)
            executor.migrate(previous)
            old = executor.loader.project_state(previous).apps
            now = timezone.now()
            user = get_user_model().objects.create(username="synthetic-audit-upgrade")
            account = old.get_model("identity", "PlatformAccount").objects.create(
                credential_id=user.pk,
                email="audit-upgrade@example.com",
                canonical_email="audit-upgrade@example.com",
                verified_at=now,
                created_at=now,
                updated_at=now,
            )
            workspace = old.get_model("workspaces", "Workspace").objects.create(
                owner_id=account.pk,
                name="Synthetic",
                default_locale="en",
                currency="EGP",
                time_zone="Africa/Cairo",
                created_at=now,
                updated_at=now,
            )
            member = old.get_model("workspaces", "Membership").objects.create(
                workspace_id=workspace.pk,
                user_id=account.pk,
                role="owner",
                status="active",
                created_at=now,
                updated_at=now,
            )
            entitlement = old.get_model("workspaces", "WorkspaceEntitlement").objects.create(
                workspace_id=workspace.pk,
                module_code="service_catalog",
                is_enabled=True,
                unit_limit=5,
            )
            receipt = old.get_model("workspaces", "ProvisioningReceipt").objects.create(
                account_id=account.pk,
                workspace_id=workspace.pk,
                key_digest="a" * 64,
                fingerprint="b" * 64,
                response_body={"id": str(workspace.pk)},
                created_at=now,
            )
            event = old.get_model("integrations", "Event").objects.create(
                workspace_id=workspace.pk,
                type="workspace.created",
                version=1,
                occurred_at=now,
                actor_type="member",
                actor_id=member.pk,
                data={"object": "workspace"},
            )
            records = (
                ("workspaces", "Workspace", Workspace, workspace),
                ("workspaces", "Membership", Membership, member),
                ("workspaces", "WorkspaceEntitlement", WorkspaceEntitlement, entitlement),
                ("workspaces", "ProvisioningReceipt", ProvisioningReceipt, receipt),
                ("integrations", "Event", Event, event),
            )
            snapshots = [
                old.get_model(app, name).objects.values().get(pk=row.pk)
                for app, name, _, row in records
            ]
            restore_latest_schema()
            for (_, _, model, row), snapshot in zip(records, snapshots, strict=True):
                self.assertEqual(model.objects.values().get(pk=row.pk), snapshot)
            self.assertFalse(WorkspaceAuditEntry.objects.exists())

            token, digest = session_service().tokens.create()
            PlatformSession.objects.create(
                account_id=account.pk,
                token_digest=digest,
                issued_at=now,
                last_activity_at=now,
                idle_expires_at=now + timedelta(minutes=15),
                absolute_expires_at=now + timedelta(hours=8),
            )
            settings = settings_service()
            snapshot = settings.read(token, workspace.pk)
            settings.update_workspace_settings(
                token, workspace.pk, {"currency": "USD"}, snapshot.etag, "local", None
            )
            entry = WorkspaceAuditEntry.objects.get(workspace_id=workspace.pk)
            self.assertEqual(entry.action, "workspace.settings_updated")
            self.assertEqual(entry.actor_membership_id, member.pk)
            self.assertEqual(entry.changed_fields, ["currency"])
        finally:
            restore_latest_schema()
