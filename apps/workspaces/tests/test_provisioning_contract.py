import json
from unittest.mock import patch
from uuid import uuid4

from django.db import DatabaseError
from django.test import Client, TestCase, override_settings

from apps.integrations.models import Event
from apps.workspaces.application.ports import Admission, Unavailable
from apps.workspaces.models import Membership, ProvisioningReceipt, Workspace, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account

ORIGIN = "http://testserver"
CREATE = "/v1/workspaces"
OWNED = CREATE + "/owned"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class ProvisioningContractTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token
        self.csrf = self.client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        self.admission = patch(
            "apps.workspaces.infrastructure.rate_limits.WorkspaceAdmission.admit",
            return_value=Admission(True),
        )
        self.admit = self.admission.start()
        self.addCleanup(self.admission.stop)

    def post(self, body=None, key="key", **headers):
        return self.client.post(
            CREATE,
            data=json.dumps(
                body if body is not None else {"name": "Clinic", "default_locale": "en"}
            ),
            content_type="application/json",
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=self.csrf,
            HTTP_IDEMPOTENCY_KEY=key,
            **headers,
        )

    def test_replay_and_conflicts(self):
        original_id, next_id = str(uuid4()), str(uuid4())
        first = self.post(
            {"name": " e\u0301 ", "default_locale": "ar"}, HTTP_MODORA_REQUEST_ID=original_id
        )
        self.assertEqual(first.status_code, 201, first.content)
        replay = self.post(
            {"name": "é", "default_locale": "ar"},
            HTTP_MODORA_REQUEST_ID=next_id,
            HTTP_ACCEPT_LANGUAGE="ar",
        )
        self.assertEqual(replay.status_code, 201, replay.content)
        self.assertEqual(replay.json(), first.json())
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(replay["Modora-Request-Id"], next_id)
        self.assertEqual(Event.objects.get().request_id.hex, original_id.replace("-", ""))
        entry = WorkspaceAuditEntry.objects.get()
        member = Membership.objects.get()
        workspace = Workspace.objects.get()
        self.assertEqual(entry.workspace_id, workspace.pk)
        self.assertEqual(entry.actor_membership_id, member.pk)
        self.assertEqual(entry.request_id, Event.objects.get().request_id)
        self.assertEqual(entry.occurred_at, workspace.created_at)
        self.assertEqual(entry.action, "workspace.created")
        self.assertEqual(entry.changed_fields, [])
        self.assertEqual(
            self.post({"name": "Other", "default_locale": "ar"}).json()["code"],
            "idempotency_key_reused",
        )
        self.assertEqual(self.post(key="different").json()["code"], "workspace_already_owned")
        self.assertEqual(Workspace.objects.count(), 1)
        self.assertEqual(Membership.objects.count(), 1)
        self.assertEqual(ProvisioningReceipt.objects.count(), 1)
        self.assertEqual(WorkspaceAuditEntry.objects.count(), 1)

    def test_audit_failure_rolls_back_and_retry_succeeds(self):
        with patch(
            "apps.workspaces.application.audit.WorkspaceAuditEntry.objects.create",
            side_effect=DatabaseError("synthetic storage failure"),
        ):
            response = self.post()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "service_unavailable")
        self.assertNotIn("synthetic storage failure", response.content.decode())
        for model in (Workspace, Membership, ProvisioningReceipt, Event, WorkspaceAuditEntry):
            self.assertFalse(model.objects.exists())
        self.assertEqual(self.post().status_code, 201)
        for model in (Workspace, Membership, ProvisioningReceipt, Event, WorkspaceAuditEntry):
            self.assertEqual(model.objects.count(), 1)

    def test_invalid_bodies_and_localization(self):
        for raw in (
            b'{"name":"a","name":"b","default_locale":"en"}',
            b"\xff",
            b"[]",
            b'{"extra":1}',
        ):
            response = self.client.post(
                CREATE,
                data=raw,
                content_type="application/json",
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=self.csrf,
                HTTP_IDEMPOTENCY_KEY="key",
            )
            self.assertEqual(response.status_code, 400)
        response = self.client.post(
            CREATE,
            data=b"x" * 2049,
            content_type="application/json",
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=self.csrf,
            HTTP_IDEMPOTENCY_KEY="key",
        )
        self.assertEqual(response.status_code, 413)
        for key in ("", "a,b", "a" * 256, "a b"):
            self.assertEqual(self.post(key=key).status_code, 400)
        response = self.post(
            {"name": "\u202eprivate", "default_locale": "en"}, HTTP_ACCEPT_LANGUAGE="ar"
        )
        self.assertEqual(response.json()["errors"][0]["field"], "name")
        self.assertIn("أدخل", response.json()["errors"][0]["message"])
        self.assertNotIn("private", response.content.decode())
        self.assertFalse(Workspace.objects.exists())

    def test_admission_denial_and_outage_leave_read_available(self):
        self.admit.return_value = Admission(False, 17)
        response = self.post()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "17")
        self.admit.side_effect = Unavailable()
        self.assertEqual(self.post().status_code, 503)
        self.assertEqual(self.client.get(OWNED).json(), {"workspace": None})
        self.assertFalse(Workspace.objects.exists())
        self.assertFalse(Event.objects.exists())
