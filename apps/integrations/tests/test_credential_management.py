from urllib.parse import urlsplit
from uuid import uuid4

from django.test import TestCase, override_settings

from apps.integrations.models import ApiCredential, CredentialLifecycleEntry, Event
from apps.integrations.tests.helpers import BASE, CredentialFixture
from apps.workspaces.models import Membership
from apps.workspaces.tests.helpers import make_account, service


@override_settings(
    ALLOWED_HOSTS=["localhost"],
    REGISTRATION_ORIGIN="http://localhost",
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class CredentialManagementTests(CredentialFixture, TestCase):
    def test_issue_replay_and_pagination(self):
        first = self.issue(" e\u0301 ", ["workspace_settings:write", "workspace_settings:read"])
        self.assertEqual(first.status_code, 201, first.content)
        data = first.json()
        self.assertEqual(data["label"], "é")
        self.assertEqual(data["scopes"], ["workspace_settings:read", "workspace_settings:write"])
        self.assertTrue(data["secret"].startswith("mdc_"))
        self.assertEqual(first["Cache-Control"], "no-store")
        replay = self.issue("é", ["workspace_settings:read", "workspace_settings:write"])
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertIsNone(replay.json()["secret"])
        self.assertEqual(self.issue("different").json()["code"], "idempotency_key_reused")
        self.assertEqual(ApiCredential.objects.count(), 1)
        self.assertEqual(CredentialLifecycleEntry.objects.count(), 1)
        self.issue("Second", key="second")
        self.issue("Third", key="third")
        page = self.manage(path=BASE + "?limit=2").json()
        self.assertEqual(len(page["results"]), 2)
        self.assertIsNone(page["previous"])
        link = urlsplit(page["next"])
        last = self.manage(path=link.path + "?" + link.query).json()
        self.assertEqual(len(last["results"]), 1)
        self.assertIsNone(last["next"])
        link = urlsplit(last["previous"])
        back = self.manage(path=link.path + "?" + link.query).json()
        self.assertEqual(back["results"], page["results"])
        self.assertNotIn(data["secret"], str(page) + str(last))
        self.assertNotIn("secret_digest", str(page))
        self.assertEqual(Event.objects.count(), 1)

    def test_authority_and_input(self):
        other, other_token, _ = make_account()
        other_workspace = (
            service().create(other_token, "Other", "en", "key", "local", None).body["id"]
        )
        Membership.objects.create(
            workspace_id=other_workspace, user=self.owner, role="member", status="active"
        )
        unknown = self.manage(workspace=uuid4())
        denied = self.manage(workspace=other_workspace)
        self.assertEqual((unknown.status_code, denied.status_code), (404, 404))
        self.assertEqual(unknown.json()["detail"], denied.json()["detail"])
        for data, key in (
            ({"label": "x", "scopes": []}, "k"),
            ({"label": "x", "scopes": ["workspace_settings:read"] * 2}, "k"),
            ({"label": "x", "scopes": ["bad"]}, "k"),
            ({"label": "x", "scopes": ["workspace_settings:read"], "extra": 1}, "k"),
            ({"label": "x", "scopes": ["workspace_settings:read"]}, "bad key"),
            ('{"label":"x","label":"y","scopes":[]}', "k"),
        ):
            response = self.manage("post", data=data, key=key)
            self.assertEqual(response.status_code, 400, response.content)
        for query in ("?limit=0", "?limit=101", "?limit=1&limit=2", "?cursor=bad", "?other=x"):
            self.assertEqual(self.manage(path=BASE + query).status_code, 400)
        self.assertEqual(self.manage(HTTP_AUTHORIZATION="Bearer invalid").status_code, 403)
        self.assertEqual(
            self.manage("post", data={}, key="x", HTTP_X_CSRFTOKEN="").status_code, 403
        )
        self.assertFalse(ApiCredential.objects.exists())
        self.assertFalse(CredentialLifecycleEntry.objects.exists())
        Membership.objects.filter(workspace_id=self.workspace, user=self.owner).update(
            status="inactive"
        )
        self.assertEqual(self.issue().status_code, 404)
        self.client.cookies.pop("modora_session")
        self.assertEqual(self.manage().status_code, 401)

    def test_cursor_cannot_cross_workspace(self):
        self.issue(key="one")
        self.issue(key="two")
        link = urlsplit(self.manage(path=BASE + "?limit=1").json()["next"])
        _, token, _ = make_account()
        other = service().create(token, "Other", "en", "key", "local", None).body["id"]
        self.client.cookies["modora_session"] = token
        response = self.manage(path=link.path + "?" + link.query, workspace=other)
        self.assertEqual(response.status_code, 400)
