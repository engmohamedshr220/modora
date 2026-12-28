from uuid import uuid4

from django.test import Client, TestCase, override_settings

from apps.crm.domain.pipeline import default_stages
from apps.crm.models import Pipeline
from apps.crm.tests.test_deal_api import ORIGIN, ApiFixtures


def stages():
    return [
        {key: stage[key] for key in ("code", "label_en", "label_ar", "state", "position")}
        for stage in default_stages()
        if stage["kind"] == "open"
    ]


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class PipelineApiTests(ApiFixtures, TestCase):
    def put(self, data, *, client=None, key="pipeline", etag='"v0"'):
        client = client or self.client
        return client.put(
            "/v1/pipeline",
            data=data,
            content_type="application/json",
            **self.headers(client=client, key=key, etag=etag),
        )

    def test_revision_replay_validation_and_no_store(self):
        read = self.client.get("/v1/pipeline", HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(read.status_code, 200, read.content)
        self.assertEqual(read["ETag"], '"v0"')
        self.assertEqual(read["Cache-Control"], "no-store")
        self.assertFalse(Pipeline.objects.exists())
        edited = stages()
        edited[0]["label_en"] = "Discovery"
        saved = self.put({"stages": edited})
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(saved["ETag"], '"v1"')
        replay = self.put({"stages": edited})
        self.assertEqual(replay.json(), saved.json())
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(self.put({"stages": stages()}).json()["code"], "idempotency_key_reused")
        self.assertEqual(self.put({"stages": edited}, key="stale").status_code, 412)
        self.assertEqual(
            self.put({"stages": edited}, key="missing-tag", etag=None).status_code, 428
        )
        self.assertEqual(self.put({"stages": edited}, key="weak", etag='W/"v1"').status_code, 400)
        self.assertEqual(
            self.put({"stages": edited, "extra": 1}, key="extra", etag='"v1"').status_code, 400
        )
        self.assertEqual(
            self.client.get(
                "/v1/pipeline?unknown=1", HTTP_MODORA_WORKSPACE=self.workspace_id
            ).status_code,
            400,
        )

    def test_occupied_stage_conflict_reveals_only_code(self):
        lead = self.lead()
        self.assertEqual(self.convert(lead).status_code, 201)
        changed = stages()
        changed[0]["state"] = "archived"
        changed[0]["position"] = None
        changed[1]["position"] = 0
        changed[2]["position"] = 1
        result = self.put({"stages": changed})
        self.assertEqual(result.status_code, 409, result.content)
        self.assertEqual(result.json()["code"], "stage_occupied")
        self.assertEqual(result.json()["stage_code"], "qualified")
        self.assertNotIn("Private", result.content.decode())
        self.assertEqual(Pipeline.objects.get(workspace_id=self.workspace_id).version, 0)

    def test_session_owner_only_and_independent_bearer_scopes(self):
        for role in ("provider", "receptionist"):
            client = self.member(role)
            self.assertEqual(
                client.get("/v1/pipeline", HTTP_MODORA_WORKSPACE=self.workspace_id).status_code, 200
            )
            response = self.put({"stages": stages()}, client=client, key=str(uuid4()))
            self.assertEqual(response.status_code, 403)
        reader = self.credential(["deals:read"])
        writer = self.credential(["pipeline:write"])
        bearer = Client()
        self.assertEqual(
            bearer.get(
                "/v1/pipeline", HTTP_AUTHORIZATION=f"Bearer {reader}", secure=True
            ).status_code,
            200,
        )
        self.assertEqual(
            bearer.get(
                "/v1/pipeline", HTTP_AUTHORIZATION=f"Bearer {writer}", secure=True
            ).status_code,
            403,
        )
        changed = stages()
        changed[0]["label_en"] = "Discovery"
        saved = bearer.put(
            "/v1/pipeline",
            data={"stages": changed},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {writer}",
            HTTP_IDEMPOTENCY_KEY="bearer-pipeline",
            HTTP_IF_MATCH='"v0"',
            secure=True,
        )
        self.assertEqual(saved.status_code, 200, saved.content)
        denied = bearer.put(
            "/v1/pipeline",
            data={"stages": changed},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {reader}",
            HTTP_IDEMPOTENCY_KEY="denied",
            HTTP_IF_MATCH='"v1"',
            secure=True,
        )
        self.assertEqual(denied.status_code, 403)
