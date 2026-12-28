from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import connections
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.catalog.models import ProfessionalProfile
from apps.orders.application.ports import OrdersAdmissionDecision
from apps.orders.models import Order, OrderSequence
from apps.workspaces.application.entitlements import grant_orders
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
MENU_URL = "/v1/menu_items"
ORDERS_URL = "/v1/orders"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class OrdersConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Concurrent Cafe", "en", "conc-cafe", "local", str(uuid4()))
            .body["id"]
        )
        grant_orders(self.workspace_id)
        now = timezone.now()
        self.profile = ProfessionalProfile.objects.create(
            workspace_id=self.workspace_id,
            slug="conc-cafe",
            display_name={"en": "Concurrent Cafe", "ar": "كافيه متزامن"},
            status="published",
            published_at=now,
            created_at=now,
            updated_at=now,
        )
        p1 = patch(
            "apps.orders.infrastructure.rate_limit.OrdersRateLimiter.admit",
            return_value=OrdersAdmissionDecision(True),
        )
        p2 = patch(
            "apps.orders.infrastructure.rate_limit.PublicOrdersRateLimiter.admit",
            return_value=OrdersAdmissionDecision(True),
        )
        p1.start()
        p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)

        browser = self._client()
        csrf = browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        created = browser.post(
            MENU_URL,
            data={"name_en": "Mocha", "name_ar": "موكا", "price_minor": 7500, "currency": "EGP"},
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(created.status_code, 201)
        self.item_id = created.json()["id"]
        published = browser.generic(
            "POST",
            f"{MENU_URL}/{self.item_id}/publish",
            "",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_IF_MATCH=created["ETag"],
        )
        self.assertEqual(published.status_code, 200)
        self.item_etag = published["ETag"]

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
            return f1.result(timeout=15), f2.result(timeout=15)

    def _submit_order(self, key, qty=1):
        browser = self._client()
        csrf = browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        res = browser.post(
            ORDERS_URL,
            data={"items": [{"menu_item_id": self.item_id, "quantity": qty}]},
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_IDEMPOTENCY_KEY=key,
        )
        return res.status_code, res.json(), res.headers.get("ETag")

    def _transition_order(self, order_id, action, etag):
        browser = self._client()
        csrf = browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        res = browser.generic(
            "POST",
            f"{ORDERS_URL}/{order_id}/{action}",
            "",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_IF_MATCH=etag,
        )
        return res.status_code, res.json()

    def _make_unavailable(self):
        browser = self._client()
        csrf = browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        res = browser.patch(
            f"{MENU_URL}/{self.item_id}",
            data={"is_available": False},
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_IF_MATCH=self.item_etag,
        )
        return res.status_code, res.json()

    def test_concurrent_orders_get_unique_sequential_numbers(self):
        r1, r2 = self._run_pair(
            lambda: self._submit_order("seq-1"),
            lambda: self._submit_order("seq-2"),
        )
        self.assertEqual(r1[0], 201)
        self.assertEqual(r2[0], 201)
        numbers = sorted([r1[1]["order_number"], r2[1]["order_number"]])
        year = timezone.now().year
        self.assertEqual(numbers, [f"ORD-{year}-000001", f"ORD-{year}-000002"])
        self.assertEqual(OrderSequence.objects.get(workspace_id=self.workspace_id).next_number, 3)

    def test_concurrent_duplicate_idempotency_key_creates_single_order(self):
        r1, r2 = self._run_pair(
            lambda: self._submit_order("dup-key-1", qty=2),
            lambda: self._submit_order("dup-key-1", qty=2),
        )
        statuses = sorted([r1[0], r2[0]])
        self.assertIn(statuses, ([201, 201], [201, 409]))
        self.assertEqual(Order.objects.filter(workspace_id=self.workspace_id).count(), 1)

    def test_concurrent_stale_if_match_transition_allows_only_one_winner(self):
        code, body, etag = self._submit_order("race-trans")
        self.assertEqual(code, 201)
        order_id = body["id"]

        r1, r2 = self._run_pair(
            lambda: self._transition_order(order_id, "confirm", etag),
            lambda: self._transition_order(order_id, "cancel", etag),
        )
        self.assertEqual(sorted([r1[0], r2[0]]), [200, 412])
        order = Order.objects.get(pk=order_id)
        self.assertIn(order.status, ("confirmed", "cancelled"))
        self.assertEqual(order.version, 2)

    def test_concurrent_availability_off_vs_order_submit_serializes(self):
        r_avail, r_order = self._run_pair(
            self._make_unavailable,
            lambda: self._submit_order("race-avail"),
        )
        self.assertEqual(r_avail[0], 200)
        self.assertIn(r_order[0], (201, 409))
        if r_order[0] == 409:
            self.assertEqual(Order.objects.filter(workspace_id=self.workspace_id).count(), 0)
            self.assertEqual(
                OrderSequence.objects.filter(workspace_id=self.workspace_id).count(), 0
            )
        else:
            self.assertEqual(Order.objects.filter(workspace_id=self.workspace_id).count(), 1)
