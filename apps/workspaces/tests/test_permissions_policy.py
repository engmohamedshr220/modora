from unittest import TestCase

from apps.workspaces.domain.permissions import READ_SETTINGS, WRITE_SETTINGS, roles_granting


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
