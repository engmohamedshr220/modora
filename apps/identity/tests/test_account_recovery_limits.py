import uuid

from django.conf import settings
from django.test import SimpleTestCase
from redis import Redis

from apps.identity.application.ports import DependencyUnavailable
from apps.identity.infrastructure.rate_limits import RecoveryAdmission, RedisAdmission


class RecoveryLimitsTests(SimpleTestCase):
    def setUp(self):
        self.namespace = "test:recovery:" + uuid.uuid4().hex
        self.url = settings.REGISTRATION_REDIS_URL
        self.client = Redis.from_url(self.url, socket_timeout=2)
        self.first = RecoveryAdmission(self.url, self.namespace)
        self.second = RecoveryAdmission(self.url, self.namespace)
        self.addCleanup(self.cleanup_keys)

    def cleanup_keys(self):
        for key in self.client.scan_iter(match=self.namespace + "*", count=100):
            self.client.delete(key)

    def test_shared_cooldown_address_and_complete(self):
        self.assertTrue(self.first.admit("request", "source", "person@example.com").allowed)
        denied = self.second.admit("resend", "other", "person@example.com")
        self.assertFalse(denied.allowed)
        self.assertGreater(denied.retry_after, 0)
        for _ in range(3):
            self.client.delete(self.first.key("cooldown", "person@example.com"))
            self.assertTrue(self.second.admit("resend", "other", "person@example.com").allowed)
        denied = self.first.admit("request", "source", "person@example.com")
        self.assertFalse(denied.allowed)
        self.assertGreater(denied.retry_after, 60)
        for _ in range(5):
            self.assertTrue(self.second.admit("complete", "source", "person@example.com").allowed)
        self.assertFalse(self.first.admit("complete", "other", "person@example.com").allowed)
        self.assertTrue(
            RedisAdmission(self.url, self.namespace + ":signin")
            .admit("signin", "source", "person@example.com")
            .allowed
        )

    def test_source_global_and_outage(self):
        for index in range(12):
            self.assertTrue(self.first.admit("request", "source", f"{index}@example.com").allowed)
        self.assertFalse(self.second.admit("request", "source", "new@example.com").allowed)
        for index in range(33):
            self.assertTrue(
                self.first.admit("request", f"source{index}", f"extra{index}@example.com").allowed
            )
        self.assertFalse(self.second.admit("request", "new", "new@example.com").allowed)
        for index in range(20):
            self.assertTrue(self.first.admit("complete", "source", f"{index}@example.com").allowed)
        self.assertFalse(self.second.admit("complete", "source", "new@example.com").allowed)
        broken = RecoveryAdmission("redis://127.0.0.1:1/0", self.namespace)
        with self.assertRaises(DependencyUnavailable):
            broken.admit("request", "source", "person@example.com")
