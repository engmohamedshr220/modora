from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

from django.db import OperationalError, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings

from apps.customers.application.ports import Admission
from apps.customers.models import Customer
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.models import Membership
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
POLICY_URL = "/v1/customer_identity_policy"
CUSTOMERS_URL = "/v1/customers"


class DenyAdmission:
    def admit(self, action, account_id, workspace_id, source):
        return Admission(False, retry_after=29)


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class CustomerApiTests(TestCase):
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

    def test_default_policy_create_search_patch_and_pii_free_events(self):
        default_policy = self.client.get(POLICY_URL, HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(default_policy.status_code, 200)
        self.assertEqual(default_policy["ETag"], '"v0"')
        self.assertEqual(default_policy.json()["mode"], "reuse_existing")
        self.assertEqual(default_policy.json()["version"], 0)

        c1 = self.client.post(
            CUSTOMERS_URL,
            data={
                "full_name": "Layla Hassan",
                "email": "Layla@Example.COM",
                "phone": "+20 101-234-5678",
                "preferred_locale": "ar",
                "notes": "VIP contact",
            },
            content_type="application/json",
            **self._headers(idempotency_key="cust-1"),
        )
        self.assertEqual(c1.status_code, 201, c1.content)
        self.assertEqual(c1["ETag"], '"v1"')
        c1_id = c1.json()["id"]

        # Verify STRICT PII EXCLUSION in customer.created event
        created_ev = Event.objects.get(type="customer.created")
        self.assertEqual(
            created_ev.data,
            {
                "object": "customer",
                "id": c1_id,
                "is_active": True,
                "updated_at": c1.json()["updated_at"],
            },
        )
        for pii_key in ("full_name", "email", "phone", "notes"):
            self.assertNotIn(pii_key, created_ev.data)

        # Duplicate normalized email under reuse_existing -> 409 conflict
        dup_email = self.client.post(
            CUSTOMERS_URL,
            data={"full_name": "Different Name", "email": "layla@example.com"},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(dup_email.status_code, 409)

        # Same full_name with distinct email/phone is allowed (never merge on full_name alone)
        same_name = self.client.post(
            CUSTOMERS_URL,
            data={"full_name": "Layla Hassan", "email": "other@example.com"},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(same_name.status_code, 201)

        # Search & pagination
        searched = self.client.get(
            f"{CUSTOMERS_URL}?q=layla&limit=1",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(searched.status_code, 200)
        self.assertEqual(len(searched.json()["results"]), 1)
        page2 = self.client.get(
            f"{CUSTOMERS_URL}?" + urlsplit(searched.json()["next"]).query,
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(page2.status_code, 200)
        self.assertEqual(len(page2.json()["results"]), 1)

        # Exact normalized email/phone filter
        by_phone = self.client.get(
            f"{CUSTOMERS_URL}?phone=%2B201012345678",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(by_phone.status_code, 200)
        self.assertEqual([r["id"] for r in by_phone.json()["results"]], [c1_id])

        # Patch customer with ETag
        self.assertEqual(
            self.client.patch(
                f"{CUSTOMERS_URL}/{c1_id}",
                data={"notes": "Updated"},
                content_type="application/json",
                **self._headers(),
            ).status_code,
            428,
        )
        patched = self.client.patch(
            f"{CUSTOMERS_URL}/{c1_id}",
            data={"notes": "Updated", "is_active": False},
            content_type="application/json",
            **self._headers(if_match='"v1"'),
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched["ETag"], '"v2"')
        updated_ev = Event.objects.get(type="customer.updated")
        self.assertEqual(set(updated_ev.data.keys()), {"object", "id", "is_active", "updated_at"})

    def test_policy_switch_blocked_by_existing_duplicates(self):
        # Switch to allow_distinct first
        p1 = self.client.patch(
            POLICY_URL,
            data={"mode": "allow_distinct", "match_fields": [], "allow_guest_booking": True},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(p1.status_code, 200)
        self.assertEqual(p1["ETag"], '"v1"')
        self.assertEqual(Event.objects.filter(type="customer_policy.updated").count(), 1)

        # Create two customers with same normalized email
        for idx in (1, 2):
            resp = self.client.post(
                CUSTOMERS_URL,
                data={"full_name": f"Dup {idx}", "email": "dup@example.com"},
                content_type="application/json",
                **self._headers(),
            )
            self.assertEqual(resp.status_code, 201)

        # Switching back to reuse_existing with email match is blocked with 409 conflict
        blocked = self.client.patch(
            POLICY_URL,
            data={"mode": "reuse_existing", "match_fields": ["email"]},
            content_type="application/json",
            **self._headers(if_match='"v1"'),
        )
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["code"], "conflict")

    def test_cross_tenant_bearer_rate_limit_and_lock_timeout(self):
        c_id = self.client.post(
            CUSTOMERS_URL,
            data={"full_name": "Scoped Customer"},
            content_type="application/json",
            **self._headers(),
        ).json()["id"]

        other, other_token, _ = make_account()
        self.client.cookies["modora_session"] = other_token
        self.assertEqual(
            self.client.get(
                f"{CUSTOMERS_URL}/{c_id}", HTTP_MODORA_WORKSPACE=self.workspace_id
            ).status_code,
            404,
        )
        Membership.objects.create(
            workspace_id=self.workspace_id, user=other, role="member", status="active"
        )
        self.assertEqual(
            self.client.get(
                f"{CUSTOMERS_URL}/{c_id}", HTTP_MODORA_WORKSPACE=self.workspace_id
            ).status_code,
            404,
        )

        # Bearer credential with customers:read / customers:write
        self.client.cookies["modora_session"] = self.token
        read_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="Cust Reader",
            scopes=["customers:read"],
            key="cust-read-1",
            request_id=str(uuid4()),
        )
        write_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="Cust Writer",
            scopes=["customers:read", "customers:write"],
            key="cust-write-1",
            request_id=str(uuid4()),
        )
        bearer = Client()
        self.assertEqual(
            bearer.get(
                f"{CUSTOMERS_URL}/{c_id}",
                HTTP_AUTHORIZATION=f"Bearer {read_cred.secret}",
                secure=True,
            ).status_code,
            200,
        )
        self.assertEqual(
            bearer.post(
                CUSTOMERS_URL,
                data={"full_name": "Denied"},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {read_cred.secret}",
                secure=True,
            ).status_code,
            403,
        )
        self.assertEqual(
            bearer.post(
                CUSTOMERS_URL,
                data={"full_name": "Bearer Created"},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
                secure=True,
            ).status_code,
            201,
        )

        # Rate limit & lock timeout
        from apps.customers.bootstrap import customer_service as real_factory

        limited_svc = real_factory()
        limited_svc.admission = DenyAdmission()
        with patch("apps.customers.api.views.customer_service", return_value=limited_svc):
            resp = self.client.get(CUSTOMERS_URL, HTTP_MODORA_WORKSPACE=self.workspace_id)
            self.assertEqual(resp.status_code, 429)
            self.assertEqual(resp["Retry-After"], "29")

        class _LockTimeout(Exception):
            sqlstate = "55P03"

        lock_err = OperationalError("lock timeout")
        lock_err.__cause__ = _LockTimeout()
        with patch(
            "apps.customers.application.customers.Customer.objects.filter", side_effect=lock_err
        ):
            resp = self.client.get(
                f"{CUSTOMERS_URL}/{c_id}", HTTP_MODORA_WORKSPACE=self.workspace_id
            )
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(resp["Retry-After"], "1")


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class CustomerConcurrencyTests(TransactionTestCase):
    def test_concurrent_create_with_same_email_under_reuse_existing_allows_one(self):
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
                    CUSTOMERS_URL,
                    data={"full_name": f"Race {idx}", "email": "race@example.com"},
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
        self.assertEqual(
            Customer.objects.filter(
                workspace_id=workspace_id, normalized_email="race@example.com"
            ).count(),
            1,
        )
