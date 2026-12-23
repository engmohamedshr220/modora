from datetime import timedelta
from uuid import uuid4

from django.db import DatabaseError
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.workspaces.models import Membership, Workspace, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
CURRENT = "/v1/workspaces/current"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class SettingsContractTests(TestCase):
    def setUp(self):
        self.account, self.token, self.session = make_account()
        self.created = (
            service().create(self.token, "Clinic", "en", "key", "local", str(uuid4())).body
        )
        self.id = self.created["id"]
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token

    def read(self, **headers):
        return self.client.get(CURRENT, **({"HTTP_MODORA_WORKSPACE": self.id} | headers))

    def test_read_and_metadata_are_passive(self):
        response = self.read(HTTP_MODORA_REQUEST_ID=str(uuid4()))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json(), self.created)
        self.assertEqual(response["ETag"], f'"workspace-v1:{self.id}:{self.created["updated_at"]}"')
        self.assertEqual(response["Cache-Control"], "no-store")
        for name in ("Cookie", "Accept-Language", "Modora-Workspace"):
            self.assertIn(name, response["Vary"])
        self.assertTrue(response["Modora-Request-Id"])
        self.session.refresh_from_db()
        self.assertEqual(self.session.last_activity_at, self.session.issued_at)

    def test_hidden_scopes_are_indistinguishable(self):
        other, other_token, _ = make_account()
        hidden = self.read(HTTP_MODORA_WORKSPACE=str(uuid4()))
        self.client.cookies["modora_session"] = other_token
        denied = self.read()
        Membership.objects.create(workspace_id=self.id, user=other, role="member", status="active")
        member = self.read()
        self.client.cookies["modora_session"] = self.token
        Membership.objects.filter(workspace_id=self.id, user=self.account).update(status="inactive")
        inactive = self.read()
        Membership.objects.filter(workspace_id=self.id, user=self.account).delete()
        absent = self.read()
        self.assertEqual(self.client.get("/v1/workspaces/owned").status_code, 404)
        for response in (hidden, denied, member, inactive, absent):
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json()["code"], "not_found")
            self.assertNotIn("ETag", response)

    def test_transport_and_session(self):
        for value in ("", self.id.upper(), "not-a-uuid", self.id + "," + self.id):
            self.assertEqual(self.read(HTTP_MODORA_WORKSPACE=value).status_code, 400)
        self.assertEqual(self.client.get(CURRENT).json()["errors"][0]["code"], "required")
        self.assertEqual(
            self.client.get(CURRENT + "?x=1", HTTP_MODORA_WORKSPACE=self.id).status_code, 400
        )
        self.assertEqual(
            self.client.generic("GET", CURRENT, b"x", HTTP_MODORA_WORKSPACE=self.id).status_code,
            400,
        )
        for headers in (
            {"HTTP_ORIGIN": "https://evil.example"},
            {"HTTP_AUTHORIZATION": "Bearer x"},
            {"HTTP_HOST": "evil.example"},
        ):
            self.assertEqual(self.read(**headers).status_code, 403)
        response = self.client.options(CURRENT, HTTP_MODORA_WORKSPACE=self.id, HTTP_ORIGIN=ORIGIN)
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "GET, PATCH")
        self.assertEqual(self.client.patch(CURRENT, HTTP_ORIGIN=ORIGIN).status_code, 403)
        self.assertEqual(
            self.client.get("/v1/workspaces/owned", HTTP_MODORA_WORKSPACE=self.id).status_code, 403
        )
        self.session.issued_at = timezone.now() - timedelta(minutes=20)
        self.session.last_activity_at = self.session.issued_at
        self.session.idle_expires_at = timezone.now() - timedelta(seconds=1)
        self.session.save(update_fields=["issued_at", "last_activity_at", "idle_expires_at"])
        self.assertEqual(self.read().status_code, 401)
        self.session.delete()
        self.assertEqual(self.read().status_code, 401)

    def patch(self, data, tag=None, **headers):
        csrf = self.client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        common = {
            "HTTP_MODORA_WORKSPACE": self.id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": csrf,
        }
        if tag is not None:
            common["HTTP_IF_MATCH"] = tag
        return self.client.patch(
            CURRENT, data=data, content_type="application/json", **(common | headers)
        )

    def test_patch_contract(self):
        import json
        from unittest.mock import patch

        from apps.integrations.models import Event
        from apps.workspaces.application.ports import Admission

        tag = self.read()["ETag"]
        with patch(
            "apps.workspaces.infrastructure.rate_limits.SettingsAdmission.admit",
            return_value=Admission(True),
        ) as admit:
            for body, supplied, status in (
                ('{"currency":"USD"}', None, 428),
                ('{"currency":"USD"}', "*", 400),
                ('{"currency":"USD"}', "W/" + tag, 400),
                ('{"currency":"USD"}', tag + "," + tag, 400),
                ('{"currency":"USD","currency":"EGP"}', tag, 400),
                ('{"currency":null}', tag, 400),
                ("{}", tag, 400),
                ("[]", tag, 400),
                ('{"name":"x"}', tag, 400),
                ("x" * 2049, tag, 413),
                (b"\xff", tag, 400),
            ):
                with self.subTest(body=str(body)[:30], status=status):
                    self.assertEqual(self.patch(body, supplied).status_code, status)
            invalid = self.patch(
                '{"time_zone":"UTC","currency":"usd","default_locale":"EN"}',
                tag,
                HTTP_ACCEPT_LANGUAGE="ar",
            )
            self.assertEqual(invalid.status_code, 400)
            self.assertEqual(
                [e["field"] for e in invalid.json()["errors"]],
                ["default_locale", "currency", "time_zone"],
            )
            self.assertIn("أدخل", invalid.json()["errors"][0]["message"])
            admit.assert_not_called()
            changed = self.patch(json.dumps({"currency": "USD"}), tag)
            self.assertEqual(changed.status_code, 200, changed.content)
            self.assertNotEqual(changed["ETag"], tag)
            self.assertEqual(self.patch('{"currency":"USD"}', tag).status_code, 412)
            self.assertEqual(self.patch('{"currency":"USD"}', changed["ETag"]).status_code, 200)
            self.assertEqual(Event.objects.filter(type="workspace.updated").count(), 1)

    def test_admission_and_authority_fail_closed(self):
        from unittest.mock import patch

        from apps.integrations.models import Event
        from apps.workspaces.application.ports import Admission, Unavailable

        tag = self.read()["ETag"]
        with patch(
            "apps.workspaces.infrastructure.rate_limits.SettingsAdmission.admit",
            return_value=Admission(False, 17),
        ) as admit:
            response = self.patch('{"currency":"USD"}', tag)
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response["Retry-After"], "17")
            admit.side_effect = Unavailable()
            self.assertEqual(self.patch('{"currency":"USD"}', tag).status_code, 503)
            self.assertEqual(self.read().status_code, 200)
            Membership.objects.filter(workspace_id=self.id, user=self.account).update(
                status="inactive"
            )
            self.assertEqual(self.patch('{"currency":"USD"}', tag).status_code, 404)
            self.assertEqual(admit.call_count, 2)
        self.assertFalse(Event.objects.filter(type="workspace.updated").exists())

    def test_audit_failure_rolls_back_and_retry_succeeds(self):
        from unittest.mock import patch

        from apps.integrations.models import Event

        original = self.read()
        with patch(
            "apps.workspaces.application.audit.WorkspaceAuditEntry.objects.create",
            side_effect=DatabaseError("synthetic storage failure"),
        ):
            response = self.patch('{"currency":"USD"}', original["ETag"])
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "service_unavailable")
        self.assertNotIn("synthetic storage failure", response.content.decode())
        self.assertEqual(self.read().json(), original.json())
        self.assertEqual(self.read()["ETag"], original["ETag"])
        self.assertFalse(Event.objects.filter(type="workspace.updated").exists())
        self.assertFalse(
            WorkspaceAuditEntry.objects.filter(action="workspace.settings_updated").exists()
        )
        self.assertEqual(self.patch('{"currency":"USD"}', original["ETag"]).status_code, 200)
        self.assertEqual(Event.objects.filter(type="workspace.updated").count(), 1)
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(action="workspace.settings_updated").count(), 1
        )
        self.assertEqual(Workspace.objects.get(pk=self.id).currency, "USD")
