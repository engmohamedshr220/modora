from datetime import UTC, datetime, timedelta

from django.test import SimpleTestCase

from apps.identity.domain.session_policy import idle_deadline, session_live


class SessionPolicyTests(SimpleTestCase):
    def test_strict_deadlines(self):
        now = datetime(2026, 1, 1, tzinfo=UTC)
        idle = now + timedelta(minutes=15)
        absolute = now + timedelta(hours=8)
        self.assertTrue(session_live(idle, absolute, idle - timedelta(microseconds=1)))
        self.assertFalse(session_live(idle, absolute, idle))
        self.assertTrue(session_live(absolute, absolute, absolute - timedelta(microseconds=1)))
        self.assertFalse(session_live(absolute, absolute, absolute))

    def test_idle_is_capped(self):
        now = datetime(2026, 1, 1, tzinfo=UTC)
        self.assertEqual(idle_deadline(now, now + timedelta(hours=8)), now + timedelta(minutes=15))
        self.assertEqual(idle_deadline(now, now + timedelta(minutes=2)), now + timedelta(minutes=2))
