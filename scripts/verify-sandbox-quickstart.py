#!/usr/bin/env python3
"""Automated local verifier for the Modora Developer Quickstart."""

import hashlib
import hmac
import io
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "modora.settings")

import django  # noqa: E402

django.setup()

from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402

from apps.integrations.domain.delivery import build_event_envelope, sign_payload  # noqa: E402
from apps.integrations.infrastructure.http_delivery import PinnedHttpWebhookSender  # noqa: E402
from apps.integrations.models import ApiCredential, CredentialLifecycleEntry, Event  # noqa: E402
from apps.workspaces.models import Membership, Workspace  # noqa: E402


def verify_signature(raw_body: bytes, header: str, secret: str) -> bool:
    parts = [p.strip() for p in header.split(",") if "=" in p]
    timestamp = None
    sigs = []
    for part in parts:
        key, val = part.split("=", 1)
        if key == "t":
            timestamp = int(val)
        elif key == "v1":
            sigs.append(val)
    if timestamp is None or not sigs:
        return False
    expected = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("ascii") + raw_body,
        hashlib.sha256,
    ).hexdigest()
    return any(hmac.compare_digest(expected, s) for s in sigs)


def _check(condition: bool, message: str):
    if not condition:
        raise RuntimeError(message)


def main() -> int:
    os.environ["MODORA_SANDBOX_ENABLED"] = "1"
    out = io.StringIO()
    call_command("seed_sandbox", "--with-sample-event", "--json", stdout=out)
    seeded = json.loads(out.getvalue())
    workspace_id = seeded["workspace_id"]
    token = seeded["token"]

    try:
        client = Client()
        openapi = client.get("/v1/openapi.json")
        _check(openapi.status_code == 200, f"openapi failed: {openapi.status_code}")
        _check(openapi.json()["openapi"] == "3.1.0", "unexpected openapi version")

        self_resp = client.get(
            "/v1/api_credentials/self",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        _check(self_resp.status_code == 200, f"self failed: {self_resp.status_code}")
        _check(self_resp.json()["workspace_id"] == workspace_id, "workspace_id mismatch")

        ws_get = client.get(
            "/v1/workspaces/current",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        _check(ws_get.status_code == 200, f"ws get failed: {ws_get.status_code}")
        ws_patch = client.patch(
            "/v1/workspaces/current",
            data=json.dumps({"currency": "USD"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
            HTTP_IF_MATCH=ws_get["ETag"],
            HTTP_IDEMPOTENCY_KEY="qs-patch-1",
        )
        _check(ws_patch.status_code == 200, f"ws patch failed: {ws_patch.status_code}")
        _check(ws_patch.json()["currency"] == "USD", "currency update mismatch")

        received = []

        class _Receiver(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                received.append((body, self.headers.get("Modora-Signature", "")))
                self.send_response(200)
                self.end_headers()

            def log_message(self, format, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), _Receiver)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            event = Event.objects.get(pk=seeded["sample_event_id"])
            raw = build_event_envelope(
                event_id=event.id,
                event_type=event.type,
                version=event.version,
                occurred_at=event.occurred_at,
                workspace_id=event.workspace_id,
                request_id=event.request_id,
                actor_type=event.actor_type,
                actor_id=event.actor_id,
                data=event.data,
            )
            secret = "whsec_sandbox_quickstart_verification_secret"  # noqa: S105
            sig = sign_payload(raw, [secret], int(time.time()))
            sender = PinnedHttpWebhookSender(allow_loopback_http=True)
            res = sender.send(
                f"http://127.0.0.1:{server.server_port}/webhook",
                raw,
                {"Content-Type": "application/json", "Modora-Signature": sig},
            )
            _check(res.response_status == 200 and res.error_code is None, "delivery failed")
            _check(len(received) == 1, "expected 1 webhook delivery")
            _check(verify_signature(received[0][0], received[0][1], secret), "signature invalid")
        finally:
            server.shutdown()
            server.server_close()

        print("Sandbox quickstart verification passed.")
        return 0
    finally:
        Event.objects.filter(workspace_id=workspace_id).delete()
        CredentialLifecycleEntry.objects.filter(workspace_id=workspace_id).delete()
        ApiCredential.objects.filter(workspace_id=workspace_id).delete()
        Membership.objects.filter(workspace_id=workspace_id).delete()
        Workspace.objects.filter(pk=workspace_id).delete()


if __name__ == "__main__":
    sys.exit(main())
