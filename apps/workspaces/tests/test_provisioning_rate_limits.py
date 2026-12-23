import uuid

from django.conf import settings
from django.test import SimpleTestCase
from redis import Redis

from apps.workspaces.application.ports import Unavailable
from apps.workspaces.infrastructure.rate_limits import WorkspaceAdmission


class AdmissionTests(SimpleTestCase):
    def test_shared_windows_and_outage(self):
        namespace = "test:workspace:" + uuid.uuid4().hex
        url = settings.REGISTRATION_REDIS_URL
        client = Redis.from_url(url, socket_timeout=2)

        def cleanup():
            for key in client.scan_iter(match=namespace + ":*", count=100):
                client.delete(key)

        self.addCleanup(cleanup)
        first = WorkspaceAdmission(url, namespace)
        second = WorkspaceAdmission(url, namespace)
        for _ in range(10):
            self.assertTrue(first.admit("account", "source").allowed)
        denied = second.admit("account", "source")
        self.assertFalse(denied.allowed)
        self.assertGreater(denied.retry_after, 0)
        for index in range(50):
            self.assertTrue(second.admit(str(index), "source").allowed)
        self.assertFalse(first.admit("another", "source").allowed)
        with self.assertRaises(Unavailable):
            WorkspaceAdmission("redis://127.0.0.1:1/0", namespace).admit("account", "source")
