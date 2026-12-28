from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import connections
from django.test import Client, TransactionTestCase, override_settings

from apps.legal.application.ports import LegalAdmissionDecision
from apps.legal.models import Case, CaseSequence
from apps.workspaces.application.entitlements import grant_legal
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
CASES_URL = "/v1/cases"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class CasesConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Concurrent Legal", "en", "conc-legal", "local", str(uuid4()))
            .body["id"]
        )
        grant_legal(self.workspace_id)
        p1 = patch(
            "apps.legal.infrastructure.rate_limit.LegalRateLimiter.admit",
            return_value=LegalAdmissionDecision(True),
        )
        p1.start()
        self.addCleanup(p1.stop)

    def _client(self):
        client = Client(enforce_csrf_checks=True)
        client.cookies["modora_session"] = self.token
        return client

    def _run_pair(self, first, second):
        barrier = Barrier(2)

        def call(fn):
            connections.close_all()
            try:
                barrier.wait(timeout=10)
                return fn()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(call, first)
            f2 = pool.submit(call, second)
            return f1.result(), f2.result()

    def test_concurrent_case_creation_allocates_unique_sequential_numbers(self):
        def create_one(idx):
            c = self._client()
            csrf = c.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            return c.post(
                CASES_URL,
                data={"title": f"Concurrent Case {idx}", "case_type": "litigation"},
                content_type="application/json",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=csrf,
                HTTP_IDEMPOTENCY_KEY=f"conc-case-{idx}-{uuid4()}",
            )

        r1, r2 = self._run_pair(lambda: create_one(1), lambda: create_one(2))
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 201)
        numbers = {r1.json()["case_number"], r2.json()["case_number"]}
        self.assertEqual(len(numbers), 2)
        self.assertEqual(Case.objects.filter(workspace_id=self.workspace_id).count(), 2)
        seq = CaseSequence.objects.get(workspace_id=self.workspace_id)
        self.assertEqual(seq.next_number, 3)

    def test_concurrent_if_match_status_transition_has_one_winner(self):
        c = self._client()
        csrf = c.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        created = c.post(
            CASES_URL,
            data={"title": "Race Case", "case_type": "corporate"},
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_IDEMPOTENCY_KEY=str(uuid4()),
        )
        case_id = created.json()["id"]
        etag = created["ETag"]

        def transition(action):
            tc = self._client()
            tcsrf = tc.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            return tc.generic(
                "POST",
                f"{CASES_URL}/{case_id}/{action}",
                "",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=tcsrf,
                HTTP_IF_MATCH=etag,
            )

        r1, r2 = self._run_pair(lambda: transition("start"), lambda: transition("hold"))
        statuses = sorted([r1.status_code, r2.status_code])
        self.assertEqual(statuses, [200, 412])

    def test_concurrent_duplicate_idempotency_key_creates_single_case(self):
        shared_key = f"dup-{uuid4()}"

        def create_shared():
            c = self._client()
            csrf = c.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            return c.post(
                CASES_URL,
                data={"title": "Single Case", "case_type": "advisory"},
                content_type="application/json",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=csrf,
                HTTP_IDEMPOTENCY_KEY=shared_key,
            )

        r1, r2 = self._run_pair(create_shared, create_shared)
        self.assertEqual(Case.objects.filter(workspace_id=self.workspace_id).count(), 1)
        self.assertIn(201, {r1.status_code, r2.status_code})
        for r in (r1, r2):
            self.assertIn(r.status_code, (201, 409))
