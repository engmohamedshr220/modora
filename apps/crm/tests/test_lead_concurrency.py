from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import close_old_connections, connections
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.crm.application.ports import LeadAdmissionDecision
from apps.crm.models import Lead
from apps.integrations.models import Event
from apps.workspaces.application.entitlements import grant_crm
from apps.workspaces.application.ports import Admission
from apps.workspaces.application.staff import membership_etag
from apps.workspaces.models import Membership, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
LEADS = "/v1/leads"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class LeadCreateConcurrencyTests(TransactionTestCase):
    def setUp(self):
        _, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Clinic", "en", "lead-concurrency-workspace", "local", str(uuid4()))
            .body["id"]
        )
        grant_crm(self.workspace_id)
        admission = patch(
            "apps.crm.infrastructure.rate_limits.LeadAdmission.admit",
            return_value=LeadAdmissionDecision(True),
        )
        admission.start()
        self.addCleanup(admission.stop)

    def _submit(self, index):
        connections.close_all()
        try:
            browser = Client(enforce_csrf_checks=True)
            browser.cookies["modora_session"] = self.token
            csrf = browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            response = browser.post(
                LEADS,
                data={
                    "full_name": f"Race {index}",
                    "email": "race@example.com",
                },
                content_type="application/json",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=csrf,
                HTTP_IDEMPOTENCY_KEY="crm-same-attempt",
            )
            return response.status_code, response.json()
        finally:
            connections.close_all()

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

    def _patch(self, source):
        browser = Client(enforce_csrf_checks=True)
        browser.cookies["modora_session"] = self.token
        csrf = browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        return browser.patch(
            f"{LEADS}/{self.lead_id}",
            data={"source": source},
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_IF_MATCH='"v1"',
        )

    def test_same_key_concurrent_creates_commit_one_lead_and_one_event(self):
        # The request body is held constant; use separate clients and database connections.
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self._submit(1), range(2)))

        self.assertEqual([status for status, _ in responses], [201, 201])
        self.assertEqual(responses[0][1], responses[1][1])
        self.assertEqual(Lead.objects.filter(workspace_id=self.workspace_id).count(), 1)
        self.assertEqual(Event.objects.filter(type="lead.created").count(), 1)
        self.assertEqual(WorkspaceAuditEntry.objects.filter(action="lead.created").count(), 1)

    def test_competing_patches_with_one_revision_commit_only_one_update(self):
        self.lead = Lead.objects.create(
            workspace_id=self.workspace_id,
            full_name="Concurrent lead",
            email="concurrent@example.com",
            source="manual",
            version=1,
            created_at=timezone.now(),
            updated_at=timezone.now(),
        )
        self.lead_id = self.lead.pk
        first, second = self._run_concurrent(
            lambda: self._patch("referral"), lambda: self._patch("website")
        )
        self.assertEqual(sorted((first.status_code, second.status_code)), [200, 412])
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.version, 2)
        self.assertEqual(Event.objects.filter(type="lead.updated").count(), 1)
        self.assertEqual(WorkspaceAuditEntry.objects.filter(action="lead.updated").count(), 1)

    def test_assignment_and_membership_revocation_serialize_on_workspace_lock(self):
        assignee_account, _, _ = make_account()
        creator_account, creator_token, _ = make_account()
        assignee = Membership.objects.create(
            workspace_id=self.workspace_id,
            user=assignee_account,
            role="provider",
            status="active",
        )
        Membership.objects.create(
            workspace_id=self.workspace_id,
            user=creator_account,
            role="receptionist",
            status="active",
        )
        assignee_etag = membership_etag(assignee.pk, assignee.updated_at)

        def create_assigned_lead():
            browser = Client(enforce_csrf_checks=True)
            browser.cookies["modora_session"] = creator_token
            csrf = browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            return browser.post(
                LEADS,
                data={
                    "full_name": "Assignment race",
                    "email": "assignment-race@example.com",
                    "assignee_membership_id": str(assignee.pk),
                },
                content_type="application/json",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=csrf,
                HTTP_IDEMPOTENCY_KEY="crm-assignee-race",
            )

        def revoke_assignee():
            browser = Client(enforce_csrf_checks=True)
            browser.cookies["modora_session"] = self.token
            csrf = browser.get("/v1/identity/sessions/csrf").json()["csrf_token"]
            return browser.post(
                f"/v1/memberships/{assignee.pk}/revoke",
                data="{}",
                content_type="application/json",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
                HTTP_ORIGIN=ORIGIN,
                HTTP_X_CSRFTOKEN=csrf,
                HTTP_IDEMPOTENCY_KEY="crm-assignee-revoke-race",
                HTTP_IF_MATCH=assignee_etag,
            )

        with patch(
            "apps.workspaces.infrastructure.rate_limits.StaffAdmission.admit",
            return_value=Admission(True),
        ):
            created, revoked = self._run_concurrent(create_assigned_lead, revoke_assignee)

        self.assertEqual(revoked.status_code, 200, revoked.content)
        self.assertEqual(Membership.objects.get(pk=assignee.pk).status, "revoked")
        if created.status_code == 201:
            lead = Lead.objects.get(pk=created.json()["id"])
            self.assertEqual(lead.assignee_membership_id, assignee.pk)
        else:
            self.assertEqual(created.status_code, 400, created.content)
            self.assertFalse(
                Lead.objects.filter(
                    workspace_id=self.workspace_id,
                    email="assignment-race@example.com",
                ).exists()
            )
