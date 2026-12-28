from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import UUID, uuid4

from django.db import close_old_connections, connections, transaction
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.billing.application.ports import BillingAdmissionDecision
from apps.billing.application.settlement import apply_payment_settlement
from apps.billing.models import BillingRecord
from apps.workspaces.application.entitlements import grant_billing
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
RECORDS = "/v1/billing_records"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class BillingConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Clinic", "en", "bill-conc-ws", "local", str(uuid4()))
            .body["id"]
        )
        grant_billing(self.workspace_id)
        admission = patch(
            "apps.billing.infrastructure.rate_limit.BillingRateLimiter.admit",
            return_value=BillingAdmissionDecision(True),
        )
        admission.start()
        self.addCleanup(admission.stop)

    def _create_draft(self, key):
        connections.close_all()
        try:
            browser = Client(enforce_csrf_checks=True)
            browser.cookies["modora_session"] = self.token
            csrf = browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            res = browser.post(
                RECORDS,
                data={
                    "record_type": "invoice",
                    "currency": "EGP",
                    "line_items": [
                        {"description": "Service", "quantity": 1, "unit_amount_minor": 10000}
                    ],
                },
                content_type="application/json",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=csrf,
                HTTP_IDEMPOTENCY_KEY=key,
            )
            return res.status_code, res.json(), res.headers.get("ETag")
        finally:
            connections.close_all()

    def _issue(self, record_id, etag, key):
        connections.close_all()
        try:
            browser = Client(enforce_csrf_checks=True)
            browser.cookies["modora_session"] = self.token
            csrf = browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            res = browser.generic(
                "POST",
                f"{RECORDS}/{record_id}/issue",
                "",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=csrf,
                HTTP_IDEMPOTENCY_KEY=key,
                HTTP_IF_MATCH=etag,
            )
            return res.status_code, res.json()
        finally:
            connections.close_all()

    def _run_concurrent(self, first, second):
        barrier = Barrier(2)

        def run(fn):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return fn()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(run, first)
            f2 = pool.submit(run, second)
            return f1.result(timeout=15), f2.result(timeout=15)

    def test_concurrent_issue_assigns_unique_sequential_numbers(self):
        s1, b1, e1 = self._create_draft("conc-draft-1")
        s2, b2, e2 = self._create_draft("conc-draft-2")
        self.assertEqual((s1, s2), (201, 201))

        (is1, ib1), (is2, ib2) = self._run_concurrent(
            lambda: self._issue(b1["id"], e1, "conc-issue-1"),
            lambda: self._issue(b2["id"], e2, "conc-issue-2"),
        )
        self.assertEqual((is1, is2), (200, 200))
        numbers = sorted([ib1["invoice_number"], ib2["invoice_number"]])
        year = timezone.now().year
        self.assertEqual(numbers, [f"INV-{year}-000001", f"INV-{year}-000002"])

    def test_concurrent_settlement_prevents_overpayment(self):
        s1, b1, e1 = self._create_draft("conc-settle-draft")
        self.assertEqual(s1, 201)
        is1, _ = self._issue(b1["id"], e1, "conc-settle-issue")
        self.assertEqual(is1, 200)
        record_id = UUID(b1["id"])
        ws_id = UUID(self.workspace_id)

        def settle():
            connections.close_all()
            try:
                with transaction.atomic():
                    return apply_payment_settlement(
                        workspace_id=ws_id,
                        billing_record_id=record_id,
                        settled_minor=6000,
                        currency="EGP",
                        occurred_at=timezone.now(),
                        request_id=uuid4(),
                        actor_type="api_credential",
                        actor_id=uuid4(),
                    )
            finally:
                connections.close_all()

        r1, r2 = self._run_concurrent(settle, settle)
        applied_flags = sorted([r1.applied, r2.applied])
        late_flags = sorted([r1.late_payment, r2.late_payment])
        self.assertEqual(applied_flags, [False, True])
        self.assertEqual(late_flags, [False, True])
        final = BillingRecord.objects.get(pk=record_id)
        self.assertEqual(final.paid_minor, 6000)
        self.assertEqual(final.status, "partially_paid")
