from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import close_old_connections, connections
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.crm.application.ports import LeadAdmissionDecision
from apps.crm.models import Deal, DealActivity, Lead
from apps.integrations.models import Event
from apps.workspaces.application.entitlements import grant_crm
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class DealConcurrencyTests(TransactionTestCase):
    def setUp(self):
        _, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(
                self.token,
                "Clinic",
                "en",
                "deal-concurrency-workspace",
                "local",
                str(uuid4()),
            )
            .body["id"]
        )
        grant_crm(self.workspace_id)
        admission = patch(
            "apps.crm.infrastructure.rate_limits.LeadAdmission.admit",
            return_value=LeadAdmissionDecision(True),
        )
        admission.start()
        self.addCleanup(admission.stop)
        now = timezone.now()
        self.lead = Lead.objects.create(
            workspace_id=self.workspace_id,
            full_name="Concurrent deal lead",
            email="deal-race@example.com",
            source="manual",
            version=1,
            created_at=now,
            updated_at=now,
        )

    def _run_concurrent(self, first, second):
        barrier = Barrier(2)

        def run(operation):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return operation()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first_result = pool.submit(run, first)
            second_result = pool.submit(run, second)
            return first_result.result(timeout=20), second_result.result(timeout=20)

    def _request(self, method, path, payload, key, etag=None):
        connections.close_all()
        try:
            browser = Client(enforce_csrf_checks=True)
            browser.cookies["modora_session"] = self.token
            csrf = browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            headers = {
                "HTTP_MODORA_WORKSPACE": self.workspace_id,
                "HTTP_ORIGIN": ORIGIN,
                "HTTP_X_CSRFTOKEN": csrf,
                "HTTP_IDEMPOTENCY_KEY": key,
            }
            if etag is not None:
                headers["HTTP_IF_MATCH"] = etag
            return getattr(browser, method)(
                path, data=payload, content_type="application/json", **headers
            )
        finally:
            connections.close_all()

    def _convert(self, key):
        return self._request(
            "post", f"/v1/leads/{self.lead.pk}/deal", {"title": "Opportunity"}, key
        )

    def test_concurrent_distinct_conversions_create_one_deal(self):
        first, second = self._run_concurrent(
            lambda: self._convert("convert-race-a"), lambda: self._convert("convert-race-b")
        )
        self.assertEqual(sorted((first.status_code, second.status_code)), [201, 409])
        self.assertEqual(Deal.objects.filter(lead=self.lead).count(), 1)
        self.assertEqual(DealActivity.objects.filter(deal__lead=self.lead).count(), 1)
        self.assertEqual(Event.objects.filter(type="deal.created").count(), 1)

    def test_competing_movements_commit_one_revision(self):
        created = self._convert("convert-before-move")
        self.assertEqual(created.status_code, 201, created.content)
        deal_id = created.json()["id"]
        path = f"/v1/deals/{deal_id}/stage"
        first, second = self._run_concurrent(
            lambda: self._request("patch", path, {"stage_code": "proposal"}, "race-a", '"v1"'),
            lambda: self._request("patch", path, {"stage_code": "negotiation"}, "race-b", '"v1"'),
        )
        self.assertEqual(sorted((first.status_code, second.status_code)), [200, 412])
        self.assertEqual(Deal.objects.get(pk=deal_id).version, 2)
        self.assertEqual(DealActivity.objects.filter(deal_id=deal_id).count(), 2)
        self.assertEqual(Event.objects.filter(type="deal.stage_changed").count(), 1)
