from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from django.db import OperationalError, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings

from apps.catalog.application.ports import Admission, Unavailable
from apps.catalog.models import Location
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.models import Membership
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
LOCATIONS_URL = "/v1/locations"


class DenyAdmission:
    def admit(self, action, account_id, workspace_id, source):
        return Admission(False, retry_after=19)


class UnavailableAdmission:
    def admit(self, action, account_id, workspace_id, source):
        raise Unavailable()


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class LocationApiTests(TestCase):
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
            LOCATIONS_URL,
            data=data,
            content_type="application/json",
            **headers,
        )

    def _patch(
        self,
        location_id,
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
            f"{LOCATIONS_URL}/{location_id}",
            data=data,
            content_type="application/json",
            **headers,
        )

    def _list(self, query="", *, workspace_id=None):
        return self.client.get(
            f"{LOCATIONS_URL}{query}",
            HTTP_MODORA_WORKSPACE=workspace_id or self.workspace_id,
        )

    def _get(self, location_id, *, workspace_id=None):
        return self.client.get(
            f"{LOCATIONS_URL}/{location_id}",
            HTTP_MODORA_WORKSPACE=workspace_id or self.workspace_id,
        )

    def test_create_list_filter_and_cursor_pagination(self):
        first = self._post(
            {
                "name": {"en": "Zamalek Branch", "ar": "فرع الزمالك"},
                "kind": "physical",
                "time_zone": "Africa/Cairo",
                "address": {"en": "10 Brazil St"},
            }
        )
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(first["ETag"], '"v1"')
        first_body = first.json()
        self.assertEqual(first_body["kind"], "physical")
        self.assertTrue(first_body["is_active"])
        self.assertTrue(first_body["is_public"])

        event = Event.objects.get(type="location.created")
        self.assertEqual(
            event.data,
            {
                "object": "location",
                "id": first_body["id"],
                "kind": "physical",
                "time_zone": "Africa/Cairo",
                "is_active": True,
                "is_public": True,
                "branch_id": None,
                "department_id": None,
                "updated_at": first_body["updated_at"],
            },
        )

        second = self._post(
            {
                "name": {"en": "Online Clinic"},
                "kind": "virtual",
                "time_zone": "Asia/Riyadh",
                "meeting_instructions": {"en": "Join 5 min early"},
                "is_public": False,
            }
        )
        self.assertEqual(second.status_code, 201)

        third = self._post(
            {
                "name": {"en": "Maadi Branch"},
                "kind": "physical",
                "time_zone": "Africa/Cairo",
                "is_active": False,
            }
        )
        self.assertEqual(third.status_code, 201)

        page1 = self._list("?limit=2")
        self.assertEqual(page1.status_code, 200)
        p1 = page1.json()
        self.assertEqual([r["id"] for r in p1["results"]], [first_body["id"], second.json()["id"]])
        self.assertIsNotNone(p1["next"])
        self.assertIsNone(p1["previous"])

        from urllib.parse import urlsplit

        page2 = self._list("?" + urlsplit(p1["next"]).query)
        self.assertEqual(page2.status_code, 200)
        p2 = page2.json()
        self.assertEqual([r["id"] for r in p2["results"]], [third.json()["id"]])
        self.assertIsNone(p2["next"])
        self.assertIsNotNone(p2["previous"])

        filtered = self._list("?kind=physical&is_active=true")
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual([r["id"] for r in filtered.json()["results"]], [first_body["id"]])

    def test_get_patch_etag_noop_and_clear_optional_fields(self):
        created = self._post(
            {
                "name": {"en": "Main Clinic"},
                "kind": "physical",
                "time_zone": "Africa/Cairo",
                "address": {"en": "123 St"},
            }
        ).json()
        loc_id = created["id"]

        fetched = self._get(loc_id)
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched["ETag"], '"v1"')

        self.assertEqual(self._patch(loc_id, {"is_public": False}).status_code, 428)
        self.assertEqual(
            self._patch(loc_id, {"is_public": False}, if_match='"v9"').status_code, 412
        )

        noop = self._patch(loc_id, {"is_public": True}, if_match='"v1"')
        self.assertEqual(noop.status_code, 200)
        self.assertEqual(noop.json()["version"], 1)
        self.assertEqual(Event.objects.filter(type="location.updated").count(), 0)

        updated = self._patch(
            loc_id,
            {"address": None, "is_public": False},
            if_match='"v1"',
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated["ETag"], '"v2"')
        self.assertIsNone(updated.json()["address"])
        self.assertFalse(updated.json()["is_public"])
        self.assertEqual(Event.objects.filter(type="location.updated").count(), 1)

    def test_cross_tenant_and_non_owner_return_404(self):
        loc_id = self._post({"name": {"en": "Main"}, "kind": "virtual", "time_zone": "UTC"}).json()[
            "id"
        ]
        other, other_token, _ = make_account()
        self.client.cookies["modora_session"] = other_token
        self.assertEqual(self._get(loc_id).status_code, 404)
        self.assertEqual(self._list().status_code, 404)
        Membership.objects.create(
            workspace_id=self.workspace_id, user=other, role="member", status="active"
        )
        self.assertEqual(self._get(loc_id).status_code, 404)
        self.assertEqual(
            self._patch(
                loc_id, {"is_active": False}, token=other_token, if_match='"v1"'
            ).status_code,
            404,
        )

    def test_idempotency_and_bearer_dual_channel(self):
        read_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="Loc Reader",
            scopes=["catalog:read"],
            key="loc-read-1",
            request_id=str(uuid4()),
        )
        write_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="Loc Writer",
            scopes=["catalog:read", "catalog:write"],
            key="loc-write-1",
            request_id=str(uuid4()),
        )
        bearer = Client()
        payload = {"name": {"en": "Bearer Loc"}, "kind": "virtual", "time_zone": "UTC"}

        self.assertEqual(
            bearer.post(
                LOCATIONS_URL,
                data=payload,
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {read_cred.secret}",
                secure=True,
            ).status_code,
            403,
        )

        created = bearer.post(
            LOCATIONS_URL,
            data=payload,
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            HTTP_IDEMPOTENCY_KEY="loc-create-1",
            secure=True,
        )
        self.assertEqual(created.status_code, 201)
        loc_id = created.json()["id"]

        replayed = bearer.post(
            LOCATIONS_URL,
            data=payload,
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            HTTP_IDEMPOTENCY_KEY="loc-create-1",
            secure=True,
        )
        self.assertEqual(replayed.status_code, 200)
        self.assertEqual(replayed["Idempotent-Replayed"], "true")
        self.assertEqual(replayed.json(), created.json())

        listed = bearer.get(
            LOCATIONS_URL,
            HTTP_AUTHORIZATION=f"Bearer {read_cred.secret}",
            secure=True,
        )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["results"]), 1)

        patched = bearer.patch(
            f"{LOCATIONS_URL}/{loc_id}",
            data={"is_active": False},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            HTTP_IF_MATCH='"v1"',
            secure=True,
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched["ETag"], '"v2"')

    def test_rate_limit_and_lock_timeout_map_to_429_and_503(self):
        from apps.catalog.bootstrap import location_service as real_factory

        limited_svc = real_factory()
        limited_svc.admission = DenyAdmission()
        with patch("apps.catalog.api.location_views.location_service", return_value=limited_svc):
            resp = self._list()
            self.assertEqual(resp.status_code, 429)
            self.assertEqual(resp["Retry-After"], "19")

        down_svc = real_factory()
        down_svc.admission = UnavailableAdmission()
        with patch("apps.catalog.api.location_views.location_service", return_value=down_svc):
            self.assertEqual(self._list().status_code, 503)

        class _LockTimeout(Exception):
            sqlstate = "55P03"

        lock_err = OperationalError("lock timeout")
        lock_err.__cause__ = _LockTimeout()
        with patch(
            "apps.catalog.application.locations.Location.objects.filter", side_effect=lock_err
        ):
            resp = self._get(uuid4())
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(resp["Retry-After"], "1")


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class LocationConcurrencyTests(TransactionTestCase):
    def test_concurrent_patch_with_same_etag_allows_only_one_update(self):
        _, token, _ = make_account()
        workspace_id = (
            service().create(token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        )
        c = Client(enforce_csrf_checks=True)
        c.cookies["modora_session"] = token
        csrf = c.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        create_resp = c.post(
            LOCATIONS_URL,
            data={"name": {"en": "Race Loc"}, "kind": "physical", "time_zone": "UTC"},
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(create_resp.status_code, 201)
        loc_id = create_resp.json()["id"]

        def _worker(active_flag):
            connections.close_all()
            try:
                worker_client = Client(enforce_csrf_checks=True)
                worker_client.cookies["modora_session"] = token
                worker_csrf = worker_client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
                return worker_client.patch(
                    f"{LOCATIONS_URL}/{loc_id}",
                    data={"is_public": active_flag},
                    content_type="application/json",
                    HTTP_MODORA_WORKSPACE=workspace_id,
                    HTTP_ORIGIN=ORIGIN,
                    HTTP_X_CSRFTOKEN=worker_csrf,
                    HTTP_IF_MATCH='"v1"',
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(_worker, [False, False]))

        self.assertEqual(sorted(statuses), [200, 412])
        self.assertEqual(Location.objects.get(pk=loc_id).version, 2)
