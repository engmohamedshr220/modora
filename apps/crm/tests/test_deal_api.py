from unittest.mock import patch
from uuid import uuid4

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.crm.application.ports import LeadAdmissionDecision
from apps.crm.models import Deal, Lead
from apps.integrations.application.credential_types import CredentialAdmission
from apps.integrations.bootstrap import credential_management
from apps.workspaces.application.entitlements import grant_crm
from apps.workspaces.models import Branch, Membership
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"


class ApiFixtures:
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Clinic", "en", "deal-api", "local", str(uuid4()))
            .body["id"]
        )
        grant_crm(self.workspace_id)
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token
        self.admission = patch(
            "apps.crm.infrastructure.rate_limits.LeadAdmission.admit",
            return_value=LeadAdmissionDecision(True),
        )
        self.admission_mock = self.admission.start()
        self.addCleanup(self.admission.stop)
        self.credential_admission = patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True),
        )
        self.credential_admission.start()
        self.addCleanup(self.credential_admission.stop)

    def headers(self, *, client=None, key=None, etag=None):
        client = client or self.client
        csrf = client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        headers = {
            "HTTP_MODORA_WORKSPACE": self.workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": csrf,
        }
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        if etag is not None:
            headers["HTTP_IF_MATCH"] = etag
        return headers

    def member(self, role, branch=None):
        account, token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace_id, user=account, role=role, status="active", branch=branch
        )
        client = Client(enforce_csrf_checks=True)
        client.cookies["modora_session"] = token
        return client

    def credential(self, scopes):
        return (
            credential_management()
            .issue_credential(
                self.token,
                self.workspace_id,
                "127.0.0.1",
                label="test credential",
                scopes=scopes,
                key=str(uuid4()),
                request_id=str(uuid4()),
            )
            .secret
        )

    def lead(self, *, branch=None):
        now = timezone.now()
        return Lead.objects.create(
            workspace_id=self.workspace_id,
            branch=branch,
            full_name="Private inquiry",
            email="private@example.invalid",
            source="manual",
            created_at=now,
            updated_at=now,
        )

    def convert(self, lead, *, key="conversion", client=None, title="Private title"):
        client = client or self.client
        return client.post(
            f"/v1/leads/{lead.pk}/deal",
            data={"title": title},
            content_type="application/json",
            **self.headers(client=client, key=key),
        )


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class DealApiTests(ApiFixtures, TestCase):
    def test_conversion_link_retry_conflict_and_strict_inputs(self):
        lead = self.lead()
        created = self.convert(lead)
        self.assertEqual(created.status_code, 201, created.content)
        deal_id = created.json()["id"]
        self.assertEqual(created["ETag"], '"v1"')
        self.assertEqual(created["Location"], f"/v1/deals/{deal_id}")
        self.assertEqual(created["Cache-Control"], "no-store")
        replay = self.convert(lead)
        self.assertEqual(replay.json(), created.json())
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        conflict = self.convert(lead, key="second")
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["code"], "deal_already_exists")
        self.assertEqual(conflict.json()["deal_id"], deal_id)
        self.assertNotIn("Private title", conflict.content.decode())
        self.assertEqual(
            self.convert(lead, title="Changed").json()["code"], "idempotency_key_reused"
        )
        self.admission_mock.reset_mock()
        detail = self.client.get(f"/v1/leads/{lead.pk}", HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.admission_mock.assert_called_once()
        self.assertEqual(detail["Link"], f'</v1/deals/{deal_id}>; rel="related"')
        for query in ("?stage=qualified&stage=proposal", "?unknown=1", "?limit=101"):
            self.assertEqual(
                self.client.get(
                    f"/v1/deals{query}", HTTP_MODORA_WORKSPACE=self.workspace_id
                ).status_code,
                400,
            )
        invalid = self.client.post(
            f"/v1/leads/{self.lead().pk}/deal",
            data={"title": "ok", "extra": 1},
            content_type="application/json",
            **self.headers(key="invalid"),
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(Deal.objects.count(), 1)

    def test_scoped_roles_and_cross_workspace_concealment(self):
        now = timezone.now()
        branch = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "North"},
            code="north",
            created_at=now,
            updated_at=now,
        )
        hidden = self.lead()
        visible = self.lead(branch=branch)
        hidden_deal = self.convert(hidden, key="hidden").json()["id"]
        visible_deal = self.convert(visible, key="visible").json()["id"]
        provider = self.member("provider", branch)
        response = provider.get(f"/v1/deals/{hidden_deal}", HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            provider.get(
                f"/v1/deals/{visible_deal}", HTTP_MODORA_WORKSPACE=self.workspace_id
            ).status_code,
            200,
        )
        denied = provider.patch(
            f"/v1/deals/{visible_deal}/stage",
            data={"stage_code": "proposal"},
            content_type="application/json",
            **self.headers(client=provider, key="provider-move", etag='"v1"'),
        )
        self.assertEqual(denied.status_code, 403)
        receptionist = self.member("receptionist", branch)
        moved = receptionist.patch(
            f"/v1/deals/{visible_deal}/stage",
            data={"stage_code": "proposal"},
            content_type="application/json",
            **self.headers(client=receptionist, key="receptionist-move", etag='"v1"'),
        )
        self.assertEqual(moved.status_code, 200, moved.content)
        _, other_token, _ = make_account()
        other_workspace = (
            service()
            .create(other_token, "Other", "en", "other-deal", "local", str(uuid4()))
            .body["id"]
        )
        grant_crm(other_workspace)
        other = Client()
        other.cookies["modora_session"] = other_token
        self.assertEqual(
            other.get(
                f"/v1/deals/{visible_deal}", HTTP_MODORA_WORKSPACE=other_workspace
            ).status_code,
            404,
        )

    def test_bearer_scopes_are_independent_and_link_requires_both_reads(self):
        lead = self.lead()
        deal_id = self.convert(lead).json()["id"]
        lead_only = self.credential(["crm:read"])
        both = self.credential(["crm:read", "deals:read"])
        deal_writer = self.credential(["deals:write"])
        bearer = Client()

        def get(path, secret):
            return bearer.get(path, HTTP_AUTHORIZATION=f"Bearer {secret}", secure=True)

        self.assertEqual(get("/v1/deals", lead_only).status_code, 403)
        self.assertNotIn("Link", get(f"/v1/leads/{lead.pk}", lead_only))
        self.assertEqual(
            get(f"/v1/leads/{lead.pk}", both)["Link"], f'</v1/deals/{deal_id}>; rel="related"'
        )
        self.assertEqual(get(f"/v1/deals/{deal_id}", both).status_code, 200)
        response = bearer.patch(
            f"/v1/deals/{deal_id}/stage",
            data={"stage_code": "proposal"},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {deal_writer}",
            HTTP_IDEMPOTENCY_KEY="bearer-move",
            HTTP_IF_MATCH='"v1"',
            secure=True,
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(get("/v1/pipeline", deal_writer).status_code, 403)
