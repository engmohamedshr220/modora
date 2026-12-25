import logging
from unittest.mock import patch

from django.test import Client, TestCase, override_settings

from apps.integrations.application.credential_types import CredentialUnavailable
from apps.integrations.bootstrap import credential_management
from apps.integrations.domain.credentials import READ
from apps.integrations.models import ApiCredential, CredentialLifecycleEntry, Event
from apps.integrations.tests.helpers import BASE, CredentialFixture


@override_settings(
    ALLOWED_HOSTS=["localhost"],
    REGISTRATION_ORIGIN="http://localhost",
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class CredentialPrivacyTests(CredentialFixture, TestCase):
    def test_secrets_never_enter_history_logs_or_later_responses(self):
        manager = credential_management()
        with patch.object(logging.Logger, "_log") as logs:
            issued = manager.issue_credential(
                self.token,
                self.workspace,
                "local",
                label="Integration",
                scopes=[READ],
                key="private",
                request_id=None,
            )
            self.assertNotIn(issued.secret, repr(issued))
            digest = ApiCredential.objects.get(pk=issued.metadata.id).secret_digest
            replay = self.issue(key="private")
            self.assertIsNone(replay.json()["secret"])
            listing = self.manage()
            external = Client(HTTP_HOST="localhost")
            inspection = external.get(BASE + "/self", HTTP_AUTHORIZATION="Bearer " + issued.secret)
            rejected = self.issue(label=issued.secret, key="invalid")
            rotated = self.manage(
                "post", f"{BASE}/{issued.metadata.id}/rotate", data={}, key="rotate"
            )
            successor = rotated.json()["secret"]
            self.manage("post", f"{BASE}/{rotated.json()['id']}/revoke", data={})
            denied = external.get(BASE + "/self", HTTP_AUTHORIZATION="Bearer " + successor)
        responses = (replay, listing, inspection, rejected, denied)
        for response in responses:
            for value in (issued.secret, successor, digest):
                self.assertNotIn(value, response.content.decode())
        history = repr(list(CredentialLifecycleEntry.objects.values()))
        events = repr(list(Event.objects.values()))
        stored = repr(list(ApiCredential.objects.values()))
        for value in (issued.secret, successor):
            self.assertNotIn(value, history + events + stored)
        self.assertNotIn(digest, history + events)
        self.assertNotIn("secret_digest", history)
        for call in logs.call_args_list:
            for value in (issued.secret, successor, digest):
                self.assertNotIn(value, repr(call))

    def test_trusted_source_and_outage_before_mutation(self):
        with override_settings(REGISTRATION_TRUST_PROXY=False):
            self.manage(HTTP_X_MODORA_SOURCE="203.0.113.5", REMOTE_ADDR="127.0.0.1")
            self.admit.assert_called_with(
                "list", account_workspace=f"{self.owner.pk}:{self.workspace}", source="127.0.0.1"
            )
        with override_settings(REGISTRATION_TRUST_PROXY=True):
            self.manage(HTTP_X_MODORA_SOURCE="203.0.113.5", REMOTE_ADDR="127.0.0.1")
            self.admit.assert_called_with(
                "list", account_workspace=f"{self.owner.pk}:{self.workspace}", source="203.0.113.5"
            )
            self.assertEqual(self.manage(HTTP_X_MODORA_SOURCE="invalid").status_code, 503)
        self.admit.side_effect = CredentialUnavailable()
        failed = self.issue()
        self.assertEqual(failed.status_code, 503)
        self.assertFalse(ApiCredential.objects.exists())
        self.assertFalse(CredentialLifecycleEntry.objects.exists())
