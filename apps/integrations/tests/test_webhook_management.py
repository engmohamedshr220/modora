import json
import socket
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.test import Client, TestCase, override_settings

from apps.integrations.models import WebhookEndpoint, WebhookSigningSecret
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://127.0.0.1:5173"
_REAL_GETADDRINFO = socket.getaddrinfo


def _public_dns(host, port, *args, **kwargs):
    if host == "hooks.example.com":
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
    return _REAL_GETADDRINFO(host, port, *args, **kwargs)


@override_settings(
    WEBHOOK_SIGNING_SECRET_KEY=Fernet.generate_key().decode("ascii"),
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    REGISTRATION_ORIGIN=ORIGIN,
    ALLOWED_HOSTS=["127.0.0.1", "localhost"],
)
class WebhookManagementTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Hooks Workspace", "en", "wh-ws-1", "local", None)
            .body["id"]
        )
        self.other_account, self.other_token, _ = make_account()
        self.other_workspace_id = (
            service()
            .create(self.other_token, "Other Workspace", "en", "wh-ws-2", "local", None)
            .body["id"]
        )

        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token
        csrf_resp = self.client.get(
            "/v1/identity/sessions/csrf",
            HTTP_HOST="127.0.0.1:5173",
            HTTP_ORIGIN=ORIGIN,
        )
        self.csrf_token = csrf_resp.json()["csrf_token"]

    def _headers(self, workspace_id=None, idempotency_key=None):
        headers = {
            "HTTP_HOST": "127.0.0.1:5173",
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self.csrf_token,
            "HTTP_MODORA_WORKSPACE": workspace_id or self.workspace_id,
        }
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        return headers

    @patch("socket.getaddrinfo", side_effect=_public_dns)
    def test_crud_idempotency_rotation_toggle_and_isolation(self, _mock_dns):
        payload = {
            "label": "CRM Sync",
            "url": "https://hooks.example.com/modora",
            "event_types": ["workspace.updated"],
        }
        created = self.client.post(
            "/v1/webhook_endpoints",
            data=json.dumps(payload),
            content_type="application/json",
            **self._headers(idempotency_key="wh-create-1"),
        )
        self.assertEqual(created.status_code, 201)
        body = created.json()
        self.assertIn("signing_secret", body)
        self.assertTrue(body["signing_secret"].startswith("whsec_"))
        self.assertEqual(body["status"], "active")
        endpoint_id = body["id"]

        # Plaintext secret must not be stored in DB
        secret_row = WebhookSigningSecret.objects.get(endpoint_id=endpoint_id)
        self.assertNotIn(body["signing_secret"], secret_row.encrypted_secret)

        # Replay returns 200 + Idempotent-Replayed: true with NO signing_secret
        replayed = self.client.post(
            "/v1/webhook_endpoints",
            data=json.dumps(payload),
            content_type="application/json",
            **self._headers(idempotency_key="wh-create-1"),
        )
        self.assertEqual(replayed.status_code, 200)
        self.assertEqual(replayed["Idempotent-Replayed"], "true")
        self.assertNotIn("signing_secret", replayed.json())
        self.assertEqual(replayed.json()["id"], endpoint_id)

        # List and GET never expose signing_secret
        listed = self.client.get("/v1/webhook_endpoints?limit=10", **self._headers())
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["results"]), 1)
        self.assertNotIn("signing_secret", listed.json()["results"][0])

        # PATCH updates label/event_types, rejects status
        patched = self.client.patch(
            f"/v1/webhook_endpoints/{endpoint_id}",
            data=json.dumps(
                {"label": "CRM Sync v2", "event_types": ["workspace.created", "workspace.updated"]}
            ),
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["label"], "CRM Sync v2")

        bad_patch = self.client.patch(
            f"/v1/webhook_endpoints/{endpoint_id}",
            data=json.dumps({"status": "disabled"}),
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(bad_patch.status_code, 400)

        # Rotate secret reveals new secret once, sets 24h overlap, replay omits secret
        rotated = self.client.post(
            f"/v1/webhook_endpoints/{endpoint_id}/rotate_secret",
            data="{}",
            content_type="application/json",
            **self._headers(idempotency_key="wh-rot-1"),
        )
        self.assertEqual(rotated.status_code, 200)
        self.assertIn("signing_secret", rotated.json())
        self.assertIsNotNone(rotated.json()["signing_secret_overlap_until"])

        rot_replay = self.client.post(
            f"/v1/webhook_endpoints/{endpoint_id}/rotate_secret",
            data="{}",
            content_type="application/json",
            **self._headers(idempotency_key="wh-rot-1"),
        )
        self.assertEqual(rot_replay.status_code, 200)
        self.assertEqual(rot_replay["Idempotent-Replayed"], "true")
        self.assertNotIn("signing_secret", rot_replay.json())

        # Disable / enable idempotent
        disabled = self.client.post(
            f"/v1/webhook_endpoints/{endpoint_id}/disable",
            data="{}",
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(disabled.status_code, 200)
        self.assertEqual(disabled.json()["status"], "disabled")

        enabled = self.client.post(
            f"/v1/webhook_endpoints/{endpoint_id}/enable",
            data="{}",
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(enabled.status_code, 200)
        self.assertEqual(enabled.json()["status"], "active")

        # Cross-workspace isolation returns 404
        other_get = self.client.get(
            f"/v1/webhook_endpoints/{endpoint_id}",
            **self._headers(workspace_id=self.other_workspace_id),
        )
        self.assertEqual(other_get.status_code, 404)

    @override_settings(WEBHOOK_SIGNING_SECRET_KEY="")
    @patch("socket.getaddrinfo", side_effect=_public_dns)
    def test_missing_encryption_key_fails_closed_503(self, _mock_dns):
        resp = self.client.post(
            "/v1/webhook_endpoints",
            data=json.dumps(
                {
                    "label": "No Key",
                    "url": "https://hooks.example.com/modora",
                    "event_types": ["workspace.updated"],
                }
            ),
            content_type="application/json",
            **self._headers(idempotency_key="wh-no-key"),
        )
        self.assertEqual(resp.status_code, 503)
        self.assertFalse(WebhookEndpoint.objects.exists())
