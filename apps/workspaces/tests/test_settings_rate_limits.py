from uuid import uuid4

from django.conf import settings
from django.test import SimpleTestCase
from redis import Redis

from apps.workspaces.application.ports import Unavailable
from apps.workspaces.infrastructure.rate_limits import SettingsAdmission, WorkspaceAdmission


class SettingsAdmissionTests(SimpleTestCase):
    def test_shared_settings_windows_are_separate_from_provisioning(self):
        namespace = "test:settings:" + uuid4().hex
        url = settings.REGISTRATION_REDIS_URL
        client = Redis.from_url(url, socket_timeout=2)

        def cleanup():
            for key in client.scan_iter(match=namespace + "*", count=100):
                client.delete(key)

        self.addCleanup(cleanup)
        first = SettingsAdmission(url, namespace)
        second = SettingsAdmission(url, namespace)
        for _ in range(30):
            self.assertTrue(first.admit("account", "workspace", "source").allowed)
        denied = second.admit("account", "workspace", "source")
        self.assertFalse(denied.allowed)
        self.assertGreater(denied.retry_after, 0)
        self.assertTrue(second.admit("account", "other", "source").allowed)
        for index in range(89):
            self.assertTrue(second.admit(str(index), "workspace", "source").allowed)
        self.assertFalse(first.admit("other", "workspace", "source").allowed)
        self.assertTrue(
            WorkspaceAdmission(url, namespace + ":provision").admit("account", "source").allowed
        )
        with self.assertRaises(Unavailable):
            SettingsAdmission("redis://127.0.0.1:1/0", namespace).admit(
                "account", "workspace", "source"
            )
