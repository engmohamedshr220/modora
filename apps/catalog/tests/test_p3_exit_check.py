from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from django.db import connections
from django.test import Client, TestCase, TransactionTestCase, override_settings

from apps.catalog.application.ports import Admission
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event, WebhookDelivery
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "https://testserver"


class DenyPublicAdmission:
    def admit(self, source):
        return Admission(False, retry_after=13)


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    WEBHOOK_ALLOW_LOOPBACK_HTTP=True,
    WEBHOOK_SIGNING_SECRET_KEY=Fernet.generate_key().decode("ascii"),
)
class P3ExitCheckTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service().create(self.token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        )
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token
        self.public_client = Client()

    def _csrf(self):
        return self.client.get("/v1/identity/sessions/csrf", secure=True).json()["csrf_token"]

    def _headers(self, *, idempotency_key=None):
        headers = {
            "HTTP_MODORA_WORKSPACE": self.workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self._csrf(),
        }
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        return headers

    def test_p3_end_to_end_business_setup_and_publishing_flow(self):
        # 1. Before onboarding, publish fails with 403 entitlement_required after drafting profile
        draft = self.client.patch(
            "/v1/profile",
            data={
                "slug": "dr-layla",
                "display_name": {"ar": "د. ليلى", "en": "Dr. Layla"},
                "headline": {"en": "Consultant"},
                "bio": {"en": "20 years experience"},
            },
            content_type="application/json",
            secure=True,
            **self._headers(),
        )
        self.assertEqual(draft.status_code, 200)
        self.assertEqual(
            self.client.post(
                "/v1/profile/publish",
                data={},
                content_type="application/json",
                secure=True,
                **self._headers(),
            ).status_code,
            403,
        )

        # Complete onboarding (grants professional_profile and service_catalog)
        confirm = self.client.post(
            "/v1/onboarding/confirm",
            data={"selected_modules": ["professional_profile", "service_catalog"]},
            content_type="application/json",
            secure=True,
            **self._headers(idempotency_key="p3-exit-onboard"),
        )
        self.assertEqual(confirm.status_code, 200)

        # Without active public location/service, publish fails with 400 validation_error
        missing_reqs = self.client.post(
            "/v1/profile/publish",
            data={},
            content_type="application/json",
            secure=True,
            **self._headers(),
        )
        self.assertEqual(missing_reqs.status_code, 400)
        self.assertEqual(
            {e["field"] for e in missing_reqs.json()["errors"]},
            {"locations", "services"},
        )

        # 2. Create location, service, self-provider, assignment, customer policy + contact
        loc = self.client.post(
            "/v1/locations",
            data={"name": {"en": "Zamalek"}, "kind": "physical", "time_zone": "Africa/Cairo"},
            content_type="application/json",
            secure=True,
            **self._headers(),
        )
        self.assertEqual(loc.status_code, 201)
        loc_id = loc.json()["id"]

        svc = self.client.post(
            "/v1/services",
            data={
                "name": {"en": "Initial Consult"},
                "duration_minutes": 30,
                "price_amount": "300.00",
                "currency": "EGP",
            },
            content_type="application/json",
            secure=True,
            **self._headers(),
        )
        self.assertEqual(svc.status_code, 201)
        svc_id = svc.json()["id"]

        prov = self.client.post(
            "/v1/providers",
            data={"display_name": {"en": "Dr. Layla"}, "link_current_member": True},
            content_type="application/json",
            secure=True,
            **self._headers(),
        )
        self.assertEqual(prov.status_code, 201)
        prov_id = prov.json()["id"]

        assign = self.client.post(
            "/v1/provider_assignments",
            data={"provider_id": prov_id, "service_id": svc_id, "location_id": loc_id},
            content_type="application/json",
            secure=True,
            **self._headers(),
        )
        self.assertEqual(assign.status_code, 201)

        cust = self.client.post(
            "/v1/customers",
            data={"full_name": "Nadia Ali", "email": "nadia@example.com", "notes": "Private note"},
            content_type="application/json",
            secure=True,
            **self._headers(),
        )
        self.assertEqual(cust.status_code, 201)

        # 3. Before publish, public slug returns 404 (draft stays private), preview returns 200
        self.assertEqual(self.public_client.get("/v1/public/profiles/dr-layla").status_code, 404)
        self.assertEqual(self.public_client.get("/v1/public/profiles/INVALID").status_code, 404)
        preview = self.client.get(
            "/v1/profile/preview", HTTP_MODORA_WORKSPACE=self.workspace_id, secure=True
        )
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.json()["profile"]["status"], "draft")
        self.assertEqual(len(preview.json()["locations"]), 1)
        self.assertEqual(len(preview.json()["services"]), 1)
        self.assertEqual(len(preview.json()["providers"]), 1)

        # 4. Register webhook endpoint subscribed to profile.published, profile.unpublished, service.updated, customer.created
        ep = self.client.post(
            "/v1/webhook_endpoints",
            data={
                "label": "P3 Hook",
                "url": "http://127.0.0.1:9999/hook",
                "event_types": [
                    "profile.published",
                    "profile.unpublished",
                    "service.updated",
                    "customer.created",
                ],
            },
            content_type="application/json",
            secure=True,
            **self._headers(idempotency_key="p3-hook-1"),
        )
        self.assertEqual(ep.status_code, 201)

        # 5. Publish profile -> 200, public profile returns 200 with NO private/customer fields
        published = self.client.post(
            "/v1/profile/publish",
            data={},
            content_type="application/json",
            secure=True,
            **self._headers(idempotency_key="p3-pub-1"),
        )
        self.assertEqual(published.status_code, 200)
        self.assertEqual(published.json()["status"], "published")

        public_resp = self.public_client.get("/v1/public/profiles/dr-layla")
        self.assertEqual(public_resp.status_code, 200)
        pub_data = public_resp.json()
        self.assertEqual(pub_data["profile"]["slug"], "dr-layla")
        self.assertNotIn("workspace_id", pub_data["profile"])
        self.assertNotIn("version", pub_data["profile"])
        self.assertNotIn("customers", pub_data)
        self.assertNotIn("membership_id", pub_data["providers"][0])

        # 6. External Bearer client reads /v1/profile/preview and updates service
        cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="P3 Bearer",
            scopes=["catalog:read", "catalog:write"],
            key="p3-bearer-1",
            request_id=str(uuid4()),
        )
        bearer = Client()
        b_preview = bearer.get(
            "/v1/profile/preview",
            HTTP_AUTHORIZATION=f"Bearer {cred.secret}",
            secure=True,
        )
        self.assertEqual(b_preview.status_code, 200)
        b_svc = bearer.patch(
            f"/v1/services/{svc_id}",
            data={"price_amount": "350.00"},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {cred.secret}",
            HTTP_IF_MATCH='"v1"',
            secure=True,
        )
        self.assertEqual(b_svc.status_code, 200)

        # 7. Verify outbox events & WebhookDelivery rows
        self.assertEqual(Event.objects.filter(type="profile.published").count(), 1)
        self.assertEqual(Event.objects.filter(type="service.updated").count(), 1)
        cust_ev = Event.objects.get(type="customer.created")
        self.assertEqual(set(cust_ev.data.keys()), {"object", "id", "is_active", "updated_at"})
        self.assertEqual(
            WebhookDelivery.objects.filter(
                workspace_id=self.workspace_id,
                event__type__in=["profile.published", "service.updated"],
            ).count(),
            2,
        )

        # 8. Unpublish profile -> 200, public slug returns 404 again
        unpublished = self.client.post(
            "/v1/profile/unpublish",
            data={},
            content_type="application/json",
            secure=True,
            **self._headers(idempotency_key="p3-unpub-1"),
        )
        self.assertEqual(unpublished.status_code, 200)
        self.assertEqual(unpublished.json()["status"], "draft")
        self.assertEqual(self.public_client.get("/v1/public/profiles/dr-layla").status_code, 404)
        self.assertEqual(Event.objects.filter(type="profile.unpublished").count(), 1)

        # Public rate limit
        from apps.catalog.bootstrap import publishing_service as real_factory

        limited_pub = real_factory()
        limited_pub.public_admission = DenyPublicAdmission()
        with patch(
            "apps.catalog.api.publishing_views.publishing_service", return_value=limited_pub
        ):
            rl = self.public_client.get("/v1/public/profiles/dr-layla")
            self.assertEqual(rl.status_code, 429)
            self.assertEqual(rl["Retry-After"], "13")


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class PublishingConcurrencyTests(TransactionTestCase):
    def test_concurrent_publish_allows_only_one(self):
        _, token, _ = make_account()
        workspace_id = (
            service().create(token, "Clinic", "en", "key", "local", str(uuid4())).body["id"]
        )
        c = Client(enforce_csrf_checks=True)
        c.cookies["modora_session"] = token
        csrf = c.get("/v1/identity/sessions/csrf", secure=True).json()["csrf_token"]
        headers = {
            "HTTP_MODORA_WORKSPACE": workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": csrf,
        }
        c.post(
            "/v1/onboarding/confirm",
            data={"selected_modules": ["professional_profile", "service_catalog"]},
            content_type="application/json",
            secure=True,
            **headers,
        )
        c.patch(
            "/v1/profile",
            data={"slug": "race-pub", "display_name": {"en": "Race Pub"}},
            content_type="application/json",
            secure=True,
            **headers,
        )
        c.post(
            "/v1/locations",
            data={"name": {"en": "Loc"}, "kind": "physical", "time_zone": "UTC"},
            content_type="application/json",
            secure=True,
            **headers,
        )
        c.post(
            "/v1/services",
            data={"name": {"en": "Svc"}, "duration_minutes": 30, "currency": "EGP"},
            content_type="application/json",
            secure=True,
            **headers,
        )

        def _worker(idx):
            connections.close_all()
            try:
                wc = Client(enforce_csrf_checks=True)
                wc.cookies["modora_session"] = token
                w_csrf = wc.get("/v1/identity/sessions/csrf", secure=True).json()["csrf_token"]
                return wc.post(
                    "/v1/profile/publish",
                    data={},
                    content_type="application/json",
                    HTTP_MODORA_WORKSPACE=workspace_id,
                    HTTP_ORIGIN=ORIGIN,
                    HTTP_X_CSRFTOKEN=w_csrf,
                    HTTP_IDEMPOTENCY_KEY=f"race-pub-{idx}",
                    secure=True,
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(_worker, [1, 2]))

        self.assertEqual(sorted(statuses), [200, 409])
        self.assertEqual(
            Event.objects.filter(workspace_id=workspace_id, type="profile.published").count(),
            1,
        )
