from unittest import TestCase

from apps.workspaces.domain.permissions import (
    READ_LEADS,
    READ_SETTINGS,
    WRITE_LEADS,
    WRITE_SETTINGS,
    roles_granting,
)


class WorkspacePermissionPolicyTests(TestCase):
    def test_settings_permissions_grant_only_the_owner_role(self):
        self.assertEqual(READ_SETTINGS, "workspace_settings:read")
        self.assertEqual(WRITE_SETTINGS, "workspace_settings:write")
        for permission in (READ_SETTINGS, WRITE_SETTINGS):
            with self.subTest(permission=permission):
                self.assertEqual(roles_granting(permission), frozenset({"owner"}))

    def test_unknown_permissions_grant_no_roles(self):
        for permission in (
            READ_SETTINGS.upper(),
            "workspace_settings:Write",
            "",
            "workspace_settings:delete",
            "*",
            "workspace_settings:*",
        ):
            with self.subTest(permission=permission):
                self.assertEqual(roles_granting(permission), frozenset())

    def test_lead_permissions_match_operational_and_editor_roles(self):
        self.assertEqual(
            roles_granting(READ_LEADS), frozenset({"owner", "receptionist", "provider"})
        )
        self.assertEqual(roles_granting(WRITE_LEADS), frozenset({"owner", "receptionist"}))


def test_deal_and_pipeline_role_grants():
    from apps.workspaces.domain.permissions import (
        READ_DEALS,
        WRITE_DEALS,
        WRITE_PIPELINE,
        roles_granting,
    )

    assert roles_granting(READ_DEALS) == {"owner", "receptionist", "provider"}
    assert roles_granting(WRITE_DEALS) == {"owner", "receptionist"}
    assert roles_granting(WRITE_PIPELINE) == {"owner"}


def test_follow_up_role_grants():
    from apps.workspaces.domain.permissions import (
        COMPLETE_FOLLOW_UPS,
        READ_FOLLOW_UPS,
        WRITE_FOLLOW_UPS,
    )

    assert roles_granting(READ_FOLLOW_UPS) == {"owner", "receptionist", "provider"}
    assert roles_granting(COMPLETE_FOLLOW_UPS) == {"owner", "receptionist", "provider"}
    assert roles_granting(WRITE_FOLLOW_UPS) == {"owner", "receptionist"}


def test_billing_and_payments_role_grants():
    from apps.workspaces.domain.permissions import (
        READ_BILLING,
        READ_PAYMENTS,
        REFUND_PAYMENTS,
        WRITE_BILLING,
        WRITE_PAYMENTS,
    )

    assert roles_granting(READ_BILLING) == {"owner", "receptionist", "provider"}
    assert roles_granting(WRITE_BILLING) == {"owner", "receptionist"}
    assert roles_granting(READ_PAYMENTS) == {"owner", "receptionist", "provider"}
    assert roles_granting(WRITE_PAYMENTS) == {"owner", "receptionist"}
    assert roles_granting(REFUND_PAYMENTS) == {"owner"}


def test_menu_and_orders_role_grants():
    from apps.workspaces.domain.permissions import (
        READ_MENU,
        READ_ORDERS,
        WRITE_MENU,
        WRITE_ORDERS,
    )

    assert roles_granting(READ_MENU) == {"owner", "receptionist", "provider"}
    assert roles_granting(WRITE_MENU) == {"owner"}
    assert roles_granting(READ_ORDERS) == {"owner", "receptionist", "provider"}
    assert roles_granting(WRITE_ORDERS) == {"owner", "receptionist", "provider"}


def test_legal_role_grants():
    from apps.workspaces.domain.permissions import (
        READ_LEGAL_CASES,
        READ_LEGAL_DOCUMENTS,
        READ_LEGAL_TASKS,
        WRITE_LEGAL_CASES,
        WRITE_LEGAL_DOCUMENTS,
        WRITE_LEGAL_TASKS,
    )

    for permission in (
        READ_LEGAL_CASES,
        WRITE_LEGAL_CASES,
        READ_LEGAL_DOCUMENTS,
        WRITE_LEGAL_DOCUMENTS,
        READ_LEGAL_TASKS,
        WRITE_LEGAL_TASKS,
    ):
        assert roles_granting(permission) == {"owner", "receptionist", "provider"}
