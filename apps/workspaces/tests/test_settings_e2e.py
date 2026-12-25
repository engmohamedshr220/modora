import hashlib
import hmac
import json
import socket
from datetime import timedelta
from unittest.mock import patch
from uuid import UUID

from cryptography.fernet import Fernet
from django.db import transaction
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.integrations.application.delivery import WebhookDeliveryService
from apps.integrations.application.events import record_workspace_updated
from apps.integrations.bootstrap import (
    credential_management,
    delivery_history_service,
    webhook_management,
)
from apps.integrations.infrastructure.http_delivery import DeliveryHttpResult
from apps.integrations.infrastructure.webhooks import WebhookSecretCipher
from apps.integrations.models import Event, WebhookDelivery
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://127.0.0.1:5173"
_REAL_GETADDRINFO = socket.getaddrinfo


def _public_dns(host, port, *args, **kwargs):
    if host == "hooks.example.com":
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
    return _REAL_GETADDRINFO(host, port, *args, **kwargs)


class _RecordingSender:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def send(self, url, raw_body, headers):
        self.calls.append((url, raw_body, dict(headers)))
        return self.responses.pop(0)


@override_settings(
    WEBHOOK_SIGNING_SECRET_KEY=Fernet.generate_key().decode("ascii"),
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    REGISTRATION_ORIGIN=ORIGIN,
    ALLOWED_HOSTS=["127.0.0.1", "localhost"],
    WEBHOOK_DELIVERY_MAX_ATTEMPTS=2,
    WEBHOOK_DELIVERY_BACKOFF_SECONDS=(60,),
)
class WorkspaceSettingsPhase2ExitCheckTests(TransactionTestCase):
    @patch("socket.getaddrinfo", side_effect=_public_dns)
    def test_all_six_phase2_exit_criteria(self, _mock_dns):
        _, session_token, _ = make_account()
        workspace = (
            service().create(session_token, "Exit Check WS", "en", "p2-exit-ws", "local", None).body
        )
        workspace_id = workspace["id"]

        # Issue scoped API credential (read + write)
        issued = credential_management().issue_credential(
            session_token,
            workspace_id,
            "127.0.0.1",
            label="ERP Sync",
            scopes=["workspace_settings:read", "workspace_settings:write"],
            key="p2-exit-cred-1",
            request_id=None,
        )
        bearer_token = issued.secret
        cred_id = issued.metadata.id

        # Subscribe webhook endpoint to workspace.updated
        hook = webhook_management().create_endpoint(
            session_token,
            workspace_id,
            "127.0.0.1",
            label="ERP Receiver",
            url="https://hooks.example.com/erp",
            event_types=["workspace.updated"],
            key="p2-exit-hook-1",
        )
        signing_secret = hook.signing_secret

        # 1. Bearer client reads & updates /v1/workspaces/current with If-Match & Idempotency-Key
        bearer_client = Client()
        get_resp = bearer_client.get(
            "/v1/workspaces/current",
            HTTP_HOST="127.0.0.1:5173",
            HTTP_AUTHORIZATION=f"Bearer {bearer_token}",
        )
        self.assertEqual(get_resp.status_code, 200)
        self.assertIn("Authorization", get_resp["Vary"])
        etag = get_resp["ETag"]

        patch_resp = bearer_client.patch(
            "/v1/workspaces/current",
            data=json.dumps({"currency": "USD"}),
            content_type="application/json",
            HTTP_HOST="127.0.0.1:5173",
            HTTP_AUTHORIZATION=f"Bearer {bearer_token}",
            HTTP_IF_MATCH=etag,
            HTTP_IDEMPOTENCY_KEY="p2-exit-patch-1",
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertEqual(patch_resp.json()["currency"], "USD")

        # Idempotent replay returns exact same response with Idempotent-Replayed: true
        replay_resp = bearer_client.patch(
            "/v1/workspaces/current",
            data=json.dumps({"currency": "USD"}),
            content_type="application/json",
            HTTP_HOST="127.0.0.1:5173",
            HTTP_AUTHORIZATION=f"Bearer {bearer_token}",
            HTTP_IF_MATCH=etag,
            HTTP_IDEMPOTENCY_KEY="p2-exit-patch-1",
        )
        self.assertEqual(replay_resp.status_code, 200)
        self.assertEqual(replay_resp["Idempotent-Replayed"], "true")
        self.assertEqual(replay_resp.json(), patch_resp.json())

        # 2. Signed receiver verifies workspace.updated signature, timestamp, event ID, actor.type
        delivery = WebhookDelivery.objects.get(workspace_id=workspace_id)
        sender = _RecordingSender([DeliveryHttpResult(200, None, 10)])
        delivery_svc = WebhookDeliveryService(WebhookSecretCipher(), sender)
        self.assertEqual(delivery_svc.deliver(delivery.id), "succeeded")
        _, raw_body, headers = sender.calls[0]
        body_json = json.loads(raw_body.decode("utf-8"))
        self.assertEqual(headers["Modora-Event-Id"], body_json["id"])
        self.assertEqual(headers["Modora-Event-Type"], "workspace.updated")
        self.assertEqual(body_json["actor"], {"type": "api_credential", "id": str(cred_id)})
        self.assertEqual(body_json["data"]["currency"], "USD")
        t_part, v1_part = headers["Modora-Signature"].split(",")
        ts = t_part.split("=")[1]
        expected_sig = hmac.new(
            signing_secret.encode("utf-8"),
            f"{ts}.".encode("ascii") + raw_body,
            hashlib.sha256,
        ).hexdigest()
        self.assertTrue(hmac.compare_digest(v1_part.split("=")[1], expected_sig))

        # 3. Cross-channel check: API change readable via session; session change visible via Bearer
        session_client = Client(enforce_csrf_checks=True)
        session_client.cookies["modora_session"] = session_token
        csrf_token = session_client.get(
            "/v1/identity/sessions/csrf", HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN=ORIGIN
        ).json()["csrf_token"]
        sess_get = session_client.get(
            "/v1/workspaces/current",
            HTTP_HOST="127.0.0.1:5173",
            HTTP_ORIGIN=ORIGIN,
            HTTP_MODORA_WORKSPACE=workspace_id,
        )
        self.assertEqual(sess_get.status_code, 200)
        self.assertEqual(sess_get.json()["currency"], "USD")

        sess_patch = session_client.patch(
            "/v1/workspaces/current",
            data=json.dumps({"currency": "SAR"}),
            content_type="application/json",
            HTTP_HOST="127.0.0.1:5173",
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=csrf_token,
            HTTP_MODORA_WORKSPACE=workspace_id,
            HTTP_IF_MATCH=sess_get["ETag"],
        )
        self.assertEqual(sess_patch.status_code, 200)
        reconcile = bearer_client.get(
            "/v1/workspaces/current",
            HTTP_HOST="127.0.0.1:5173",
            HTTP_AUTHORIZATION=f"Bearer {bearer_token}",
        )
        self.assertEqual(reconcile.status_code, 200)
        self.assertEqual(reconcile.json()["currency"], "SAR")

        # 4. Transaction rollback emits 0 events and 0 deliveries
        before_events = Event.objects.count()
        before_deliveries = WebhookDelivery.objects.count()
        with self.assertRaises(RuntimeError), transaction.atomic():
            record_workspace_updated(
                workspace_id=workspace_id,
                updated_at=timezone.now(),
                request_id=None,
                defaults={"default_locale": "en", "currency": "SAR", "time_zone": "UTC"},
                actor_type="api_credential",
                actor_id=cred_id,
            )
            raise RuntimeError("rollback")
        self.assertEqual(Event.objects.count(), before_events)
        self.assertEqual(WebhookDelivery.objects.count(), before_deliveries)

        # 5. Revoked credential immediately returns 401 authentication_required + WWW-Authenticate
        credential_management().revoke_credential(
            session_token, UUID(workspace_id), cred_id, "127.0.0.1", request_id=None
        )
        revoked_resp = bearer_client.get(
            "/v1/workspaces/current",
            HTTP_HOST="127.0.0.1:5173",
            HTTP_AUTHORIZATION=f"Bearer {bearer_token}",
        )
        self.assertEqual(revoked_resp.status_code, 401)
        self.assertEqual(revoked_resp["WWW-Authenticate"], "Bearer")
        self.assertEqual(revoked_resp.json()["code"], "authentication_required")

        # 6. Failed delivery retries with identical Modora-Event-Id and exhausted delivery replays
        second_delivery = (
            WebhookDelivery.objects.filter(workspace_id=workspace_id).exclude(pk=delivery.pk).get()
        )
        retry_sender = _RecordingSender(
            [
                DeliveryHttpResult(500, "http_500", 10),
                DeliveryHttpResult(500, "http_500", 10),
                DeliveryHttpResult(200, None, 10),
            ]
        )
        now = timezone.now()
        retry_svc = WebhookDeliveryService(WebhookSecretCipher(), retry_sender, clock=lambda: now)
        self.assertEqual(retry_svc.deliver(second_delivery.id), "pending")
        now = now + timedelta(seconds=61)
        self.assertEqual(retry_svc.deliver(second_delivery.id), "exhausted")

        # Replay exhausted delivery
        replayed = delivery_history_service().replay_delivery(
            session_token,
            UUID(workspace_id),
            second_delivery.id,
            "127.0.0.1",
            key="p2-exit-replay-1",
            enqueue=lambda _id: None,
        )
        self.assertEqual(replayed.body["status"], "pending")
        now = now + timedelta(seconds=1)
        self.assertEqual(retry_svc.deliver(second_delivery.id), "succeeded")
        event_ids = {call[2]["Modora-Event-Id"] for call in retry_sender.calls}
        self.assertEqual(len(event_ids), 1)
