from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

from django.db import OperationalError, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings

from apps.catalog.application.ports import Admission, Unavailable
from apps.catalog.models import Service
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.domain.entitlements import SERVICE_CATALOG
from apps.workspaces.models import Membership, WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
SERVICES_URL = "/v1/services"


class DenyAdmission:
    def admit(self, action, account_id, workspace_id, source):
        return Admission(False, retry_after=23)


class UnavailableAdmission:
    def admit(self, action, account_id, workspace_id, source):
        raise Unavailable()


def _grant_catalog(workspace_id, *, is_enabled=True, unit_limit=5):
    WorkspaceEntitlement.objects.update_or_create(
        workspace_id=workspace_id,
        module_code=SERVICE_CATALOG,
        defaults={"is_enabled": is_enabled, "unit_limit": unit_limit},
    )


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class ServiceApiTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service().create(self.token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        )
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token

    def _csrf(self):
        return self.client.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def _post(self, data, *, token=None, workspace_id=None, idempotency_key=None):
        if token is not None:
            self.client.cookies["modora_session"] = token
        headers = {
            "HTTP_MODORA_WORKSPACE": workspace_id or self.workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self._csrf(),
        }
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        return self.client.post(
            SERVICES_URL,
            data=data,
            content_type="application/json",
            **headers,
        )

    def _patch(
        self,
        service_id,
        data,
        *,
        token=None,
        workspace_id=None,
        if_match=None,
        idempotency_key=None,
    ):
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
        return self.client.patch(
            f"{SERVICES_URL}/{service_id}",
            data=data,
            content_type="application/json",
            **headers,
        )

    def _list(self, query="", *, workspace_id=None):
        return self.client.get(
            f"{SERVICES_URL}{query}",
            HTTP_MODORA_WORKSPACE=workspace_id or self.workspace_id,
        )

    def _get(self, service_id, *, workspace_id=None):
        return self.client.get(
            f"{SERVICES_URL}/{service_id}",
            HTTP_MODORA_WORKSPACE=workspace_id or self.workspace_id,
        )

    def test_entitlement_and_plan_limit_enforcement(self):
        payload = {
            "name": {"en": "Initial Consult"},
            "duration_minutes": 30,
            "price_amount": "300.00",
            "currency": "EGP",
        }
        missing = self._post(payload)
        self.assertEqual(missing.status_code, 403)
        self.assertEqual(missing.json()["code"], "entitlement_required")

        _grant_catalog(self.workspace_id, is_enabled=False, unit_limit=5)
        disabled = self._post(payload)
        self.assertEqual(disabled.status_code, 403)
        self.assertEqual(disabled.json()["code"], "entitlement_required")

        _grant_catalog(self.workspace_id, is_enabled=True, unit_limit=1)
        first = self._post(payload)
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(first["ETag"], '"v1"')

        at_limit = self._post({"name": {"en": "Second"}, "duration_minutes": 45, "currency": "EGP"})
        self.assertEqual(at_limit.status_code, 403)
        self.assertEqual(at_limit.json()["code"], "plan_limit_reached")

        inactive = self._post(
            {
                "name": {"en": "Draft Service"},
                "duration_minutes": 45,
                "currency": "EGP",
                "is_active": False,
            }
        )
        self.assertEqual(inactive.status_code, 201)
        reactivate = self._patch(inactive.json()["id"], {"is_active": True}, if_match='"v1"')
        self.assertEqual(reactivate.status_code, 403)
        self.assertEqual(reactivate.json()["code"], "plan_limit_reached")

    def test_create_list_filter_pagination_and_patch(self):
        _grant_catalog(self.workspace_id, is_enabled=True, unit_limit=5)
        s1 = self._post(
            {
                "name": {"en": "Consult", "ar": "استشارة"},
                "description": {"en": "30-min session"},
                "booking_model": "appointment",
                "duration_minutes": 30,
                "price_amount": "250.00",
                "currency": "EGP",
            }
        )
        self.assertEqual(s1.status_code, 201)
        s1_body = s1.json()
        self.assertEqual(s1_body["price_amount"], "250.00")

        event = Event.objects.get(type="service.created")
        self.assertEqual(
            event.data,
            {
                "object": "service",
                "id": s1_body["id"],
                "booking_model": "appointment",
                "duration_minutes": 30,
                "price_amount": "250.00",
                "currency": "EGP",
                "is_active": True,
                "is_public": True,
                "updated_at": s1_body["updated_at"],
            },
        )

        s2 = self._post(
            {
                "name": {"en": "Workshop"},
                "booking_model": "capacity",
                "duration_minutes": 90,
                "price_amount": None,
                "currency": "EGP",
                "is_public": False,
            }
        )
        self.assertEqual(s2.status_code, 201)

        page1 = self._list("?limit=1")
        self.assertEqual(page1.status_code, 200)
        p1 = page1.json()
        self.assertEqual([r["id"] for r in p1["results"]], [s1_body["id"]])
        page2 = self._list("?" + urlsplit(p1["next"]).query)
        self.assertEqual(page2.status_code, 200)
        self.assertEqual([r["id"] for r in page2.json()["results"]], [s2.json()["id"]])

        filtered = self._list("?booking_model=capacity&is_public=false")
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual([r["id"] for r in filtered.json()["results"]], [s2.json()["id"]])

        self.assertEqual(self._patch(s1_body["id"], {"duration_minutes": 45}).status_code, 428)
        self.assertEqual(
            self._patch(s1_body["id"], {"duration_minutes": 45}, if_match='"v9"').status_code, 412
        )
        noop = self._patch(s1_body["id"], {"duration_minutes": 30}, if_match='"v1"')
        self.assertEqual(noop.status_code, 200)
        self.assertEqual(noop.json()["version"], 1)
        self.assertEqual(Event.objects.filter(type="service.updated").count(), 0)

        updated = self._patch(
            s1_body["id"], {"duration_minutes": 45, "price_amount": "300.00"}, if_match='"v1"'
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated["ETag"], '"v2"')
        self.assertEqual(updated.json()["price_amount"], "300.00")
        self.assertEqual(Event.objects.filter(type="service.updated").count(), 1)

    def test_cross_tenant_idempotency_bearer_and_errors(self):
        _grant_catalog(self.workspace_id, is_enabled=True, unit_limit=5)
        read_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="Svc Reader",
            scopes=["catalog:read"],
            key="svc-read-1",
            request_id=str(uuid4()),
        )
        write_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="Svc Writer",
            scopes=["catalog:read", "catalog:write"],
            key="svc-write-1",
            request_id=str(uuid4()),
        )
        bearer = Client()
        payload = {
            "name": {"en": "Bearer Svc"},
            "duration_minutes": 60,
            "price_amount": "150.00",
            "currency": "EGP",
        }
        self.assertEqual(
            bearer.post(
                SERVICES_URL,
                data=payload,
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {read_cred.secret}",
                secure=True,
            ).status_code,
            403,
        )
        created = bearer.post(
            SERVICES_URL,
            data=payload,
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            HTTP_IDEMPOTENCY_KEY="svc-create-1",
            secure=True,
        )
        self.assertEqual(created.status_code, 201)
        svc_id = created.json()["id"]

        replayed = bearer.post(
            SERVICES_URL,
            data=payload,
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            HTTP_IDEMPOTENCY_KEY="svc-create-1",
            secure=True,
        )
        self.assertEqual(replayed.status_code, 200)
        self.assertEqual(replayed["Idempotent-Replayed"], "true")

        other, other_token, _ = make_account()
        self.client.cookies["modora_session"] = other_token
        self.assertEqual(self._get(svc_id).status_code, 404)
        Membership.objects.create(
            workspace_id=self.workspace_id, user=other, role="member", status="active"
        )
        self.assertEqual(self._get(svc_id).status_code, 404)

        self.client.cookies["modora_session"] = self.token
        from apps.catalog.bootstrap import catalog_service_service as real_factory

        limited_svc = real_factory()
        limited_svc.admission = DenyAdmission()
        with patch(
            "apps.catalog.api.service_views.catalog_service_service", return_value=limited_svc
        ):
            resp = self._list()
            self.assertEqual(resp.status_code, 429)
            self.assertEqual(resp["Retry-After"], "23")

        class _LockTimeout(Exception):
            sqlstate = "55P03"

        lock_err = OperationalError("lock timeout")
        lock_err.__cause__ = _LockTimeout()
        with patch(
            "apps.catalog.application.services.Service.objects.filter", side_effect=lock_err
        ):
            resp = self._get(svc_id)
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(resp["Retry-After"], "1")


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class ServiceConcurrencyTests(TransactionTestCase):
    def test_concurrent_create_enforces_exact_plan_limit(self):
        _, token, _ = make_account()
        workspace_id = (
            service().create(token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        )
        _grant_catalog(workspace_id, is_enabled=True, unit_limit=1)

        def _worker(idx):
            connections.close_all()
            try:
                worker_client = Client(enforce_csrf_checks=True)
                worker_client.cookies["modora_session"] = token
                worker_csrf = worker_client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
                return worker_client.post(
                    SERVICES_URL,
                    data={
                        "name": {"en": f"Concurrent {idx}"},
                        "duration_minutes": 30,
                        "currency": "EGP",
                    },
                    content_type="application/json",
                    HTTP_MODORA_WORKSPACE=workspace_id,
                    HTTP_ORIGIN=ORIGIN,
                    HTTP_X_CSRFTOKEN=worker_csrf,
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(_worker, [1, 2]))

        self.assertEqual(sorted(statuses), [201, 403])
        self.assertEqual(
            Service.objects.filter(workspace_id=workspace_id, is_active=True).count(), 1
        )
