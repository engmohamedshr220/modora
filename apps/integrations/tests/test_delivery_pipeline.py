import hashlib
import hmac
import socket
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from django.db import transaction
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.utils import timezone

from apps.integrations.application.delivery import WebhookDeliveryService
from apps.integrations.application.events import record_event
from apps.integrations.bootstrap import webhook_management
from apps.integrations.domain.delivery import build_event_envelope, next_outcome, sign_payload
from apps.integrations.infrastructure.http_delivery import (
    DeliveryHttpResult,
    PinnedHttpWebhookSender,
)
from apps.integrations.infrastructure.webhooks import WebhookSecretCipher
from apps.integrations.models import Event, WebhookDelivery, WebhookDeliveryAttempt
from apps.workspaces.tests.helpers import make_account, service

_REAL_GETADDRINFO = socket.getaddrinfo


def _public_dns(host, port, *args, **kwargs):
    if host == "hooks.example.com":
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
    return _REAL_GETADDRINFO(host, port, *args, **kwargs)


class DeliveryDomainTests(SimpleTestCase):
    def test_envelope_signature_and_backoff(self):
        now = datetime(2026, 12, 23, 12, 0, 0, tzinfo=UTC)
        event_id = uuid4()
        raw = build_event_envelope(
            event_id=event_id,
            event_type="workspace.updated",
            version=1,
            occurred_at=now,
            workspace_id=uuid4(),
            request_id=uuid4(),
            actor_type="member",
            actor_id=uuid4(),
            data={"currency": "USD"},
        )
        sig_header = sign_payload(raw, ["whsec_new", "whsec_old"], 1700000000)
        parts = sig_header.split(",")
        self.assertEqual(parts[0], "t=1700000000")
        expected_new = hmac.new(b"whsec_new", b"1700000000." + raw, hashlib.sha256).hexdigest()
        expected_old = hmac.new(b"whsec_old", b"1700000000." + raw, hashlib.sha256).hexdigest()
        self.assertEqual(parts[1], f"v1={expected_new}")
        self.assertEqual(parts[2], f"v1={expected_old}")

        st1, retry1 = next_outcome(
            attempt_number=1, succeeded=False, max_attempts=5, backoff_seconds=(60, 300), now=now
        )
        self.assertEqual(st1, "pending")
        self.assertEqual(retry1, now + timedelta(seconds=60))

        st5, retry5 = next_outcome(
            attempt_number=5, succeeded=False, max_attempts=5, backoff_seconds=(60, 300), now=now
        )
        self.assertEqual(st5, "exhausted")
        self.assertIsNone(retry5)

        ok_st, ok_retry = next_outcome(
            attempt_number=2, succeeded=True, max_attempts=5, backoff_seconds=(60, 300), now=now
        )
        self.assertEqual(ok_st, "succeeded")
        self.assertIsNone(ok_retry)

    def test_pinned_sender_blocks_ssrf_and_redirects(self):
        def _metadata_dns(host, port, **kwargs):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port))]

        sender = PinnedHttpWebhookSender(resolver=_metadata_dns, allow_loopback_http=False)
        res = sender.send("https://hooks.example.com/events", b"{}", {})
        self.assertEqual(res.error_code, "ssrf_blocked")
        self.assertIsNone(res.response_status)

        class _RedirectHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1/other")
                self.end_headers()

            def log_message(self, format, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), _RedirectHandler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            loopback_sender = PinnedHttpWebhookSender(allow_loopback_http=True)
            redir = loopback_sender.send(f"http://127.0.0.1:{server.server_port}/hook", b"{}", {})
            self.assertEqual(redir.response_status, 302)
            self.assertEqual(redir.error_code, "redirect_not_allowed")
        finally:
            server.shutdown()
            server.server_close()


class _FakeSender:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def send(self, url, raw_body, headers):
        self.calls.append((url, raw_body, dict(headers)))
        return self.responses.pop(0)


@override_settings(
    WEBHOOK_SIGNING_SECRET_KEY=Fernet.generate_key().decode("ascii"),
    WEBHOOK_DELIVERY_MAX_ATTEMPTS=3,
    WEBHOOK_DELIVERY_BACKOFF_SECONDS=(60, 300),
)
class DeliveryOutboxAndRetryTests(TransactionTestCase):
    @patch("socket.getaddrinfo", side_effect=_public_dns)
    def test_outbox_rollback_leaves_zero_events_and_deliveries(self, _mock_dns):
        account, token, _ = make_account()
        workspace_id = service().create(token, "Outbox WS", "en", "ob-1", "local", None).body["id"]
        webhook_management().create_endpoint(
            token,
            workspace_id,
            "127.0.0.1",
            label="Active Hook",
            url="https://hooks.example.com/a",
            event_types=["workspace.updated"],
            key="ob-ep-1",
        )
        enqueued = []
        with self.assertRaises(RuntimeError), transaction.atomic():
            record_event(
                workspace_id=workspace_id,
                event_type="workspace.updated",
                occurred_at=timezone.now(),
                request_id=uuid4(),
                actor_type="member",
                actor_id=account.pk,
                data={"currency": "USD"},
                enqueue=enqueued.append,
            )
            raise RuntimeError("abort tx")

        self.assertEqual(enqueued, [])
        self.assertFalse(Event.objects.filter(type="workspace.updated").exists())
        self.assertFalse(WebhookDelivery.objects.exists())

    @patch("socket.getaddrinfo", side_effect=_public_dns)
    def test_signed_delivery_rotation_overlap_retries_exhaustion_and_sweep(self, _mock_dns):
        account, token, _ = make_account()
        workspace_id = service().create(token, "Retry WS", "en", "rt-1", "local", None).body["id"]
        wh = webhook_management()
        created = wh.create_endpoint(
            token,
            workspace_id,
            "127.0.0.1",
            label="Primary Hook",
            url="https://hooks.example.com/hook",
            event_types=["workspace.updated"],
            key="rt-ep-1",
        )
        rotated = wh.rotate_secret(
            token, workspace_id, created.endpoint.id, "127.0.0.1", key="rt-rot-1"
        )
        old_secret = created.signing_secret
        new_secret = rotated.signing_secret

        enqueued = []
        now = timezone.now()
        with transaction.atomic():
            event = record_event(
                workspace_id=workspace_id,
                event_type="workspace.updated",
                occurred_at=now,
                request_id=uuid4(),
                actor_type="member",
                actor_id=account.pk,
                data={"currency": "EUR"},
                enqueue=enqueued.append,
            )

        self.assertEqual(len(enqueued), 1)
        delivery_id = enqueued[0]

        sender = _FakeSender(
            [
                DeliveryHttpResult(500, "http_500", 12),
                DeliveryHttpResult(502, "http_502", 15),
                DeliveryHttpResult(503, "http_503", 18),
            ]
        )
        current_time = now
        delivery_svc = WebhookDeliveryService(
            WebhookSecretCipher(), sender, clock=lambda: current_time
        )

        # Attempt 1 -> pending (+60s)
        self.assertEqual(delivery_svc.deliver(delivery_id), "pending")
        # Attempt 2 -> pending (+300s)
        current_time = current_time + timedelta(seconds=61)
        self.assertEqual(delivery_svc.deliver(delivery_id), "pending")
        # Attempt 3 -> exhausted
        current_time = current_time + timedelta(seconds=301)
        self.assertEqual(delivery_svc.deliver(delivery_id), "exhausted")

        self.assertEqual(len(sender.calls), 3)
        self.assertEqual(WebhookDeliveryAttempt.objects.filter(delivery_id=delivery_id).count(), 3)
        # All 3 attempts carry identical Modora-Event-Id and dual v1= signatures
        for _, raw_body, headers in sender.calls:
            self.assertEqual(headers["Modora-Event-Id"], str(event.id))
            self.assertEqual(headers["Modora-Event-Type"], "workspace.updated")
            sig_parts = headers["Modora-Signature"].split(",")
            self.assertEqual(len(sig_parts), 3)  # t=..., v1=new, v1=old
            ts = sig_parts[0].split("=")[1]
            signed_bytes = f"{ts}.".encode("ascii") + raw_body
            v1_sigs = {p.split("=")[1] for p in sig_parts[1:]}
            self.assertIn(
                hmac.new(new_secret.encode("utf-8"), signed_bytes, hashlib.sha256).hexdigest(),
                v1_sigs,
            )
            self.assertIn(
                hmac.new(old_secret.encode("utf-8"), signed_bytes, hashlib.sha256).hexdigest(),
                v1_sigs,
            )

        # Sweep reclaims stale delivering rows
        WebhookDelivery.objects.filter(pk=delivery_id).update(
            status="delivering", last_attempt_at=current_time - timedelta(seconds=180)
        )
        swept = []
        count = delivery_svc.sweep_due_deliveries(swept.append, now=current_time)
        self.assertEqual(count, 1)
        self.assertEqual(swept, [delivery_id])
