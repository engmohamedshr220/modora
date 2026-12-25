import socket
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from django.db import transaction
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.integrations.application.events import record_event
from apps.integrations.bootstrap import webhook_management
from apps.integrations.models import WebhookDelivery, WebhookDeliveryAttempt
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
class DeliveryHistoryAndReplayTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service().create(self.token, "History WS", "en", "dh-ws-1", "local", None).body["id"]
        )
        self.other_account, self.other_token, _ = make_account()
        self.other_workspace_id = (
            service()
            .create(self.other_token, "Other WS", "en", "dh-ws-2", "local", None)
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
    def test_list_filters_detail_isolation_and_idempotent_replay(self, _mock_dns):
        wh = webhook_management()
        ep = wh.create_endpoint(
            self.token,
            self.workspace_id,
            "127.0.0.1",
            label="Audit Hook",
            url="https://hooks.example.com/audit",
            event_types=["workspace.updated"],
            key="dh-ep-1",
        ).endpoint

        now = timezone.now()
        with transaction.atomic():
            event = record_event(
                workspace_id=self.workspace_id,
                event_type="workspace.updated",
                occurred_at=now,
                request_id=uuid4(),
                actor_type="member",
                actor_id=self.account.pk,
                data={"currency": "USD"},
                enqueue=lambda _id: None,
            )

        delivery = WebhookDelivery.objects.get(event=event, endpoint_id=ep.id)
        delivery.status = "exhausted"
        delivery.attempt_count = 1
        delivery.next_retry_at = None
        delivery.last_attempt_at = now
        delivery.save()
        WebhookDeliveryAttempt.objects.create(
            delivery=delivery,
            attempt_number=1,
            started_at=now,
            finished_at=now + timedelta(milliseconds=50),
            response_status=500,
            error_code="http_500",
            duration_ms=50,
            request_id=event.request_id,
        )

        # List with filters
        listed = self.client.get(
            f"/v1/webhook_deliveries?status=exhausted&event_type=workspace.updated&endpoint_id={ep.id}",
            **self._headers(),
        )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["results"]), 1)
        self.assertEqual(listed.json()["results"][0]["event_id"], str(event.id))

        # Unpaired date range rejected with 400
        bad_date = self.client.get(
            "/v1/webhook_deliveries?created_from=2026-12-01T00:00:00Z",
            **self._headers(),
        )
        self.assertEqual(bad_date.status_code, 400)

        # Detail includes sanitized attempts
        detail = self.client.get(f"/v1/webhook_deliveries/{delivery.id}", **self._headers())
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(len(detail.json()["attempts"]), 1)
        self.assertEqual(detail.json()["attempts"][0]["error_code"], "http_500")

        # Cross-workspace isolation returns 404
        other_get = self.client.get(
            f"/v1/webhook_deliveries/{delivery.id}",
            **self._headers(workspace_id=self.other_workspace_id),
        )
        self.assertEqual(other_get.status_code, 404)

        # Replay schedules pending and preserves event_id & prior attempts
        replayed = self.client.post(
            f"/v1/webhook_deliveries/{delivery.id}/replay",
            data="{}",
            content_type="application/json",
            **self._headers(idempotency_key="rep-1"),
        )
        self.assertEqual(replayed.status_code, 202)
        self.assertEqual(replayed.json()["status"], "pending")
        self.assertEqual(replayed.json()["event_id"], str(event.id))
        self.assertEqual(WebhookDeliveryAttempt.objects.filter(delivery=delivery).count(), 1)

        # Idempotent replay returns 202 + Idempotent-Replayed: true
        replayed_again = self.client.post(
            f"/v1/webhook_deliveries/{delivery.id}/replay",
            data="{}",
            content_type="application/json",
            **self._headers(idempotency_key="rep-1"),
        )
        self.assertEqual(replayed_again.status_code, 202)
        self.assertEqual(replayed_again["Idempotent-Replayed"], "true")

        # Replaying a pending delivery with a new key returns 409 invalid_state_transition
        conflict = self.client.post(
            f"/v1/webhook_deliveries/{delivery.id}/replay",
            data="{}",
            content_type="application/json",
            **self._headers(idempotency_key="rep-2"),
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["code"], "invalid_state_transition")
