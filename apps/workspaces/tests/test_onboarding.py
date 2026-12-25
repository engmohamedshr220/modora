from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from django.db import OperationalError, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings

from apps.integrations.models import Event
from apps.workspaces.application.ports import Admission
from apps.workspaces.domain.entitlements import PROFESSIONAL_PROFILE, SERVICE_CATALOG
from apps.workspaces.models import Membership, WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
ONBOARDING_URL = "/v1/onboarding"
CONFIRM_URL = "/v1/onboarding/confirm"


class DenyOnboardingAdmission:
    def admit(self, account_id, workspace_id, source):
        return Admission(False, retry_after=31)


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class OnboardingApiTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service().create(self.token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        )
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

    def test_save_resume_confirm_idempotency_and_entitlement_grants(self):
        initial = self.client.get(ONBOARDING_URL, HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial["ETag"], '"v0"')
        self.assertEqual(initial.json()["status"], "in_progress")
        self.assertEqual(initial.json()["version"], 0)

        saved = self.client.patch(
            ONBOARDING_URL,
            data={
                "current_step": "modules",
                "selected_modules": ["service_catalog"],
                "draft_payload": {"note": "Ready"},
            },
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertEqual(saved["ETag"], '"v1"')
        self.assertEqual(saved.json()["current_step"], "modules")
        self.assertEqual(saved.json()["selected_modules"], ["service_catalog"])

        # Stale/missing If-Match
        self.assertEqual(
            self.client.patch(
                ONBOARDING_URL,
                data={"current_step": "review"},
                content_type="application/json",
                **self._headers(),
            ).status_code,
            428,
        )
        self.assertEqual(
            self.client.patch(
                ONBOARDING_URL,
                data={"current_step": "review"},
                content_type="application/json",
                **self._headers(if_match='"v9"'),
            ).status_code,
            412,
        )

        # Confirm onboarding with Idempotency-Key
        confirmed = self.client.post(
            CONFIRM_URL,
            data={"selected_modules": ["professional_profile", "service_catalog"]},
            content_type="application/json",
            **self._headers(idempotency_key="confirm-1"),
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.content)
        self.assertEqual(confirmed["ETag"], '"v2"')
        body = confirmed.json()
        self.assertEqual(body["status"], "confirmed")
        self.assertIsNotNone(body["confirmed_at"])

        # Verify entitlements created
        prof_grant = WorkspaceEntitlement.objects.get(
            workspace_id=self.workspace_id, module_code=PROFESSIONAL_PROFILE
        )
        self.assertTrue(prof_grant.is_enabled)
        self.assertIsNone(prof_grant.unit_limit)
        svc_grant = WorkspaceEntitlement.objects.get(
            workspace_id=self.workspace_id, module_code=SERVICE_CATALOG
        )
        self.assertTrue(svc_grant.is_enabled)
        self.assertEqual(svc_grant.unit_limit, 25)

        # Verify onboarding.confirmed event
        ev = Event.objects.get(type="onboarding.confirmed")
        self.assertEqual(
            ev.data,
            {
                "object": "workspace_onboarding",
                "id": body["id"],
                "status": "confirmed",
                "selected_modules": ["professional_profile", "service_catalog"],
                "updated_at": body["updated_at"],
            },
        )

        # Idempotent replay succeeds
        replayed = self.client.post(
            CONFIRM_URL,
            data={"selected_modules": ["professional_profile", "service_catalog"]},
            content_type="application/json",
            **self._headers(idempotency_key="confirm-1"),
        )
        self.assertEqual(replayed.status_code, 200)
        self.assertEqual(replayed["Idempotent-Replayed"], "true")

        # Second confirm with different key -> 409 invalid_state_transition
        dup_confirm = self.client.post(
            CONFIRM_URL,
            data={},
            content_type="application/json",
            **self._headers(idempotency_key="confirm-2"),
        )
        self.assertEqual(dup_confirm.status_code, 409)
        self.assertEqual(dup_confirm.json()["code"], "invalid_state_transition")

        # Edit after confirm -> 409 invalid_state_transition
        edit_after = self.client.patch(
            ONBOARDING_URL,
            data={"current_step": "profile"},
            content_type="application/json",
            **self._headers(if_match='"v2"'),
        )
        self.assertEqual(edit_after.status_code, 409)
        self.assertEqual(edit_after.json()["code"], "invalid_state_transition")

    def test_cross_tenant_rate_limit_and_lock_timeout(self):
        other, other_token, _ = make_account()
        self.client.cookies["modora_session"] = other_token
        self.assertEqual(
            self.client.get(ONBOARDING_URL, HTTP_MODORA_WORKSPACE=self.workspace_id).status_code,
            404,
        )
        Membership.objects.create(
            workspace_id=self.workspace_id, user=other, role="member", status="active"
        )
        self.assertEqual(
            self.client.get(ONBOARDING_URL, HTTP_MODORA_WORKSPACE=self.workspace_id).status_code,
            404,
        )

        self.client.cookies["modora_session"] = self.token
        from apps.workspaces.bootstrap import onboarding_service as real_factory

        limited_svc = real_factory()
        limited_svc.admission = DenyOnboardingAdmission()
        with patch(
            "apps.workspaces.api.onboarding_views.onboarding_service", return_value=limited_svc
        ):
            resp = self.client.get(ONBOARDING_URL, HTTP_MODORA_WORKSPACE=self.workspace_id)
            self.assertEqual(resp.status_code, 429)
            self.assertEqual(resp["Retry-After"], "31")

        class _LockTimeout(Exception):
            sqlstate = "55P03"

        lock_err = OperationalError("lock timeout")
        lock_err.__cause__ = _LockTimeout()
        with patch(
            "apps.workspaces.application.onboarding.WorkspaceOnboarding.objects.filter",
            side_effect=lock_err,
        ):
            resp = self.client.get(ONBOARDING_URL, HTTP_MODORA_WORKSPACE=self.workspace_id)
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(resp["Retry-After"], "1")


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class OnboardingConcurrencyTests(TransactionTestCase):
    def test_concurrent_confirm_with_distinct_keys_allows_only_one(self):
        _, token, _ = make_account()
        workspace_id = (
            service().create(token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        )

        def _worker(idx):
            connections.close_all()
            try:
                wc = Client(enforce_csrf_checks=True)
                wc.cookies["modora_session"] = token
                w_csrf = wc.get("/v1/identity/sessions/csrf").json()["csrf_token"]
                return wc.post(
                    CONFIRM_URL,
                    data={"selected_modules": ["professional_profile"]},
                    content_type="application/json",
                    HTTP_MODORA_WORKSPACE=workspace_id,
                    HTTP_ORIGIN=ORIGIN,
                    HTTP_X_CSRFTOKEN=w_csrf,
                    HTTP_IDEMPOTENCY_KEY=f"race-confirm-{idx}",
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(_worker, [1, 2]))

        self.assertEqual(sorted(statuses), [200, 409])
        self.assertEqual(
            Event.objects.filter(workspace_id=workspace_id, type="onboarding.confirmed").count(),
            1,
        )
