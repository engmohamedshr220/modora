import socket
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from cryptography.fernet import Fernet
from django.db import connections
from django.test import TransactionTestCase, override_settings

from apps.integrations.bootstrap import webhook_management
from apps.integrations.models import WebhookSigningSecret
from apps.workspaces.tests.helpers import make_account, service

_REAL_GETADDRINFO = socket.getaddrinfo


def _public_dns(host, port, *args, **kwargs):
    if host == "hooks.example.com":
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
    return _REAL_GETADDRINFO(host, port, *args, **kwargs)


@override_settings(WEBHOOK_SIGNING_SECRET_KEY=Fernet.generate_key().decode("ascii"))
class WebhookConcurrencyTests(TransactionTestCase):
    @patch("socket.getaddrinfo", side_effect=_public_dns)
    def test_concurrent_rotations_leave_exactly_one_primary_secret(self, _mock_dns):
        _, token, _ = make_account()
        workspace_id = service().create(token, "Conc WH", "en", "cwh-1", "local", None).body["id"]
        created = webhook_management().create_endpoint(
            token,
            workspace_id,
            "127.0.0.1",
            label="Primary",
            url="https://hooks.example.com/modora",
            event_types=["workspace.updated"],
            key="init-key",
        )
        endpoint_id = created.endpoint.id
        barrier = Barrier(2)

        def rotate(key):
            try:
                barrier.wait(timeout=5)
                return webhook_management().rotate_secret(
                    token, workspace_id, endpoint_id, "127.0.0.1", key=key
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(rotate, ["rot-a", "rot-b"]))

        self.assertEqual(len(results), 2)
        primaries = WebhookSigningSecret.objects.filter(
            endpoint_id=endpoint_id, expires_at__isnull=True, revoked_at__isnull=True
        )
        self.assertEqual(primaries.count(), 1)
        expired_overlap = WebhookSigningSecret.objects.filter(
            endpoint_id=endpoint_id, expires_at__isnull=False
        )
        self.assertEqual(expired_overlap.count(), 2)
