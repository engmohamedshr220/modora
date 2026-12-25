from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings

from apps.catalog.application.ports import Admission, Unavailable
from apps.catalog.models import ProfessionalProfile
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.models import Membership
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
PROFILE_URL = "/v1/profile"


class DenyAdmission:
    def admit(self, action, account_id, workspace_id, source):
        return Admission(False, retry_after=17)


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
class ProfileApiTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service().create(self.token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        )
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token

    def _csrf(self):
        return self.client.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def _patch(self, data, *, token=None, workspace_id=None, if_match=None, idempotency_key=None):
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
            PROFILE_URL,
            data=data,
            content_type="application/json",
            **headers,
        )

    def _get(self, *, workspace_id=None):
        return self.client.get(
            PROFILE_URL,
            HTTP_MODORA_WORKSPACE=workspace_id or self.workspace_id,
        )

    def test_get_before_create_returns_404_and_patch_creates_draft(self):
        missing = self._get()
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["code"], "not_found")

        created = self._patch(
            {
                "slug": "dr-layla",
                "display_name": {"ar": "د. ليلى", "en": "Dr. Layla"},
                "headline": {"en": "Consultant"},
                "bio": {"ar": "نبذة", "en": "Bio"},
            }
        )
        self.assertEqual(created.status_code, 200, created.content)
        self.assertEqual(created["ETag"], '"v1"')
        body = created.json()
        self.assertEqual(body["workspace_id"], self.workspace_id)
        self.assertEqual(body["slug"], "dr-layla")
        self.assertEqual(body["status"], "draft")
        self.assertIsNone(body["published_at"])
        self.assertEqual(body["version"], 1)

        fetched = self._get()
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched["ETag"], '"v1"')
        self.assertEqual(fetched.json(), body)

        event = Event.objects.get(type="profile.updated")
        self.assertEqual(str(event.workspace_id), self.workspace_id)
        self.assertEqual(
            event.data,
            {
                "object": "professional_profile",
                "id": body["id"],
                "slug": "dr-layla",
                "status": "draft",
                "updated_at": body["updated_at"],
            },
        )

    def test_etag_concurrency_noop_and_status_rejected(self):
        created = self._patch(
            {"slug": "dr-layla", "display_name": {"en": "Dr. Layla"}},
            if_match="*",
        )
        self.assertEqual(created.status_code, 200)

        missing_if_match = self._patch({"headline": {"en": "Updated"}})
        self.assertEqual(missing_if_match.status_code, 428)
        self.assertEqual(missing_if_match.json()["code"], "precondition_required")

        noop = self._patch({"headline": {}}, if_match='"v1"')
        self.assertEqual(noop.status_code, 200)
        self.assertEqual(noop.json()["version"], 1)
        self.assertEqual(Event.objects.filter(type="profile.updated").count(), 1)

        updated = self._patch({"headline": {"en": "Updated"}}, if_match='"v1"')
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated["ETag"], '"v2"')
        self.assertEqual(updated.json()["version"], 2)
        self.assertEqual(Event.objects.filter(type="profile.updated").count(), 2)

        stale = self._patch({"headline": {"en": "Stale"}}, if_match='"v1"')
        self.assertEqual(stale.status_code, 412)
        self.assertEqual(stale.json()["code"], "precondition_failed")

        bad_status = self._patch(
            {"headline": {"en": "X"}, "status": "published"},
            if_match='"v2"',
        )
        self.assertEqual(bad_status.status_code, 400)
        self.assertEqual(bad_status.json()["code"], "validation_error")

    def test_slug_conflict_and_tenant_isolation(self):
        self.assertEqual(
            self._patch({"slug": "shared-slug", "display_name": {"en": "One"}}).status_code,
            200,
        )
        other, other_token, _ = make_account()
        other_ws = (
            service().create(other_token, "Other", "en", "key", "local", str(uuid4())).body["id"]
        )
        conflict = self._patch(
            {"slug": "shared-slug", "display_name": {"en": "Two"}},
            token=other_token,
            workspace_id=other_ws,
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["code"], "conflict")

        # Cross-tenant & non-owner access return 404 not_found
        self.client.cookies["modora_session"] = other_token
        self.assertEqual(self._get(workspace_id=self.workspace_id).status_code, 404)
        Membership.objects.create(
            workspace_id=self.workspace_id, user=other, role="member", status="active"
        )
        self.assertEqual(self._get(workspace_id=self.workspace_id).status_code, 404)
        self.assertEqual(
            self._patch(
                {"headline": {"en": "Hack"}},
                token=other_token,
                workspace_id=self.workspace_id,
                if_match='"v1"',
            ).status_code,
            404,
        )

    def test_idempotency_replay_and_reuse(self):
        payload = {"slug": "idem-clinic", "display_name": {"en": "Idem"}}
        first = self._patch(payload, idempotency_key="idem-1")
        self.assertEqual(first.status_code, 200)
        self.assertNotIn("Idempotent-Replayed", first)

        replay = self._patch(payload, idempotency_key="idem-1")
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(replay.json(), first.json())
        self.assertEqual(Event.objects.filter(type="profile.updated").count(), 1)

        reused = self._patch(
            {"slug": "different-slug", "display_name": {"en": "Idem"}},
            idempotency_key="idem-1",
        )
        self.assertEqual(reused.status_code, 409)
        self.assertEqual(reused.json()["code"], "idempotency_key_reused")

    def test_bearer_credential_dual_channel(self):
        read_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="Catalog Reader",
            scopes=["catalog:read"],
            key="cred-read-1",
            request_id=str(uuid4()),
        )
        write_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="Catalog Writer",
            scopes=["catalog:read", "catalog:write"],
            key="cred-write-1",
            request_id=str(uuid4()),
        )
        bearer_client = Client()

        denied_patch = bearer_client.patch(
            PROFILE_URL,
            data={"slug": "bearer-slug", "display_name": {"en": "Bearer Clinic"}},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {read_cred.secret}",
            secure=True,
        )
        self.assertEqual(denied_patch.status_code, 403)

        created = bearer_client.patch(
            PROFILE_URL,
            data={"slug": "bearer-slug", "display_name": {"en": "Bearer Clinic"}},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            HTTP_IDEMPOTENCY_KEY="bearer-idem-1",
            secure=True,
        )
        self.assertEqual(created.status_code, 200)
        self.assertEqual(created["ETag"], '"v1"')

        fetched = bearer_client.get(
            PROFILE_URL,
            HTTP_AUTHORIZATION=f"Bearer {read_cred.secret}",
            secure=True,
        )
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json()["slug"], "bearer-slug")

    def test_rate_limit_and_redis_unavailable_fail_closed(self):
        from unittest.mock import patch

        from apps.catalog.bootstrap import profile_service as real_factory

        limited_svc = real_factory()
        limited_svc.admission = DenyAdmission()
        with patch("apps.catalog.api.profile_views.profile_service", return_value=limited_svc):
            resp = self._get()
            self.assertEqual(resp.status_code, 429)
            self.assertEqual(resp["Retry-After"], "17")

        down_svc = real_factory()
        down_svc.admission = UnavailableAdmission()
        with patch("apps.catalog.api.profile_views.profile_service", return_value=down_svc):
            resp = self._get()
            self.assertEqual(resp.status_code, 503)

    def test_lock_timeout_maps_to_503_with_retry_after(self):
        from unittest.mock import patch

        from django.db import OperationalError

        class _LockTimeout(Exception):
            sqlstate = "55P03"

        lock_err = OperationalError("lock timeout")
        lock_err.__cause__ = _LockTimeout()
        with patch(
            "apps.catalog.application.profile.ProfessionalProfile.objects.filter",
            side_effect=lock_err,
        ):
            resp = self._get()
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(resp.json()["code"], "service_unavailable")
            self.assertEqual(resp["Retry-After"], "1")


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class ProfileConcurrencyTests(TransactionTestCase):
    def test_concurrent_patch_with_same_etag_allows_only_one_update(self):
        _, token, _ = make_account()
        workspace_id = (
            service().create(token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        )
        c = Client(enforce_csrf_checks=True)
        c.cookies["modora_session"] = token
        csrf = c.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        create_resp = c.patch(
            PROFILE_URL,
            data={"slug": "race-clinic", "display_name": {"en": "Race Clinic"}},
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(create_resp.status_code, 200)

        def _worker(headline_text):
            connections.close_all()
            try:
                worker_client = Client(enforce_csrf_checks=True)
                worker_client.cookies["modora_session"] = token
                worker_csrf = worker_client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
                return worker_client.patch(
                    PROFILE_URL,
                    data={"headline": {"en": headline_text}},
                    content_type="application/json",
                    HTTP_MODORA_WORKSPACE=workspace_id,
                    HTTP_ORIGIN=ORIGIN,
                    HTTP_X_CSRFTOKEN=worker_csrf,
                    HTTP_IF_MATCH='"v1"',
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(_worker, ["First", "Second"]))

        self.assertEqual(sorted(statuses), [200, 412])
        profile = ProfessionalProfile.objects.get(workspace_id=workspace_id)
        self.assertEqual(profile.version, 2)
