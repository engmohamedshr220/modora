from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings

from apps.catalog.models import ProviderAssignment
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.domain.entitlements import SERVICE_CATALOG
from apps.workspaces.models import WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
PROVIDERS_URL = "/v1/providers"
ASSIGNMENTS_URL = "/v1/provider_assignments"


def _grant_catalog(workspace_id):
    WorkspaceEntitlement.objects.update_or_create(
        workspace_id=workspace_id,
        module_code=SERVICE_CATALOG,
        defaults={"is_enabled": True, "unit_limit": 10},
    )


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class ProviderAssignmentApiTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service().create(self.token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        )
        _grant_catalog(self.workspace_id)
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token

    def _csrf(self):
        return self.client.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def _headers(self, *, token=None, workspace_id=None, if_match=None, idempotency_key=None):
        if token is not None:
            self.client.cookies["modora_session"] = token
        headers = {
            "HTTP_MODORA_WORKSPACE": workspace_id or self.workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self._csrf(),
        }
        if if_match is not None:
            headers["HTTP_IF_MATCH"] = if_match
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        return headers

    def _create_location_and_service(self, *, workspace_id=None, token=None):
        ws = workspace_id or self.workspace_id
        loc = self.client.post(
            "/v1/locations",
            data={"name": {"en": "Branch"}, "kind": "physical", "time_zone": "Africa/Cairo"},
            content_type="application/json",
            **self._headers(token=token, workspace_id=ws),
        )
        self.assertEqual(loc.status_code, 201)
        svc = self.client.post(
            "/v1/services",
            data={"name": {"en": "Consult"}, "duration_minutes": 30, "currency": "EGP"},
            content_type="application/json",
            **self._headers(token=token, workspace_id=ws),
        )
        self.assertEqual(svc.status_code, 201)
        return loc.json()["id"], svc.json()["id"]

    def test_provider_self_link_update_and_assignment_lifecycle(self):
        loc_id, svc_id = self._create_location_and_service()

        created = self.client.post(
            PROVIDERS_URL,
            data={
                "display_name": {"en": "Dr. Layla", "ar": "د. ليلى"},
                "link_current_member": True,
            },
            content_type="application/json",
            **self._headers(idempotency_key="prov-1"),
        )
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created["ETag"], '"v1"')
        prov_body = created.json()
        self.assertIsNotNone(prov_body["membership_id"])
        prov_id = prov_body["id"]

        # Duplicate self-link in same workspace -> 409 conflict
        dup_member = self.client.post(
            PROVIDERS_URL,
            data={"display_name": {"en": "Dr. Layla 2"}, "link_current_member": True},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(dup_member.status_code, 409)

        # Patch provider with ETag
        self.assertEqual(
            self.client.patch(
                f"{PROVIDERS_URL}/{prov_id}",
                data={"is_active": False},
                content_type="application/json",
                **self._headers(),
            ).status_code,
            428,
        )
        patched = self.client.patch(
            f"{PROVIDERS_URL}/{prov_id}",
            data={"is_active": False},
            content_type="application/json",
            **self._headers(if_match='"v1"'),
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched["ETag"], '"v2"')
        self.assertEqual(Event.objects.filter(type="provider.updated").count(), 1)

        # Assign provider to service + location
        assigned = self.client.post(
            ASSIGNMENTS_URL,
            data={"provider_id": prov_id, "service_id": svc_id, "location_id": loc_id},
            content_type="application/json",
            **self._headers(idempotency_key="assign-1"),
        )
        self.assertEqual(assigned.status_code, 201, assigned.content)
        assign_id = assigned.json()["id"]

        # Duplicate assignment without same idempotency key -> 409 conflict
        dup_assign = self.client.post(
            ASSIGNMENTS_URL,
            data={"provider_id": prov_id, "service_id": svc_id, "location_id": loc_id},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(dup_assign.status_code, 409)

        # List assignments with filters
        listed = self.client.get(
            f"{ASSIGNMENTS_URL}?provider_id={prov_id}&service_id={svc_id}&location_id={loc_id}",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["results"]), 1)

        # Delete assignment -> 204 + provider.unassigned event
        deleted = self.client.delete(
            f"{ASSIGNMENTS_URL}/{assign_id}",
            **self._headers(),
        )
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(ProviderAssignment.objects.filter(pk=assign_id).exists())
        self.assertEqual(Event.objects.filter(type="provider.unassigned").count(), 1)

        # Deleting again -> 404
        self.assertEqual(
            self.client.delete(f"{ASSIGNMENTS_URL}/{assign_id}", **self._headers()).status_code,
            404,
        )

    def test_cross_tenant_i3_returns_404_and_bearer_works(self):
        loc_id, svc_id = self._create_location_and_service()
        prov_id = self.client.post(
            PROVIDERS_URL,
            data={"display_name": {"en": "Dr. A"}},
            content_type="application/json",
            **self._headers(),
        ).json()["id"]

        _, other_token, _ = make_account()
        other_ws = (
            service().create(other_token, "Other", "en", "key", "local", str(uuid4())).body["id"]
        )
        _grant_catalog(other_ws)
        other_loc, other_svc = self._create_location_and_service(
            workspace_id=other_ws, token=other_token
        )

        # Attempting to assign workspace A's provider to workspace B's service/location -> 404
        cross_assign = self.client.post(
            ASSIGNMENTS_URL,
            data={"provider_id": prov_id, "service_id": other_svc, "location_id": loc_id},
            content_type="application/json",
            **self._headers(token=self.token, workspace_id=self.workspace_id),
        )
        self.assertEqual(cross_assign.status_code, 404)

        # Bearer credential
        write_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="Prov Writer",
            scopes=["catalog:read", "catalog:write"],
            key="prov-write-1",
            request_id=str(uuid4()),
        )
        bearer = Client()
        b_assign = bearer.post(
            ASSIGNMENTS_URL,
            data={"provider_id": prov_id, "service_id": svc_id, "location_id": loc_id},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            secure=True,
        )
        self.assertEqual(b_assign.status_code, 201)
        self.assertEqual(
            bearer.delete(
                f"{ASSIGNMENTS_URL}/{b_assign.json()['id']}",
                HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
                secure=True,
            ).status_code,
            204,
        )


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class ProviderAssignmentConcurrencyTests(TransactionTestCase):
    def test_concurrent_duplicate_assignment_allows_only_one(self):
        _, token, _ = make_account()
        workspace_id = (
            service().create(token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        )
        _grant_catalog(workspace_id)

        c = Client(enforce_csrf_checks=True)
        c.cookies["modora_session"] = token
        csrf = c.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        headers = {
            "HTTP_MODORA_WORKSPACE": workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": csrf,
        }
        loc_id = c.post(
            "/v1/locations",
            data={"name": {"en": "L1"}, "kind": "physical", "time_zone": "UTC"},
            content_type="application/json",
            **headers,
        ).json()["id"]
        svc_id = c.post(
            "/v1/services",
            data={"name": {"en": "S1"}, "duration_minutes": 30, "currency": "EGP"},
            content_type="application/json",
            **headers,
        ).json()["id"]
        prov_id = c.post(
            PROVIDERS_URL,
            data={"display_name": {"en": "P1"}},
            content_type="application/json",
            **headers,
        ).json()["id"]

        def _worker(_):
            connections.close_all()
            try:
                wc = Client(enforce_csrf_checks=True)
                wc.cookies["modora_session"] = token
                w_csrf = wc.get("/v1/identity/sessions/csrf").json()["csrf_token"]
                return wc.post(
                    ASSIGNMENTS_URL,
                    data={"provider_id": prov_id, "service_id": svc_id, "location_id": loc_id},
                    content_type="application/json",
                    HTTP_MODORA_WORKSPACE=workspace_id,
                    HTTP_ORIGIN=ORIGIN,
                    HTTP_X_CSRFTOKEN=w_csrf,
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(_worker, [1, 2]))

        self.assertEqual(sorted(statuses), [201, 409])
        self.assertEqual(ProviderAssignment.objects.filter(workspace_id=workspace_id).count(), 1)
