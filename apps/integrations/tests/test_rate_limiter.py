from uuid import uuid4

from django.conf import settings
from django.test import SimpleTestCase
from redis import Redis

from modora.redis_admission import AdmissionDecision, RateLimitUnavailable, SharedRateLimiter


class SharedRateLimiterTests(SimpleTestCase):
    def setUp(self):
        self.namespace = f"modora:test:shared_rl:{uuid4().hex}"
        self.redis = Redis.from_url(settings.REGISTRATION_REDIS_URL)

    def tearDown(self):
        keys = self.redis.keys(f"{self.namespace}:*")
        if keys:
            self.redis.delete(*keys)

    def test_multi_instance_shared_enforcement_and_no_increment_on_reject(self):
        limiter_a = SharedRateLimiter(
            settings.REGISTRATION_REDIS_URL, self.namespace, "test.shared.salt"
        )
        limiter_b = SharedRateLimiter(
            settings.REGISTRATION_REDIS_URL, self.namespace, "test.shared.salt"
        )
        budgets = [
            ("user", "acct-123", 2, 60),
            ("workspace", "ws-456", 5, 60),
        ]

        first = limiter_a.admit("write", budgets)
        second = limiter_b.admit("write", budgets)
        third = limiter_a.admit("write", budgets)

        self.assertEqual(first, AdmissionDecision(allowed=True, retry_after=0))
        self.assertEqual(second, AdmissionDecision(allowed=True, retry_after=0))
        self.assertFalse(third.allowed)
        self.assertGreaterEqual(third.retry_after, 1)

        # Workspace counter must remain at 2 (not incremented by rejected 3rd request)
        ws_key = limiter_a.key("workspace", "ws-456", group="write")
        self.assertEqual(int(self.redis.get(ws_key)), 2)

        # Raw identifiers must never appear in Redis keys
        stored_keys = [k.decode("utf-8") for k in self.redis.keys(f"{self.namespace}:*")]
        self.assertTrue(stored_keys)
        for key in stored_keys:
            self.assertNotIn("acct-123", key)
            self.assertNotIn("ws-456", key)

    def test_redis_outage_fails_closed(self):
        broken = SharedRateLimiter("redis://127.0.0.1:1/0", self.namespace, "test.shared.salt")
        with self.assertRaises(RateLimitUnavailable):
            broken.admit("write", [("source", "203.0.113.1", 5, 60)])
