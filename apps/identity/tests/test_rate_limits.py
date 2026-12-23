import multiprocessing
import uuid

import django
from django.conf import settings
from django.test import SimpleTestCase
from redis import Redis

from apps.identity.application.ports import DependencyUnavailable
from apps.identity.infrastructure.rate_limits import RedisAdmission


def process_admission(args):
    django.setup()
    url, namespace = args
    limiter = RedisAdmission(url, namespace)
    return limiter.admit("request", "127.0.0.1", "person@example.com").allowed


class SharedAdmissionTests(SimpleTestCase):
    def setUp(self):
        self.namespace = "test:identity:" + uuid.uuid4().hex
        self.url = settings.REGISTRATION_REDIS_URL
        self.client = Redis.from_url(self.url, socket_timeout=2)
        self.limiter = RedisAdmission(self.url, self.namespace)
        self.addCleanup(self.cleanup_keys)

    def cleanup_keys(self):
        for key in self.client.scan_iter(match=self.namespace + ":*", count=100):
            self.client.delete(key)

    def test_processes_share_cooldown_and_quotas(self):
        context = multiprocessing.get_context("spawn")
        with context.Pool(4) as pool:
            results = pool.map(process_admission, [(self.url, self.namespace)] * 4)
        self.assertEqual(results.count(True), 1)
        denied = self.limiter.admit("resend", "other", "person@example.com")
        self.assertFalse(denied.allowed)
        self.assertGreater(denied.retry_after, 0)
        self.client.delete(self.limiter.key("cooldown", "person@example.com"))
        for _ in range(3):
            self.assertTrue(self.limiter.admit("resend", "other", "person@example.com").allowed)
            self.client.delete(self.limiter.key("cooldown", "person@example.com"))
        self.assertFalse(self.limiter.admit("resend", "other", "person@example.com").allowed)
        self.assertTrue(self.limiter.admit("request", "other", "person@example.com").allowed)
        self.client.delete(self.limiter.key("cooldown", "person@example.com"))
        self.assertFalse(self.limiter.admit("request", "other", "person@example.com").allowed)
        self.assertTrue(self.limiter.admit("complete", "other", "person@example.com").allowed)

    def test_complete_budget_and_unavailable(self):
        for _ in range(10):
            self.assertTrue(self.limiter.admit("complete", "source", "person@example.com").allowed)
        denied = self.limiter.admit("complete", "another", "person@example.com")
        self.assertFalse(denied.allowed)
        self.assertGreater(denied.retry_after, 0)
        key = self.limiter.key("complete:address", "person@example.com")
        self.client.expire(key, 1)
        self.assertGreater(self.client.ttl(key), 0)
        broken = RedisAdmission("redis://127.0.0.1:1/0", self.namespace)
        with self.assertRaises(DependencyUnavailable):
            broken.admit("complete", "source", "person@example.com")


def process_signin_admission(args):
    django.setup()
    url, namespace = args
    return RedisAdmission(url, namespace).admit("signin", "127.0.0.1", "person@example.com").allowed


class SignInAdmissionTests(SharedAdmissionTests):
    def test_signin_budgets_and_processes(self):
        context = multiprocessing.get_context("spawn")
        with context.Pool(4) as pool:
            results = pool.map(process_signin_admission, [(self.url, self.namespace)] * 12)
        self.assertEqual(results.count(True), 8)
        denied = self.limiter.admit("signin", "other", "person@example.com")
        self.assertGreater(denied.retry_after, 0)
        key = self.limiter.key("signin:address", "person@example.com")
        self.assertLessEqual(self.client.ttl(key), 900)
        self.assertNotIn("person", key)
        self.assertTrue(self.limiter.admit("complete", "127.0.0.1", "person@example.com").allowed)
        for index in range(12):
            self.assertTrue(
                self.limiter.admit("signin", "127.0.0.1", f"{index}@example.com").allowed
            )
        self.assertFalse(self.limiter.admit("signin", "127.0.0.1", "new@example.com").allowed)

    def test_signin_global_and_outage(self):
        for index in range(60):
            self.assertTrue(
                self.limiter.admit("signin", f"source{index}", f"{index}@example.com").allowed
            )
        self.assertFalse(self.limiter.admit("signin", "new", "new@example.com").allowed)
        broken = RedisAdmission("redis://127.0.0.1:1/0", self.namespace)
        with self.assertRaises(DependencyUnavailable):
            broken.admit("signin", "source", "person@example.com")
