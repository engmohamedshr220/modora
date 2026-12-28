import base64
import tempfile
from secrets import token_bytes
from unittest.mock import patch
from uuid import UUID, uuid4

from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.customers.models import Customer
from apps.integrations.application.credential_types import CredentialAdmission
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.legal.application.ports import LegalAdmissionDecision
from apps.workspaces.application.entitlements import grant_legal
from apps.workspaces.models import (
    Branch,
    Department,
    Membership,
    WorkspaceAuditEntry,
    WorkspaceEntitlement,
)
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
CASES_URL = "/v1/cases"


def _allow(*args, **kwargs):
    return LegalAdmissionDecision(True)


class LegalTestBase(TestCase):
    def setUp(self):
        self.tmp_storage = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_storage.cleanup)
        self.document_key = base64.urlsafe_b64encode(token_bytes(32)).decode("ascii")
        storage_override = override_settings(
            LEGAL_DOCUMENT_STORAGE_ROOT=self.tmp_storage.name,
            LEGAL_DOCUMENT_ENCRYPTION_KEY=self.document_key,
        )
        storage_override.enable()
        self.addCleanup(storage_override.disable)

        self.owner, self.owner_token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.owner_token, "Nile Legal", "en", "nile-legal", "local", str(uuid4()))
            .body["id"]
        )
        grant_legal(self.workspace_id)
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.owner_token

        rate_patch = patch(
            "apps.legal.infrastructure.rate_limit.LegalRateLimiter.admit",
            side_effect=_allow,
        )
        rate_patch.start()
        self.addCleanup(rate_patch.stop)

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

    def _empty_post(self, url, *, client=None, **headers):
        return (client or self.client).generic("POST", url, "", **headers)

    def _make_member(self, role="receptionist", *, branch_id=None, department_id=None):
        user, token, _ = make_account()
        now = timezone.now()
        Membership.objects.create(
            workspace_id=self.workspace_id,
            user=user,
            role=role,
            status="active",
            branch_id=branch_id,
            department_id=department_id,
            created_at=now,
            updated_at=now,
        )
        client = Client(enforce_csrf_checks=True)
        client.cookies["modora_session"] = token
        return user, token, client

    def _issue_credential(self, scopes):
        with patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True, 0),
        ):
            issued = credential_management().issue_credential(
                self.owner_token,
                UUID(self.workspace_id),
                "127.0.0.1",
                label="Legal Test Key",
                scopes=scopes,
                key=str(uuid4()),
                request_id=str(uuid4()),
            )
        return issued.secret

    def _create_case(self, overrides=None, *, client=None, key=None):
        payload = {
            "title": "Acme Corp v. Globex",
            "case_type": "litigation",
            "summary": "Confidential commercial contract dispute",
        }
        if overrides:
            payload.update(overrides)
        target = client or self.client
        return target.post(
            CASES_URL,
            data=payload,
            content_type="application/json",
            **self._headers(client=target, key=key or str(uuid4())),
        )


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class CasesApiTests(LegalTestBase):
    def test_case_crud_idempotency_etag_and_transitions(self):
        idem_key = f"case-{uuid4()}"
        created = self._create_case(key=idem_key)
        self.assertEqual(created.status_code, 201)
        case = created.json()
        self.assertEqual(case["status"], "open")
        self.assertTrue(case["case_number"].startswith("CASE-"))
        self.assertEqual(created["ETag"], '"1"')
        self.assertEqual(created["Location"], f"/v1/cases/{case['id']}")

        # Idempotent replay
        replayed = self._create_case(key=idem_key)
        self.assertEqual(replayed.status_code, 201)
        self.assertEqual(replayed["Idempotent-Replayed"], "true")
        self.assertEqual(replayed.json()["id"], case["id"])

        # Mismatched payload with same key -> 409
        mismatch = self._create_case({"title": "Different Title"}, key=idem_key)
        self.assertEqual(mismatch.status_code, 409)
        self.assertEqual(mismatch.json()["code"], "idempotency_key_reused")

        # PATCH requires If-Match
        missing_etag = self.client.patch(
            f"{CASES_URL}/{case['id']}",
            data={"title": "Renamed Case"},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(missing_etag.status_code, 428)

        # Stale If-Match -> 412
        stale = self.client.patch(
            f"{CASES_URL}/{case['id']}",
            data={"title": "Renamed Case"},
            content_type="application/json",
            **self._headers(if_match='"99"'),
        )
        self.assertEqual(stale.status_code, 412)

        # Valid PATCH -> version 2
        updated = self.client.patch(
            f"{CASES_URL}/{case['id']}",
            data={"title": "Renamed Case"},
            content_type="application/json",
            **self._headers(if_match='"1"'),
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated["ETag"], '"2"')
        self.assertEqual(updated.json()["title"], "Renamed Case")

        # Lifecycle transitions: open -> in_progress -> on_hold -> closed -> open -> archived
        etag = updated["ETag"]
        for action, expected_status in (
            ("start", "in_progress"),
            ("hold", "on_hold"),
            ("close", "closed"),
            ("reopen", "open"),
            ("archive", "archived"),
        ):
            res = self._empty_post(
                f"{CASES_URL}/{case['id']}/{action}",
                **self._headers(if_match=etag),
            )
            self.assertEqual(res.status_code, 200, f"{action}: {res.content}")
            self.assertEqual(res.json()["status"], expected_status)
            if expected_status == "closed":
                self.assertIsNotNone(res.json()["closed_at"])
            elif action == "reopen":
                self.assertIsNone(res.json()["closed_at"])
            etag = res["ETag"]

        # Archived case rejects edits
        blocked = self.client.patch(
            f"{CASES_URL}/{case['id']}",
            data={"title": "Should Fail"},
            content_type="application/json",
            **self._headers(if_match=etag),
        )
        self.assertEqual(blocked.status_code, 409)

    def test_case_parties_customer_link_and_pii_free_events(self):
        case = self._create_case().json()
        now = timezone.now()
        customer = Customer.objects.create(
            workspace_id=self.workspace_id,
            full_name="Omar Hassan",
            phone="+201001234567",
            email="omar@example.com",
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        added = self.client.post(
            f"{CASES_URL}/{case['id']}/parties",
            data={
                "party_role": "client",
                "display_name": "Secret Client Name",
                "customer_id": str(customer.pk),
                "contact_email": "secret-client@example.com",
                "contact_phone": "+201009998888",
            },
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(added.status_code, 201)
        party_id = added.json()["id"]

        listed = self.client.get(f"{CASES_URL}/{case['id']}/parties", **self._headers())
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["items"]), 1)

        patched = self.client.patch(
            f"{CASES_URL}/{case['id']}/parties/{party_id}",
            data={"party_role": "counsel"},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(patched.status_code, 200)
        self.assertEqual(patched.json()["party_role"], "counsel")

        removed = self.client.delete(
            f"{CASES_URL}/{case['id']}/parties/{party_id}",
            **self._headers(),
        )
        self.assertEqual(removed.status_code, 204)

        # Verify ZERO PII / title / summary / display_name / contact fields in audit & events.
        forbidden_strings = (
            "Acme Corp v. Globex",
            "Confidential commercial contract dispute",
            "Secret Client Name",
            "secret-client@example.com",
            "+201009998888",
        )
        for entry in WorkspaceAuditEntry.objects.filter(
            workspace_id=self.workspace_id, action__startswith="case"
        ):
            blob = str(entry.changed_fields)
            for s in forbidden_strings:
                self.assertNotIn(s, blob)
        for evt in Event.objects.filter(workspace_id=self.workspace_id, type__startswith="case"):
            blob = str(evt.data)
            for s in forbidden_strings:
                self.assertNotIn(s, blob)

    def test_cross_tenant_scope_isolation_entitlement_and_bearer(self):
        now = timezone.now()
        branch_a = Branch.objects.create(
            workspace_id=self.workspace_id,
            name="Branch A",
            code="BR-A",
            status="active",
            created_at=now,
            updated_at=now,
        )
        dept_a = Department.objects.create(
            workspace_id=self.workspace_id,
            branch=branch_a,
            name="Dept A",
            code="DEPT-A",
            status="active",
            created_at=now,
            updated_at=now,
        )
        branch_b = Branch.objects.create(
            workspace_id=self.workspace_id,
            name="Branch B",
            code="BR-B",
            status="active",
            created_at=now,
            updated_at=now,
        )
        case_a = self._create_case(
            {"branch_id": str(branch_a.pk), "department_id": str(dept_a.pk)}
        ).json()
        case_b = self._create_case({"branch_id": str(branch_b.pk)}).json()

        _, _, scoped_client = self._make_member(
            "receptionist", branch_id=branch_a.pk, department_id=dept_a.pk
        )
        self.assertEqual(
            scoped_client.get(
                f"{CASES_URL}/{case_a['id']}", **self._headers(client=scoped_client)
            ).status_code,
            200,
        )
        # Out-of-scope case concealed as 404
        self.assertEqual(
            scoped_client.get(
                f"{CASES_URL}/{case_b['id']}", **self._headers(client=scoped_client)
            ).status_code,
            404,
        )

        # Cross-tenant caller receives 404
        _, other_token, _ = make_account()
        other_ws = (
            service()
            .create(other_token, "Other Firm", "en", "other-firm", "local", str(uuid4()))
            .body["id"]
        )
        grant_legal(other_ws)
        other_client = Client(enforce_csrf_checks=True)
        other_client.cookies["modora_session"] = other_token
        self.assertEqual(
            other_client.get(
                f"{CASES_URL}/{case_a['id']}",
                **self._headers(client=other_client, workspace_id=other_ws),
            ).status_code,
            404,
        )

        # Bearer credential read-only scope allows GET, denies POST
        read_token = self._issue_credential(["legal_cases:read"])
        with patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True, 0),
        ):
            r_get = Client().get(
                CASES_URL,
                HTTP_AUTHORIZATION=f"Bearer {read_token}",
                secure=True,
            )
            self.assertEqual(r_get.status_code, 200)
            r_post = Client().post(
                CASES_URL,
                data={"title": "Denied", "case_type": "corporate"},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {read_token}",
                HTTP_IDEMPOTENCY_KEY=str(uuid4()),
                secure=True,
            )
            self.assertEqual(r_post.status_code, 403)

        # Entitlement disabled -> 403 entitlement_required
        WorkspaceEntitlement.objects.filter(
            workspace_id=self.workspace_id, module_code="legal"
        ).delete()
        denied = self.client.get(CASES_URL, **self._headers())
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "entitlement_required")

    def test_cases_list_o1_query_count(self):
        for i in range(6):
            self._create_case({"title": f"Case {i}"})
        headers = self._headers()
        with CaptureQueriesContext(connection) as ctx:
            res = self.client.get(f"{CASES_URL}?limit=20", **headers)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()["items"]), 6)
        # Constant small number of queries regardless of row count (session + scope + entitlement + list)
        self.assertLessEqual(len(ctx), 6)
