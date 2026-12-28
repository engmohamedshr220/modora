from unittest.mock import patch
from uuid import UUID, uuid4

from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.catalog.models import Location, ProfessionalProfile
from apps.customers.models import Customer
from apps.integrations.application.credential_types import CredentialAdmission
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import ApiCredential, Event, IdempotencyRecord
from apps.orders.application.ports import OrdersAdmissionDecision
from apps.orders.models import MenuItem, Order, OrderSequence
from apps.workspaces.application.entitlements import grant_orders
from apps.workspaces.models import (
    Branch,
    Department,
    Membership,
    WorkspaceAuditEntry,
    WorkspaceEntitlement,
)
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
MENU_URL = "/v1/menu_items"
ORDERS_URL = "/v1/orders"


def _allow_private(*args, **kwargs):
    return OrdersAdmissionDecision(True)


def _allow_public(*args, **kwargs):
    return OrdersAdmissionDecision(True)


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class OrdersApiTests(TestCase):
    def setUp(self):
        self.owner, self.owner_token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.owner_token, "Cairo Cafe", "en", "cairo-cafe", "local", str(uuid4()))
            .body["id"]
        )
        grant_orders(self.workspace_id)
        now = timezone.now()
        self.profile = ProfessionalProfile.objects.create(
            workspace_id=self.workspace_id,
            slug="cairo-cafe",
            display_name={"en": "Cairo Cafe", "ar": "كافيه القاهرة"},
            status="published",
            published_at=now,
            created_at=now,
            updated_at=now,
        )
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.owner_token

        self.private_rate_patch = patch(
            "apps.orders.infrastructure.rate_limit.OrdersRateLimiter.admit",
            side_effect=_allow_private,
        )
        self.public_rate_patch = patch(
            "apps.orders.infrastructure.rate_limit.PublicOrdersRateLimiter.admit",
            side_effect=_allow_public,
        )
        self.private_rate_patch.start()
        self.public_rate_patch.start()
        self.addCleanup(self.private_rate_patch.stop)
        self.addCleanup(self.public_rate_patch.stop)

    def _csrf(self, client=None):
        target = client or self.client
        return target.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def _headers(self, *, client=None, workspace_id=None, key=None, if_match=None):
        headers = {
            "HTTP_MODORA_WORKSPACE": workspace_id or self.workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self._csrf(client),
        }
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        if if_match is not None:
            headers["HTTP_IF_MATCH"] = if_match
        return headers

    def _public_headers(self, *, client=None, key=None, order_token=None):
        target = client or Client(enforce_csrf_checks=True)
        headers = {
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": target.get("/v1/identity/sessions/csrf").json()["csrf_token"],
        }
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        if order_token is not None:
            headers["HTTP_X_ORDER_TOKEN"] = order_token
        return target, headers

    def _empty_post(self, url, *, client=None, **headers):
        return (client or self.client).generic("POST", url, "", **headers)

    def _create_menu_item(self, overrides=None, *, publish=False):
        payload = {
            "name_en": "Flat White",
            "name_ar": "فلات وايت",
            "description_en": "Double ristretto",
            "description_ar": "إسبريسو مزدوج",
            "category_en": "Coffee",
            "category_ar": "قهوة",
            "display_order": 1,
            "price_minor": 6500,
            "currency": "EGP",
            "is_available": True,
        }
        if overrides:
            payload.update(overrides)
        res = self.client.post(
            MENU_URL,
            data=payload,
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        etag = res["ETag"]
        if publish:
            pub = self._empty_post(
                f"{MENU_URL}/{body['id']}/publish",
                **self._headers(if_match=etag),
            )
            self.assertEqual(pub.status_code, 200, pub.content)
            return pub.json(), pub["ETag"]
        return body, etag

    def test_menu_crud_lifecycle_etag_and_public_menu(self):
        # Draft item
        item, etag = self._create_menu_item()
        self.assertEqual(item["status"], "draft")
        self.assertEqual(etag, '"1"')

        # Missing If-Match -> 428
        missing = self.client.patch(
            f"{MENU_URL}/{item['id']}",
            data={"price_minor": 7000},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(missing.status_code, 428)

        # Currency mismatch -> 400
        wrong_ccy = self.client.post(
            MENU_URL,
            data={"name_en": "Tea", "name_ar": "شاي", "price_minor": 3000, "currency": "USD"},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(wrong_ccy.status_code, 400)

        # Edit draft
        edited = self.client.patch(
            f"{MENU_URL}/{item['id']}",
            data={"price_minor": 7000},
            content_type="application/json",
            **self._headers(if_match=etag),
        )
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(edited["ETag"], '"2"')
        self.assertEqual(edited.json()["price_minor"], 7000)

        # Stale If-Match -> 412
        stale = self.client.patch(
            f"{MENU_URL}/{item['id']}",
            data={"price_minor": 8000},
            content_type="application/json",
            **self._headers(if_match=etag),
        )
        self.assertEqual(stale.status_code, 412)

        # Draft not visible on public menu
        anon = Client()
        pub_empty = anon.get(f"/v1/public/profiles/{self.profile.slug}/menu")
        self.assertEqual(pub_empty.status_code, 200)
        self.assertEqual(pub_empty.json()["items"], [])
        self.assertEqual(pub_empty["Cache-Control"], "no-store")

        # Publish -> visible on public menu without internal IDs
        published = self._empty_post(
            f"{MENU_URL}/{item['id']}/publish",
            **self._headers(if_match='"2"'),
        )
        self.assertEqual(published.status_code, 200)
        self.assertEqual(published.json()["status"], "published")
        pub_menu = anon.get(f"/v1/public/profiles/{self.profile.slug}/menu")
        self.assertEqual(pub_menu.status_code, 200)
        self.assertEqual(len(pub_menu.json()["items"]), 1)
        pub_item = pub_menu.json()["items"][0]
        self.assertNotIn("branch_id", pub_item)
        self.assertNotIn("department_id", pub_item)
        self.assertNotIn("workspace_id", pub_item)

        # Unpublish -> hidden again
        unpublished = self._empty_post(
            f"{MENU_URL}/{item['id']}/unpublish",
            **self._headers(if_match=published["ETag"]),
        )
        self.assertEqual(unpublished.status_code, 200)
        self.assertEqual(
            anon.get(f"/v1/public/profiles/{self.profile.slug}/menu").json()["items"], []
        )

        # Archive -> cannot edit or re-publish
        archived = self._empty_post(
            f"{MENU_URL}/{item['id']}/archive",
            **self._headers(if_match=unpublished["ETag"]),
        )
        self.assertEqual(archived.status_code, 200)
        edit_archived = self.client.patch(
            f"{MENU_URL}/{item['id']}",
            data={"price_minor": 9999},
            content_type="application/json",
            **self._headers(if_match=archived["ETag"]),
        )
        self.assertEqual(edit_archived.status_code, 409)
        repub_archived = self._empty_post(
            f"{MENU_URL}/{item['id']}/publish",
            **self._headers(if_match=archived["ETag"]),
        )
        self.assertEqual(repub_archived.status_code, 409)

        # Check all 5 menu events emitted
        event_types = set(
            Event.objects.filter(workspace_id=self.workspace_id).values_list("type", flat=True)
        )
        self.assertTrue(
            {
                "menu.item_created",
                "menu.item_updated",
                "menu.item_published",
                "menu.item_unpublished",
                "menu.item_archived",
            }.issubset(event_types)
        )

    def test_order_submission_snapshot_immutability_and_rejections(self):
        item_a, etag_a = self._create_menu_item(
            {"name_en": "Espresso", "name_ar": "إسبريسو", "price_minor": 4500}, publish=True
        )
        item_b, _ = self._create_menu_item(
            {"name_en": "Cake", "name_ar": "كيك", "price_minor": 8000}, publish=True
        )
        draft_item, _ = self._create_menu_item(
            {"name_en": "Draft", "name_ar": "مسودة", "price_minor": 1000}, publish=False
        )
        unavail_item, _ = self._create_menu_item(
            {"name_en": "Sold Out", "name_ar": "نفد", "price_minor": 2000, "is_available": False},
            publish=True,
        )

        now = timezone.now()
        customer = Customer.objects.create(
            workspace_id=self.workspace_id,
            full_name="Omar Ali",
            email="omar@example.com",
            phone="+201001112233",
            is_active=True,
            created_at=now,
            updated_at=now,
        )

        # Reject draft / unavailable without consuming OrderSequence
        for bad_id in (draft_item["id"], unavail_item["id"]):
            bad = self.client.post(
                ORDERS_URL,
                data={"items": [{"menu_item_id": bad_id, "quantity": 1}]},
                content_type="application/json",
                **self._headers(key=f"bad-{uuid4()}"),
            )
            self.assertEqual(bad.status_code, 409)
            self.assertEqual(bad.json()["code"], "menu_item_unavailable")
        self.assertEqual(OrderSequence.objects.filter(workspace_id=self.workspace_id).count(), 0)

        # Reject missing Idempotency-Key -> 400
        no_key = self.client.post(
            ORDERS_URL,
            data={"items": [{"menu_item_id": item_a["id"], "quantity": 1}]},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(no_key.status_code, 400)

        # Reject wrong-currency menu item in DB
        wrong_ccy_row = MenuItem.objects.create(
            workspace_id=self.workspace_id,
            name_en="USD Item",
            name_ar="عنصر دولار",
            price_minor=500,
            currency="USD",
            status="published",
            is_available=True,
            version=1,
            published_at=now,
            created_at=now,
            updated_at=now,
        )
        bad_ccy = self.client.post(
            ORDERS_URL,
            data={"items": [{"menu_item_id": str(wrong_ccy_row.pk), "quantity": 1}]},
            content_type="application/json",
            **self._headers(key=f"ccy-{uuid4()}"),
        )
        self.assertEqual(bad_ccy.status_code, 400)

        # Submit valid order with idempotency
        payload = {
            "items": [
                {"menu_item_id": item_a["id"], "quantity": 2},
                {"menu_item_id": item_b["id"], "quantity": 1},
            ],
            "customer_id": str(customer.pk),
            "guest_name": "Omar Ali",
            "guest_phone": "+201001112233",
            "notes": "Hot please",
        }
        created = self.client.post(
            ORDERS_URL,
            data=payload,
            content_type="application/json",
            **self._headers(key="order-key-1"),
        )
        self.assertEqual(created.status_code, 201, created.content)
        order = created.json()
        self.assertEqual(order["subtotal_minor"], 17000)
        self.assertEqual(order["total_minor"], 17000)
        self.assertEqual(order["item_count"], 3)
        self.assertEqual(order["source"], "dashboard")
        self.assertTrue(order["order_number"].startswith(f"ORD-{now.year}-000001"))

        # Replay returns same order with Idempotent-Replayed
        replay = self.client.post(
            ORDERS_URL,
            data=payload,
            content_type="application/json",
            **self._headers(key="order-key-1"),
        )
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(replay.json()["id"], order["id"])

        # Same key with different payload -> 409
        conflict = self.client.post(
            ORDERS_URL,
            data={"items": [{"menu_item_id": item_a["id"], "quantity": 3}]},
            content_type="application/json",
            **self._headers(key="order-key-1"),
        )
        self.assertEqual(conflict.status_code, 409)

        # Mutate MenuItem price & name -> existing order snapshots remain immutable
        patched = self.client.patch(
            f"{MENU_URL}/{item_a['id']}",
            data={"name_en": "Double Espresso", "price_minor": 9900},
            content_type="application/json",
            **self._headers(if_match=etag_a),
        )
        self.assertEqual(patched.status_code, 200)

        fetched = self.client.get(f"{ORDERS_URL}/{order['id']}", **self._headers())
        self.assertEqual(fetched.status_code, 200)
        fetched_order = fetched.json()
        self.assertEqual(fetched_order["total_minor"], 17000)
        first_line = fetched_order["line_items"][0]
        self.assertEqual(first_line["name_en_snapshot"], "Espresso")
        self.assertEqual(first_line["unit_price_minor_snapshot"], 4500)
        self.assertEqual(first_line["line_total_minor"], 9000)

        # Check event and audit are strictly PII-free
        ev = Event.objects.get(workspace_id=self.workspace_id, type="order.submitted")
        for forbidden in (
            "guest_name",
            "guest_phone",
            "guest_email",
            "notes",
            "public_status_token",
        ):
            self.assertNotIn(forbidden, ev.data)
        audit = WorkspaceAuditEntry.objects.get(
            workspace_id=self.workspace_id, action="order.submitted"
        )
        for forbidden in (
            "guest_name",
            "guest_phone",
            "guest_email",
            "notes",
            "public_status_token",
        ):
            self.assertNotIn(forbidden, audit.changed_fields)

    def test_public_order_one_time_token_and_zero_pii_status(self):
        item, _ = self._create_menu_item(
            {"name_en": "Matcha", "name_ar": "ماتشا", "price_minor": 9000}, publish=True
        )
        browser, headers = self._public_headers(key="pub-key-1")
        payload = {
            "items": [{"menu_item_id": item["id"], "quantity": 2}],
            "guest_name": "Nadia Hassan",
            "guest_phone": "+201099887766",
            "guest_email": "nadia@example.com",
            "notes": "Table 4 secret note",
        }
        submitted = browser.post(
            f"/v1/public/profiles/{self.profile.slug}/orders",
            data=payload,
            content_type="application/json",
            **headers,
        )
        self.assertEqual(submitted.status_code, 201, submitted.content)
        body = submitted.json()
        raw_token = body["public_status_token"]
        self.assertTrue(len(raw_token) >= 32)
        self.assertEqual(body["total_minor"], 18000)
        self.assertNotIn("guest_name", body)
        self.assertNotIn("guest_phone", body)
        self.assertNotIn("workspace_id", body)

        # Raw token must NEVER be persisted in DB, IdempotencyRecord, Event, or Audit
        order_row = Order.objects.get(pk=body["id"])
        self.assertNotEqual(order_row.public_status_token_digest, raw_token)
        idem_row = IdempotencyRecord.objects.get(
            workspace_id=self.workspace_id, caller_type="public_guest"
        )
        self.assertNotIn("public_status_token", idem_row.response_body)
        self.assertNotIn(raw_token, str(idem_row.response_body))

        # Replay omits raw public_status_token
        _, replay_headers = self._public_headers(client=browser, key="pub-key-1")
        replayed = browser.post(
            f"/v1/public/profiles/{self.profile.slug}/orders",
            data=payload,
            content_type="application/json",
            **replay_headers,
        )
        self.assertEqual(replayed.status_code, 201)
        self.assertEqual(replayed["Idempotent-Replayed"], "true")
        self.assertNotIn("public_status_token", replayed.json())

        # Public status requires exact X-Order-Token
        anon = Client()
        status_url = f"/v1/public/profiles/{self.profile.slug}/orders/{body['id']}"
        self.assertEqual(anon.get(status_url).status_code, 404)
        mismatch = raw_token[:-1] + ("A" if raw_token[-1] != "A" else "B")
        self.assertEqual(anon.get(status_url, HTTP_X_ORDER_TOKEN=mismatch).status_code, 404)

        status_res = anon.get(status_url, HTTP_X_ORDER_TOKEN=raw_token)
        self.assertEqual(status_res.status_code, 200)
        status_body = status_res.json()
        self.assertEqual(status_body["status"], "submitted")
        for pii in (
            "guest_name",
            "guest_phone",
            "guest_email",
            "notes",
            "customer_id",
            "workspace_id",
            "public_status_token",
        ):
            self.assertNotIn(pii, status_body)

    def test_order_lifecycle_and_cancellation(self):
        item, _ = self._create_menu_item(publish=True)
        order_res = self.client.post(
            ORDERS_URL,
            data={"items": [{"menu_item_id": item["id"], "quantity": 1}]},
            content_type="application/json",
            **self._headers(key="life-1"),
        )
        order_id = order_res.json()["id"]
        etag = order_res["ETag"]

        for step, expected_status in (
            ("confirm", "confirmed"),
            ("prepare", "preparing"),
            ("ready", "ready"),
            ("complete", "completed"),
        ):
            res = self._empty_post(
                f"{ORDERS_URL}/{order_id}/{step}",
                **self._headers(if_match=etag, key=f"step-{step}"),
            )
            self.assertEqual(res.status_code, 200, res.content)
            self.assertEqual(res.json()["status"], expected_status)
            etag = res["ETag"]

        # Cancel after complete -> 409
        bad_cancel = self.client.post(
            f"{ORDERS_URL}/{order_id}/cancel",
            data={"reason": "Too late"},
            content_type="application/json",
            **self._headers(if_match=etag),
        )
        self.assertEqual(bad_cancel.status_code, 409)

        # Cancel an in-progress order
        order2 = self.client.post(
            ORDERS_URL,
            data={"items": [{"menu_item_id": item["id"], "quantity": 1}]},
            content_type="application/json",
            **self._headers(key="life-2"),
        )
        o2_id = order2.json()["id"]
        cancelled = self.client.post(
            f"{ORDERS_URL}/{o2_id}/cancel",
            data={"reason": "Customer left"},
            content_type="application/json",
            **self._headers(if_match=order2["ETag"]),
        )
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["status"], "cancelled")
        self.assertEqual(cancelled.json()["cancellation_reason"], "Customer left")

    def test_bigint_credential_scopes_rbac_entitlement_and_isolation(self):
        # Issue Bearer credential with 64-bit scopes (2^30..2^33)
        with patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True, 0),
        ):
            issued = credential_management().issue_credential(
                self.owner_token,
                UUID(self.workspace_id),
                "127.0.0.1",
                label="POS Integration",
                scopes=["menu:read", "menu:write", "orders:read", "orders:write"],
                key="cred-p11-1",
                request_id=str(uuid4()),
            )
            token = issued.secret
            cred = ApiCredential.objects.get(workspace_id=self.workspace_id)
            self.assertEqual(cred.scope_mask, (1 << 30) + (1 << 31) + (1 << 32) + (1 << 33))

            bearer = Client()
            # Create menu item via Bearer (requires HTTPS)
            created = bearer.post(
                MENU_URL,
                data={
                    "name_en": "Americano",
                    "name_ar": "أمريكانو",
                    "price_minor": 5000,
                    "currency": "EGP",
                },
                content_type="application/json",
                secure=True,
                HTTP_AUTHORIZATION=f"Bearer {token}",
            )
            self.assertEqual(created.status_code, 201, created.content)
            item_id = created.json()["id"]
            pub = bearer.generic(
                "POST",
                f"{MENU_URL}/{item_id}/publish",
                "",
                secure=True,
                HTTP_AUTHORIZATION=f"Bearer {token}",
                HTTP_IF_MATCH=created["ETag"],
            )
            self.assertEqual(pub.status_code, 200)

            # Submit order via Bearer -> source == "api"
            order_res = bearer.post(
                ORDERS_URL,
                data={"items": [{"menu_item_id": item_id, "quantity": 1}]},
                content_type="application/json",
                secure=True,
                HTTP_AUTHORIZATION=f"Bearer {token}",
                HTTP_IDEMPOTENCY_KEY="api-order-1",
            )
            self.assertEqual(order_res.status_code, 201, order_res.content)
            self.assertEqual(order_res.json()["source"], "api")

        # Cross-tenant isolation: another workspace cannot see item or order
        _, other_token, _ = make_account()
        other_ws = (
            service()
            .create(other_token, "Other Cafe", "en", "other-cafe", "local", str(uuid4()))
            .body["id"]
        )
        grant_orders(other_ws)
        other_client = Client(enforce_csrf_checks=True)
        other_client.cookies["modora_session"] = other_token
        self.assertEqual(
            other_client.get(
                f"{MENU_URL}/{item_id}", **self._headers(client=other_client, workspace_id=other_ws)
            ).status_code,
            404,
        )
        self.assertEqual(
            other_client.get(
                f"{ORDERS_URL}/{order_res.json()['id']}",
                **self._headers(client=other_client, workspace_id=other_ws),
            ).status_code,
            404,
        )

        # Branch-scoped ActorScope isolation + receptionist RBAC (cannot write menu)
        now = timezone.now()
        branch_a = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "A", "ar": "أ"},
            code="A",
            status="active",
            created_at=now,
            updated_at=now,
        )
        branch_b = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "B", "ar": "ب"},
            code="B",
            status="active",
            created_at=now,
            updated_at=now,
        )
        dept_a = Department.objects.create(
            workspace_id=self.workspace_id,
            branch=branch_a,
            name={"en": "D", "ar": "د"},
            code="D",
            status="active",
            created_at=now,
            updated_at=now,
        )
        loc_b = Location.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Loc B", "ar": "فرع ب"},
            kind="physical",
            time_zone="Africa/Cairo",
            branch_id=branch_b.pk,
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        staff_user, staff_token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace_id,
            user=staff_user,
            role="receptionist",
            status="active",
            branch=branch_a,
            department=dept_a,
        )
        staff_client = Client(enforce_csrf_checks=True)
        staff_client.cookies["modora_session"] = staff_token
        # Receptionist cannot write menu -> 403
        deny_menu = staff_client.post(
            MENU_URL,
            data={"name_en": "X", "name_ar": "س", "price_minor": 100, "currency": "EGP"},
            content_type="application/json",
            **self._headers(client=staff_client),
        )
        self.assertEqual(deny_menu.status_code, 403)
        # Owner creates item in Branch B; Branch A staff cannot see it -> 404
        b_item, _ = self._create_menu_item({"location_id": str(loc_b.pk)}, publish=True)
        self.assertEqual(
            staff_client.get(
                f"{MENU_URL}/{b_item['id']}", **self._headers(client=staff_client)
            ).status_code,
            404,
        )

        # Entitlement disabled -> 403 on private, 404 on public
        WorkspaceEntitlement.objects.filter(
            workspace_id=self.workspace_id, module_code="orders"
        ).update(is_enabled=False)
        self.assertEqual(self.client.get(MENU_URL, **self._headers()).status_code, 403)
        self.assertEqual(
            Client().get(f"/v1/public/profiles/{self.profile.slug}/menu").status_code, 404
        )

    def test_orders_list_query_count_is_constant(self):
        item, _ = self._create_menu_item(publish=True)
        for i in range(15):
            res = self.client.post(
                ORDERS_URL,
                data={"items": [{"menu_item_id": item["id"], "quantity": 1 + (i % 3)}]},
                content_type="application/json",
                **self._headers(key=f"qcount-{i}"),
            )
            self.assertEqual(res.status_code, 201)

        with CaptureQueriesContext(connection) as ctx:
            listed = self.client.get(f"{ORDERS_URL}?limit=15", **self._headers())
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["items"]), 15)
        # Constant queries regardless of 15 items (session + membership + entitlement + order page + prefetch line_items)
        self.assertLessEqual(len(ctx), 10)
