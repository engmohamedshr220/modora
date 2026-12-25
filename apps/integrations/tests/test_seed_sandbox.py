import io
import json
import os
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings

from apps.integrations.models import ApiCredential, Event
from apps.workspaces.models import Workspace
from apps.workspaces.tests.helpers import make_account, service


class SeedSandboxCommandTests(TestCase):
    def test_refuses_to_run_when_sandbox_not_enabled(self):
        with (
            patch.dict(os.environ, {"MODORA_SANDBOX_ENABLED": "0"}),
            self.assertRaises(CommandError),
        ):
            call_command("seed_sandbox")

    @override_settings(
        PLATFORM_SESSION_LOOPBACK_HTTP=True,
        ALLOWED_HOSTS=["127.0.0.1", "localhost"],
    )
    def test_seeds_isolated_sandbox_without_touching_existing_workspaces(self):
        _, token, _ = make_account()
        real_ws_id = (
            service().create(token, "Real Workspace", "en", "real-1", "local", None).body["id"]
        )

        out = io.StringIO()
        with patch.dict(os.environ, {"MODORA_SANDBOX_ENABLED": "1"}):
            call_command("seed_sandbox", "--with-sample-event", "--json", stdout=out)

        data = json.loads(out.getvalue())
        self.assertTrue(data["account_email"].endswith("@sandbox.modora.invalid"))
        self.assertNotEqual(data["workspace_id"], real_ws_id)
        self.assertTrue(data["token"].startswith("mdc_"))
        self.assertIsNotNone(data["sample_event_id"])
        self.assertTrue(Workspace.objects.filter(pk=real_ws_id, name="Real Workspace").exists())
        self.assertTrue(ApiCredential.objects.filter(pk=data["credential_id"]).exists())
        self.assertTrue(Event.objects.filter(pk=data["sample_event_id"]).exists())

        client = Client()
        resp = client.get(
            "/v1/api_credentials/self",
            HTTP_HOST="127.0.0.1",
            HTTP_AUTHORIZATION=f"Bearer {data['token']}",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["workspace_id"], data["workspace_id"])
