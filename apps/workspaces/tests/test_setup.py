from django.apps import apps
from django.test import SimpleTestCase


class SetupTests(SimpleTestCase):
    def test_apps_registered(self):
        self.assertEqual(apps.get_app_config("workspaces").name, "apps.workspaces")
        self.assertEqual(apps.get_app_config("integrations").name, "apps.integrations")
