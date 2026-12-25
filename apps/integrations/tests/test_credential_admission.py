from uuid import uuid4

from django.conf import settings
from django.test import SimpleTestCase
from django.utils.crypto import salted_hmac
from redis import Redis

from apps.integrations.application.credential_types import CredentialUnavailable
from apps.integrations.infrastructure.credential_admission import CredentialRateLimits


class CredentialAdmissionTests(SimpleTestCase):
    def test_shared_budgets_and_outage(self):
        first = CredentialRateLimits(settings.REGISTRATION_REDIS_URL)
        second = CredentialRateLimits(settings.REGISTRATION_REDIS_URL)
        account_workspace, source = uuid4().hex, uuid4().hex
        client = Redis.from_url(settings.REGISTRATION_REDIS_URL)
        keys = []
        for group in ("mutate", "revoke"):
            for scope, value in (("account_workspace", account_workspace), ("source", source)):
                digest = salted_hmac("integrations.credentials.limit", value).hexdigest()
                keys.append(f"modora:integrations:credentials:v1:{group}:{scope}:{digest}")
        self.addCleanup(lambda: client.delete(*keys))
        for _ in range(10):
            self.assertTrue(
                first.admit("mutate", account_workspace=account_workspace, source=source).allowed
            )
        denied = second.admit("mutate", account_workspace=account_workspace, source=source)
        self.assertFalse(denied.allowed)
        self.assertGreater(denied.retry_after, 0)
        self.assertTrue(
            second.admit("revoke", account_workspace=account_workspace, source=source).allowed
        )
        with self.assertRaises(CredentialUnavailable):
            CredentialRateLimits("redis://127.0.0.1:1/0").admit("bearer_source", source=source)
