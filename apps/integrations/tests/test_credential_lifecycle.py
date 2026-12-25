from datetime import timedelta
from uuid import uuid4

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.integrations.models import ApiCredential, CredentialLifecycleEntry, Event
from apps.integrations.tests.helpers import BASE, CredentialFixture
from apps.workspaces.tests.helpers import make_account, service


@override_settings(
    ALLOWED_HOSTS=["localhost"],
    REGISTRATION_ORIGIN="http://localhost",
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class CredentialLifecycleTests(CredentialFixture, TestCase):
    def test_rotation_replay_and_revocation(self):
        issued = self.issue(scopes=["workspace_settings:write"]).json()
        identifier = issued["id"]
        rotate = BASE + "/" + identifier + "/rotate"
        revoke = BASE + "/" + identifier + "/revoke"
        external = Client(HTTP_HOST="localhost")

        def inspect(secret):
            return external.get(BASE + "/self", HTTP_AUTHORIZATION="Bearer " + secret)

        rotated = self.manage("post", rotate, data={}, key="rotate")
        self.assertEqual(rotated.status_code, 201, rotated.content)
        successor = rotated.json()
        self.assertEqual(successor["scopes"], issued["scopes"])
        self.assertEqual(successor["label"], issued["label"])
        self.assertNotEqual(successor["id"], identifier)
        self.assertEqual(inspect(issued["secret"]).status_code, 401)
        self.assertEqual(inspect(successor["secret"]).status_code, 200)
        self.assertEqual(self.manage("post", rotate, data={}, key="other").status_code, 409)
        self.assertEqual(self.manage("post", revoke, data={}).json()["status"], "revoked")
        self.assertEqual(inspect(successor["secret"]).status_code, 200)
        target = BASE + "/" + successor["id"] + "/revoke"
        self.assertEqual(self.manage("post", target, data={}).json()["status"], "revoked")
        self.assertEqual(self.manage("post", target, data={}).json()["status"], "revoked")
        self.assertEqual(inspect(successor["secret"]).status_code, 401)
        replay = self.manage("post", rotate, data={}, key="rotate")
        self.assertEqual(replay.status_code, 200)
        self.assertIsNone(replay.json()["secret"])
        self.assertEqual(replay.json()["status"], "revoked")
        self.assertEqual(ApiCredential.objects.count(), 2)
        self.assertEqual(CredentialLifecycleEntry.objects.count(), 3)
        self.assertEqual(Event.objects.count(), 1)
        for entry in CredentialLifecycleEntry.objects.all():
            self.assertEqual(entry.workspace_id, self.workspace)
            self.assertEqual(entry.actor_account_id, self.owner.pk)

    def test_foreign_target_and_expired_revoke(self):
        issued = self.issue().json()
        _, other_token, _ = make_account()
        other = service().create(other_token, "Other", "en", "key", "local", None).body["id"]
        self.client.cookies["modora_session"] = other_token
        for action in ("rotate", "revoke"):
            responses = [
                self.manage(
                    "post", f"{BASE}/{identifier}/{action}", data={}, key="key", workspace=other
                )
                for identifier in (issued["id"], str(uuid4()))
            ]
            self.assertEqual([r.status_code for r in responses], [404, 404])
            self.assertEqual(responses[0].json()["detail"], responses[1].json()["detail"])
        self.client.cookies["modora_session"] = self.token
        row = ApiCredential.objects.get(pk=issued["id"])
        row.expires_at = timezone.now() + timedelta(microseconds=1)
        row.save(update_fields=["expires_at"])
        row.expires_at = row.created_at + timedelta(microseconds=1)
        row.save(update_fields=["expires_at"])
        response = self.manage("post", f"{BASE}/{row.pk}/revoke", data={})
        self.assertEqual(response.json()["status"], "expired")
        self.assertEqual(CredentialLifecycleEntry.objects.count(), 1)
