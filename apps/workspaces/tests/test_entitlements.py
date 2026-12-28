from io import StringIO
from unittest.mock import Mock, patch
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, OperationalError, transaction
from django.db.transaction import TransactionManagementError
from django.test import TestCase, TransactionTestCase

from apps.workspaces.application.entitlements import require_module_access, require_module_capacity
from apps.workspaces.application.ports import EntitlementRequired, PlanLimitReached, Unavailable
from apps.workspaces.domain.entitlements import (
    APPOINTMENT_BOOKING,
    CAPACITY_BOOKING,
    CRM,
    PROFESSIONAL_PROFILE,
    RESOURCE_MANAGEMENT,
    SERVICE_CATALOG,
)
from apps.workspaces.models import Workspace, WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account, service


class EntitlementTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        body = service().create(self.token, "Clinic", "en", "key", "local", str(uuid4())).body
        self.workspace = body["id"]
        self.grant = WorkspaceEntitlement.objects.create(
            workspace_id=self.workspace, module_code=SERVICE_CATALOG, unit_limit=3, is_enabled=True
        )

    def test_constraints(self):
        for code, limit in [
            (SERVICE_CATALOG, None),
            (SERVICE_CATALOG, -1),
            (PROFESSIONAL_PROFILE, 0),
            (APPOINTMENT_BOOKING, 0),
            (RESOURCE_MANAGEMENT, 0),
            (CAPACITY_BOOKING, 0),
            (CRM, 0),
            ("unknown", None),
            (SERVICE_CATALOG, 3),
        ]:
            with (
                self.subTest(code=code, limit=limit),
                self.assertRaises(IntegrityError),
                transaction.atomic(),
            ):
                WorkspaceEntitlement.objects.create(
                    workspace_id=self.workspace, module_code=code, unit_limit=limit
                )
        WorkspaceEntitlement.objects.create(
            workspace_id=self.workspace, module_code=PROFESSIONAL_PROFILE
        )
        for limit in (0, 2147483647):
            self.grant.unit_limit = limit
            self.grant.save()
        other = Workspace.objects.create(
            owner=make_account()[0],
            name="Other",
            default_locale="en",
            currency="EGP",
            time_zone="UTC",
        )
        WorkspaceEntitlement.objects.create(
            workspace=other, module_code=SERVICE_CATALOG, unit_limit=0
        )

    def test_access(self):
        with self.assertNumQueries(0), self.assertRaises(EntitlementRequired):
            require_module_access(self.workspace, "unknown")
        with self.assertNumQueries(1):
            require_module_access(self.workspace, SERVICE_CATALOG)

        with self.assertRaises(EntitlementRequired):
            require_module_access(uuid4(), SERVICE_CATALOG)
        with self.assertRaises(EntitlementRequired):
            require_module_access(self.workspace, PROFESSIONAL_PROFILE)
        WorkspaceEntitlement.objects.create(
            workspace_id=self.workspace, module_code=PROFESSIONAL_PROFILE, is_enabled=True
        )
        require_module_access(self.workspace, PROFESSIONAL_PROFILE)
        self.grant.is_enabled = False
        self.grant.save()
        with self.assertRaises(EntitlementRequired):
            require_module_access(self.workspace, SERVICE_CATALOG)
        with (
            patch(
                "apps.workspaces.application.entitlements.WorkspaceEntitlement.objects.filter",
                side_effect=OperationalError,
            ),
            self.assertRaises(Unavailable),
        ):
            require_module_access(self.workspace, SERVICE_CATALOG)

    def test_operator_grant_enables_only_the_selected_workspace(self):
        with self.assertRaises(EntitlementRequired):
            require_module_access(self.workspace, APPOINTMENT_BOOKING)
        WorkspaceEntitlement.objects.create(
            workspace_id=self.workspace, module_code=APPOINTMENT_BOOKING, is_enabled=False
        )
        for _attempt in range(2):
            call_command("grant_appointment_booking", self.workspace, stdout=StringIO())
            require_module_access(self.workspace, APPOINTMENT_BOOKING)
        with self.assertRaises(CommandError):
            call_command("grant_appointment_booking", str(uuid4()), stdout=StringIO())

    def test_grant_resource_management_command(self):
        with self.assertRaises(EntitlementRequired):
            require_module_access(self.workspace, RESOURCE_MANAGEMENT)
        for _attempt in range(2):
            call_command("grant_resource_management", self.workspace, stdout=StringIO())
            require_module_access(self.workspace, RESOURCE_MANAGEMENT)
        with self.assertRaises(CommandError):
            call_command("grant_resource_management", str(uuid4()), stdout=StringIO())

    def test_grant_capacity_booking_command(self):
        with self.assertRaises(EntitlementRequired):
            require_module_access(self.workspace, CAPACITY_BOOKING)
        for _attempt in range(2):
            call_command("grant_capacity_booking", self.workspace, stdout=StringIO())
            require_module_access(self.workspace, CAPACITY_BOOKING)
        with self.assertRaises(CommandError):
            call_command("grant_capacity_booking", str(uuid4()), stdout=StringIO())

    def test_capacity(self):
        count = Mock(return_value=2)

        def check(units=1, code=SERVICE_CATALOG, workspace=None):
            return require_module_capacity(
                workspace or self.workspace, code, requested_units=units, count_usage=count
            )

        check()
        count.assert_called_once_with(self.workspace)
        with self.assertRaises(PlanLimitReached):
            check(2)
        for limit in (0, 1):
            self.grant.unit_limit = limit
            self.grant.save()
            with self.assertRaises(PlanLimitReached):
                check()
        count.reset_mock()
        for code, units, workspace, error in [
            (SERVICE_CATALOG, 0, None, ValueError),
            (SERVICE_CATALOG, True, None, ValueError),
            (PROFESSIONAL_PROFILE, 1, None, ValueError),
            ("unknown", 1, None, EntitlementRequired),
            (SERVICE_CATALOG, 1, uuid4(), EntitlementRequired),
        ]:
            with self.assertRaises(error):
                check(units, code, workspace)
        self.grant.is_enabled = False
        self.grant.save()
        with self.assertRaises(EntitlementRequired):
            check()
        count.assert_not_called()
        self.grant.is_enabled = True
        self.grant.save()
        count.return_value = True
        with self.assertRaises(ValueError):
            check()
        count.side_effect = OperationalError()
        with self.assertRaises(Unavailable):
            check()


class TransactionRequirementTests(TransactionTestCase):
    def test_requires_transaction(self):
        with self.assertRaises(TransactionManagementError):
            require_module_capacity(
                uuid4(), SERVICE_CATALOG, requested_units=1, count_usage=lambda _: 0
            )


class AuthorityOrderingTests(TestCase):
    def test_actor_checks_precede_grant_lookup(self):
        from apps.identity.bootstrap import session_service
        from apps.workspaces.application.permissions import memberships_granting
        from apps.workspaces.domain.permissions import READ_SETTINGS

        account, token, _ = make_account()
        workspace = service().create(token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        WorkspaceEntitlement.objects.create(
            workspace_id=workspace, module_code=PROFESSIONAL_PROFILE, is_enabled=True
        )

        def guarded(session, target):
            actor = session_service().current_account_id(session)
            if not memberships_granting(actor, target, READ_SETTINGS).exists():
                raise PermissionError
            require_module_access(target, PROFESSIONAL_PROFILE)

        guarded(token, workspace)
        other, other_token, _ = make_account()
        with patch("apps.workspaces.application.entitlements.require_module_access") as access:
            with self.assertRaises(PermissionError):
                guarded(other_token, workspace)
            access.assert_not_called()
