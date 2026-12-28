from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

from django.db import connections
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.catalog.models import BookableResource, Location
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.application.entitlements import grant_resource_management
from apps.workspaces.models import WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
RESOURCES_URL = "/v1/resources"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class ResourceConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service().create(self.token, "Venue", "en", "key", "local", str(uuid4())).body["id"]
        )
        grant_resource_management(self.workspace_id)
        now = timezone.now()
        self.location = Location.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Main Venue"},
            kind="physical",
            time_zone="UTC",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="race-cred",
            scopes=["catalog:read", "catalog:write"],
            key="race-cred-1",
            request_id=str(uuid4()),
        )

    def _bearer_post(self, url, data, *, idempotency_key=None, if_match=None):
        client = Client()
        headers = {
            "secure": True,
            "HTTP_AUTHORIZATION": f"Bearer {self.cred.secret}",
        }
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        if if_match is not None:
            headers["HTTP_IF_MATCH"] = if_match
        return client.post(url, data=data, content_type="application/json", **headers)

    def test_concurrent_duplicate_code_creation(self):
        payload = {
            "location_id": str(self.location.pk),
            "name": {"en": "Pitch 1"},
            "code": "pitch-1",
            "resource_type": "court",
        }

        def attempt(idx):
            try:
                return self._bearer_post(
                    RESOURCES_URL, payload, idempotency_key=f"dup-race-{idx}"
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(attempt, (1, 2)))

        self.assertEqual(statuses, [201, 409])
        self.assertEqual(BookableResource.objects.filter(workspace_id=self.workspace_id).count(), 1)
        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace_id, type="resource.created").count(),
            1,
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action="resource.created"
            ).count(),
            1,
        )

    def test_concurrent_deactivate_vs_archive(self):
        created = self._bearer_post(
            RESOURCES_URL,
            {
                "location_id": str(self.location.pk),
                "name": {"en": "Room A"},
                "code": "room-a",
                "resource_type": "room",
            },
        )
        self.assertEqual(created.status_code, 201)
        res_id = created.json()["id"]

        def transition(action):
            try:
                return (
                    action,
                    self._bearer_post(
                        f"{RESOURCES_URL}/{res_id}/{action}",
                        {},
                        idempotency_key=f"race-{action}",
                    ).status_code,
                )
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = dict(pool.map(transition, ("deactivate", "archive")))

        # Either deactivate ran first then archive (200, 200) -> v3,
        # or archive ran first and blocked deactivate (409, 200) -> v2.
        self.assertEqual(results["archive"], 200)
        self.assertIn(results["deactivate"], (200, 409))

        resource = BookableResource.objects.get(pk=res_id)
        self.assertEqual(resource.status, "archived")
        expected_version = 3 if results["deactivate"] == 200 else 2
        self.assertEqual(resource.version, expected_version)
        self.assertEqual(
            Event.objects.filter(
                workspace_id=self.workspace_id, type__startswith="resource."
            ).count(),
            expected_version,
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action__startswith="resource."
            ).count(),
            expected_version,
        )

    def test_concurrent_credential_revocation_vs_write(self):
        def write_attempt():
            try:
                return self._bearer_post(
                    RESOURCES_URL,
                    {
                        "location_id": str(self.location.pk),
                        "name": {"en": "Bay 1"},
                        "code": "bay-1",
                        "resource_type": "bay",
                    },
                    idempotency_key="revoke-race-write",
                ).status_code
            finally:
                connections.close_all()

        def revoke_attempt():
            try:
                credential_management().revoke_credential(
                    self.token,
                    UUID(self.workspace_id),
                    self.cred.metadata.id,
                    "local",
                    request_id=str(uuid4()),
                )
                return True
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_write = pool.submit(write_attempt)
            f_revoke = pool.submit(revoke_attempt)
            write_status = f_write.result()
            revoked = f_revoke.result()

        self.assertTrue(revoked)
        self.assertIn(write_status, (201, 401))
        expected_count = 1 if write_status == 201 else 0
        self.assertEqual(
            BookableResource.objects.filter(workspace_id=self.workspace_id).count(),
            expected_count,
        )
