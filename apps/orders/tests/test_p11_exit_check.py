from unittest.mock import patch
from uuid import UUID, uuid4

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.catalog.models import ProfessionalProfile
from apps.integrations.application.credential_types import CredentialAdmission
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event, WebhookDelivery, WebhookEndpoint
from apps.orders.application.ports import OrdersAdmissionDecision
from apps.orders.models import Order
from apps.workspaces.application.entitlements import grant_orders
from apps.workspaces.models import WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class P11ExitCheckTests(TestCase):
    def test_full_menu_to_order_workflow_across_channels_with_webhooks(self):
        _, owner_token, _ = make_account()
        ws_id = (
            service()
            .create(owner_token, "Zamalek Bistro", "en", "zamalek-bistro", "local", str(uuid4()))
            .body["id"]
        )
        grant_orders(ws_id)
        now = timezone.now()
        slug = "zamalek-bistro"
        ProfessionalProfile.objects.create(
            workspace_id=ws_id,
            slug=slug,
            display_name={"en": "Zamalek Bistro", "ar": "بيسترو الزمالك"},
            status="published",
            published_at=now,
            created_at=now,
            updated_at=now,
        )

        # Register active webhook endpoint for all P11 events
        p11_events = [
            "menu.item_created",
            "menu.item_updated",
            "menu.item_published",
            "order.submitted",
            "order.confirmed",
            "order.preparing",
            "order.ready",
            "order.completed",
        ]
        endpoint = WebhookEndpoint.objects.create(
            workspace_id=ws_id,
            label="Orders Hook",
            url="https://hooks.example.com/orders",
            event_types=p11_events,
            status="active",
            created_at=now,
            updated_at=now,
        )

        with (
            patch(
                "apps.orders.infrastructure.rate_limit.OrdersRateLimiter.admit",
                return_value=OrdersAdmissionDecision(True),
            ),
            patch(
                "apps.orders.infrastructure.rate_limit.PublicOrdersRateLimiter.admit",
                return_value=OrdersAdmissionDecision(True),
            ),
            patch(
                "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
                return_value=CredentialAdmission(True, 0),
            ),
            patch("apps.integrations.application.events._default_enqueue"),
        ):
            # 1. Owner creates and publishes menu item via session
            owner = Client(enforce_csrf_checks=True)
            owner.cookies["modora_session"] = owner_token
            csrf = owner.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            hdrs = {
                "HTTP_MODORA_WORKSPACE": ws_id,
                "HTTP_ORIGIN": ORIGIN,
                "HTTP_X_CSRFTOKEN": csrf,
            }
            item = owner.post(
                "/v1/menu_items",
                data={
                    "name_en": "Shakshuka",
                    "name_ar": "شكشوكة",
                    "price_minor": 12500,
                    "currency": "EGP",
                },
                content_type="application/json",
                **hdrs,
            )
            self.assertEqual(item.status_code, 201)
            item_id = item.json()["id"]
            pub = owner.generic(
                "POST",
                f"/v1/menu_items/{item_id}/publish",
                "",
                HTTP_IF_MATCH=item["ETag"],
                **hdrs,
            )
            self.assertEqual(pub.status_code, 200)

            # 2. Public guest browses menu and submits order with duplicate retry
            guest = Client(enforce_csrf_checks=True)
            public_menu = guest.get(f"/v1/public/profiles/{slug}/menu")
            self.assertEqual(public_menu.status_code, 200)
            self.assertEqual(len(public_menu.json()["items"]), 1)

            g_csrf = guest.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            g_payload = {
                "items": [{"menu_item_id": item_id, "quantity": 2}],
                "guest_name": "Layla",
                "guest_phone": "+201122334455",
            }
            pub_order = guest.post(
                f"/v1/public/profiles/{slug}/orders",
                data=g_payload,
                content_type="application/json",
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=g_csrf,
                HTTP_IDEMPOTENCY_KEY="exit-pub-1",
            )
            self.assertEqual(pub_order.status_code, 201)
            pub_body = pub_order.json()
            raw_token = pub_body["public_status_token"]
            self.assertEqual(pub_body["total_minor"], 25000)

            # Duplicate public retry replays without leaking token again
            g_csrf2 = guest.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            pub_retry = guest.post(
                f"/v1/public/profiles/{slug}/orders",
                data=g_payload,
                content_type="application/json",
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=g_csrf2,
                HTTP_IDEMPOTENCY_KEY="exit-pub-1",
            )
            self.assertEqual(pub_retry.status_code, 201)
            self.assertEqual(pub_retry["Idempotent-Replayed"], "true")
            self.assertNotIn("public_status_token", pub_retry.json())

            # 3. Price changes later; existing order snapshot remains 25000
            owner.patch(
                f"/v1/menu_items/{item_id}",
                data={"price_minor": 18000},
                content_type="application/json",
                HTTP_IF_MATCH=pub["ETag"],
                **hdrs,
            )

            # 4. Bearer API processes public order through completion
            issued = credential_management().issue_credential(
                owner_token,
                UUID(ws_id),
                "127.0.0.1",
                label="Kitchen Display",
                scopes=["orders:read", "orders:write"],
                key="exit-cred-1",
                request_id=str(uuid4()),
            )
            api = Client()
            api_order = api.get(
                f"/v1/orders/{pub_body['id']}",
                secure=True,
                HTTP_AUTHORIZATION=f"Bearer {issued.secret}",
            )
            self.assertEqual(api_order.status_code, 200)
            etag = api_order["ETag"]
            for step in ("confirm", "prepare", "ready", "complete"):
                resp = api.generic(
                    "POST",
                    f"/v1/orders/{pub_body['id']}/{step}",
                    "",
                    secure=True,
                    HTTP_AUTHORIZATION=f"Bearer {issued.secret}",
                    HTTP_IF_MATCH=etag,
                )
                self.assertEqual(resp.status_code, 200, resp.content)
                etag = resp["ETag"]

            # 5. Guest checks final status with one-time token (zero PII, snapshot preserved)
            status = Client().get(
                f"/v1/public/profiles/{slug}/orders/{pub_body['id']}",
                HTTP_X_ORDER_TOKEN=raw_token,
            )
            self.assertEqual(status.status_code, 200)
            self.assertEqual(status.json()["status"], "completed")
            self.assertEqual(status.json()["total_minor"], 25000)
            self.assertNotIn("guest_name", status.json())
            self.assertNotIn("guest_phone", status.json())

        # Verify single order, outbox deliveries, and PII-free audit/events
        self.assertEqual(Order.objects.filter(workspace_id=ws_id).count(), 1)
        emitted = set(Event.objects.filter(workspace_id=ws_id).values_list("type", flat=True))
        self.assertTrue(set(p11_events).issubset(emitted))
        self.assertEqual(
            WebhookDelivery.objects.filter(workspace_id=ws_id, endpoint=endpoint).count(),
            len(p11_events),
        )
        self.assertTrue(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=ws_id, action="order.completed"
            ).exists()
        )

    def test_verified_account_public_order_recovery_rotation_and_authorization(self):
        from datetime import timedelta

        _, owner_token, _ = make_account()
        ws_id = (
            service()
            .create(owner_token, "Maadi Roasters", "en", "maadi-roasters", "local", str(uuid4()))
            .body["id"]
        )
        grant_orders(ws_id)
        now = timezone.now()
        slug = "maadi-roasters"
        ProfessionalProfile.objects.create(
            workspace_id=ws_id,
            slug=slug,
            display_name={"en": "Maadi Roasters", "ar": "محمصة المعادي"},
            status="published",
            published_at=now,
            created_at=now,
            updated_at=now,
        )
        _, customer_token, _ = make_account()
        _, other_token, _ = make_account()
        inactive_account, inactive_token, _ = make_account()
        inactive_account.credential.is_active = False
        inactive_account.credential.save(update_fields=["is_active"])

        with (
            patch(
                "apps.orders.infrastructure.rate_limit.OrdersRateLimiter.admit",
                return_value=OrdersAdmissionDecision(True),
            ),
            patch(
                "apps.orders.infrastructure.rate_limit.PublicOrdersRateLimiter.admit",
                return_value=OrdersAdmissionDecision(True),
            ),
            patch("apps.integrations.application.events._default_enqueue"),
        ):
            owner = Client(enforce_csrf_checks=True)
            owner.cookies["modora_session"] = owner_token
            csrf = owner.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            hdrs = {
                "HTTP_MODORA_WORKSPACE": ws_id,
                "HTTP_ORIGIN": ORIGIN,
                "HTTP_X_CSRFTOKEN": csrf,
            }
            item = owner.post(
                "/v1/menu_items",
                data={
                    "name_en": "Cold Brew",
                    "name_ar": "كولد برو",
                    "price_minor": 9500,
                    "currency": "EGP",
                },
                content_type="application/json",
                **hdrs,
            )
            self.assertEqual(item.status_code, 201)
            item_id = item.json()["id"]
            self.assertEqual(
                owner.generic(
                    "POST",
                    f"/v1/menu_items/{item_id}/publish",
                    "",
                    HTTP_IF_MATCH=item["ETag"],
                    **hdrs,
                ).status_code,
                200,
            )

            # Unauthenticated / unverified account cannot use account_recovery
            anon = Client(enforce_csrf_checks=True)
            a_csrf = anon.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            payload = {
                "items": [{"menu_item_id": item_id, "quantity": 1}],
                "guest_name": "Nadia",
                "guest_phone": "+201000111222",
                "account_recovery": True,
            }
            self.assertEqual(
                anon.post(
                    f"/v1/public/profiles/{slug}/orders",
                    data=payload,
                    content_type="application/json",
                    HTTP_ORIGIN=ORIGIN,
                    HTTP_X_CSRFTOKEN=a_csrf,
                    HTTP_IDEMPOTENCY_KEY="unauth-rec-1",
                ).status_code,
                401,
            )
            self.assertEqual(anon.get(f"/v1/public/profiles/{slug}/orders").status_code, 401)

            inactive = Client(enforce_csrf_checks=True)
            inactive.cookies["modora_session"] = inactive_token
            u_csrf = inactive.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            self.assertEqual(
                inactive.post(
                    f"/v1/public/profiles/{slug}/orders",
                    data=payload,
                    content_type="application/json",
                    HTTP_ORIGIN=ORIGIN,
                    HTTP_X_CSRFTOKEN=u_csrf,
                    HTTP_IDEMPOTENCY_KEY="inactive-rec-1",
                ).status_code,
                401,
            )

            # Verified account submits order -> simulated lost response -> same-key retry rotates token
            customer = Client(enforce_csrf_checks=True)
            customer.cookies["modora_session"] = customer_token
            c_csrf = customer.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            first = customer.post(
                f"/v1/public/profiles/{slug}/orders",
                data=payload,
                content_type="application/json",
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=c_csrf,
                HTTP_IDEMPOTENCY_KEY="lost-resp-key-1",
            )
            self.assertEqual(first.status_code, 201)
            self.assertEqual(first["Cache-Control"], "private, no-store")
            order_id = first.json()["id"]
            token_1 = first.json()["public_status_token"]

            c_csrf2 = customer.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            replayed = customer.post(
                f"/v1/public/profiles/{slug}/orders",
                data=payload,
                content_type="application/json",
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=c_csrf2,
                HTTP_IDEMPOTENCY_KEY="lost-resp-key-1",
            )
            self.assertEqual(replayed.status_code, 201)
            self.assertEqual(replayed["Idempotent-Replayed"], "true")
            self.assertEqual(replayed.json()["id"], order_id)
            token_2 = replayed.json()["public_status_token"]
            self.assertNotEqual(token_2, token_1)
            self.assertEqual(Order.objects.filter(workspace_id=ws_id).count(), 1)

            # Previous token is invalidated; rotated token works
            self.assertEqual(
                Client()
                .get(
                    f"/v1/public/profiles/{slug}/orders/{order_id}",
                    HTTP_X_ORDER_TOKEN=token_1,
                )
                .status_code,
                404,
            )
            status_ok = Client().get(
                f"/v1/public/profiles/{slug}/orders/{order_id}",
                HTTP_X_ORDER_TOKEN=token_2,
            )
            self.assertEqual(status_ok.status_code, 200)
            self.assertEqual(status_ok["Cache-Control"], "private, no-store")

            # List recoverable orders shows only the owner account's order
            listed = customer.get(f"/v1/public/profiles/{slug}/orders")
            self.assertEqual(listed.status_code, 200)
            self.assertEqual([r["id"] for r in listed.json()["results"]], [order_id])

            other = Client(enforce_csrf_checks=True)
            other.cookies["modora_session"] = other_token
            self.assertEqual(other.get(f"/v1/public/profiles/{slug}/orders").json()["results"], [])
            o_csrf = other.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            self.assertEqual(
                other.generic(
                    "POST",
                    f"/v1/public/profiles/{slug}/orders/{order_id}/recover",
                    "",
                    HTTP_ORIGIN=ORIGIN,
                    HTTP_X_CSRFTOKEN=o_csrf,
                ).status_code,
                404,
            )

            # Explicit recovery rotates token again and invalidates token_2
            c_csrf3 = customer.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            recovered = customer.generic(
                "POST",
                f"/v1/public/profiles/{slug}/orders/{order_id}/recover",
                "",
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=c_csrf3,
            )
            self.assertEqual(recovered.status_code, 200)
            self.assertEqual(recovered["Cache-Control"], "private, no-store")
            token_3 = recovered.json()["public_status_token"]
            self.assertNotEqual(token_3, token_2)
            self.assertEqual(
                Client()
                .get(
                    f"/v1/public/profiles/{slug}/orders/{order_id}",
                    HTTP_X_ORDER_TOKEN=token_2,
                )
                .status_code,
                404,
            )
            self.assertEqual(
                Client()
                .get(
                    f"/v1/public/profiles/{slug}/orders/{order_id}",
                    HTTP_X_ORDER_TOKEN=token_3,
                )
                .status_code,
                200,
            )

            # Expired recovery window (>30 days) returns 404 anti-enumeration
            Order.objects.filter(pk=order_id).update(submitted_at=now - timedelta(days=31))
            c_csrf4 = customer.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            self.assertEqual(
                customer.generic(
                    "POST",
                    f"/v1/public/profiles/{slug}/orders/{order_id}/recover",
                    "",
                    HTTP_ORIGIN=ORIGIN,
                    HTTP_X_CSRFTOKEN=c_csrf4,
                ).status_code,
                404,
            )
            self.assertEqual(
                Client()
                .get(
                    f"/v1/public/profiles/{slug}/orders/{order_id}",
                    HTTP_X_ORDER_TOKEN=token_3,
                )
                .status_code,
                404,
            )
