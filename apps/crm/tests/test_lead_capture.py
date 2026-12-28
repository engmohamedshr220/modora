from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

from django.db import DatabaseError, OperationalError
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.crm.application.ports import LeadAdmissionDecision
from apps.crm.models import Lead
from apps.integrations.application.credential_types import CredentialAdmission
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event, IdempotencyRecord
from apps.workspaces.application.audit import LEAD_CREATED, LEAD_UPDATED
from apps.workspaces.application.crm_assignees import list_crm_assignees, validate_crm_assignee
from apps.workspaces.application.entitlements import grant_crm
from apps.workspaces.application.permissions import ActorScope
from apps.workspaces.models import Branch, Department, Membership, WorkspaceAuditEntry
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
class LeadCaptureApiTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Clinic", "en", "lead-workspace", "local", str(uuid4()))
            .body["id"]
        )
        grant_crm(self.workspace_id)
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token
        self.rate_admission = patch(
            "apps.crm.infrastructure.rate_limits.LeadAdmission.admit",
            return_value=LeadAdmissionDecision(True),
        )
        self.rate_admission.start()
        self.addCleanup(self.rate_admission.stop)

    def _csrf(self):
        return self.client.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def _headers(self, *, key=None, if_match=None):
        headers = {
            "HTTP_MODORA_WORKSPACE": self.workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self._csrf(),
        }
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        if if_match is not None:
            headers["HTTP_IF_MATCH"] = if_match
        return headers

    def _create(self, data=None, *, key="lead-attempt-1"):
        return self.client.post(
            LEADS,
            data=data or {"full_name": "Nadia Ibrahim", "email": "nadia@example.com"},
            content_type="application/json",
            **self._headers(key=key),
        )

    def test_create_replay_detail_update_and_private_technical_records(self):
        payload = {
            "full_name": "Nadia Ibrahim",
            "email": "nadia@example.com",
            "notes": "private inquiry details",
        }
        created = self._create(payload)
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created["ETag"], '"v1"')
        self.assertEqual(created["Location"], f"/v1/leads/{created.json()['id']}")
        self.assertEqual(
            set(created.json()), {"id", "workspace_id", "version", "created_at", "updated_at"}
        )
        self.assertEqual(created["Cache-Control"], "no-store")
        self.assertIn("Authorization", created["Vary"])
        self.assertIn("Modora-Workspace", created["Vary"])

        replay = self._create(payload)
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay.json(), created.json())
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(Lead.objects.filter(workspace_id=self.workspace_id).count(), 1)
        self.assertEqual(Event.objects.filter(type=LEAD_CREATED).count(), 1)
        self.assertEqual(WorkspaceAuditEntry.objects.filter(action=LEAD_CREATED).count(), 1)
        conflict = self._create(
            {"full_name": "Different inquiry", "email": "different@example.com"}
        )
        self.assertEqual(conflict.status_code, 409)

        event = Event.objects.get(type=LEAD_CREATED)
        self.assertEqual(
            event.data,
            {"object": "lead", "id": created.json()["id"], "version": 1, "changed_fields": []},
        )
        audit = WorkspaceAuditEntry.objects.get(action=LEAD_CREATED)
        self.assertEqual(
            audit.changed_fields,
            {
                "lead_id": created.json()["id"],
                "actor_type": "member",
                "version": 1,
                "changed_fields": [],
            },
        )
        self.assertNotIn("nadia@example.com", str(event.data))
        self.assertNotIn("private inquiry details", str(audit.changed_fields))

        lead_id = created.json()["id"]
        detail = self.client.get(f"{LEADS}/{lead_id}", HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail["ETag"], '"v1"')
        self.assertEqual(detail.json()["notes"], "private inquiry details")

        no_if_match = self.client.patch(
            f"{LEADS}/{lead_id}",
            data={"source": "referral"},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(no_if_match.status_code, 428)
        stale = self.client.patch(
            f"{LEADS}/{lead_id}",
            data={"source": "referral"},
            content_type="application/json",
            **self._headers(if_match='"v2"'),
        )
        self.assertEqual(stale.status_code, 412)
        updated = self.client.patch(
            f"{LEADS}/{lead_id}",
            data={"source": "referral", "notes": None},
            content_type="application/json",
            **self._headers(if_match='"v1"'),
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(updated["ETag"], '"v2"')
        self.assertEqual(
            Event.objects.filter(type=LEAD_UPDATED).get().data["changed_fields"],
            ["notes", "source"],
        )
        no_op = self.client.patch(
            f"{LEADS}/{lead_id}",
            data={"source": "referral"},
            content_type="application/json",
            **self._headers(if_match='"v2"'),
        )
        self.assertEqual(no_op.status_code, 200)
        self.assertEqual(no_op["ETag"], '"v2"')
        self.assertEqual(Event.objects.filter(type=LEAD_UPDATED).count(), 1)
        self.assertEqual(WorkspaceAuditEntry.objects.filter(action=LEAD_UPDATED).count(), 1)

    def test_create_rolls_back_lead_event_audit_and_retry_receipt_on_event_failure(self):
        with patch(
            "apps.crm.application.leads.record_event",
            side_effect=DatabaseError("synthetic outbox failure"),
        ):
            response = self._create(key="lead-event-rollback")

        self.assertEqual(response.status_code, 503, response.content)
        self.assertEqual(Lead.objects.filter(workspace_id=self.workspace_id).count(), 0)
        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace_id, type=LEAD_CREATED).count(),
            0,
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action=LEAD_CREATED
            ).count(),
            0,
        )
        self.assertFalse(
            IdempotencyRecord.objects.filter(
                workspace_id=self.workspace_id, operation="crm.leads.create"
            ).exists()
        )

    def test_create_rolls_back_lead_event_audit_and_retry_receipt_on_audit_failure(self):
        class _LockTimeout(Exception):
            sqlstate = "55P03"

        audit_error = OperationalError("synthetic audit lock timeout")
        audit_error.__cause__ = _LockTimeout()
        with patch(
            "apps.workspaces.application.audit.WorkspaceAuditEntry.objects.create",
            side_effect=audit_error,
        ):
            response = self._create(key="lead-audit-rollback")

        self.assertEqual(response.status_code, 503, response.content)
        self.assertEqual(response["Retry-After"], "1")
        self.assertEqual(Lead.objects.filter(workspace_id=self.workspace_id).count(), 0)
        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace_id, type=LEAD_CREATED).count(),
            0,
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action=LEAD_CREATED
            ).count(),
            0,
        )
        self.assertFalse(
            IdempotencyRecord.objects.filter(
                workspace_id=self.workspace_id, operation="crm.leads.create"
            ).exists()
        )

    def test_entitlement_database_failure_maps_to_retryable_unavailable(self):
        with patch(
            "apps.workspaces.application.entitlements.WorkspaceEntitlement.objects.filter",
            side_effect=OperationalError("synthetic entitlement failure"),
        ):
            response = self.client.get(LEADS, HTTP_MODORA_WORKSPACE=self.workspace_id)

        self.assertEqual(response.status_code, 503, response.content)
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_create_replay_returns_visible_receipt_after_original_branch_archives(self):
        now = timezone.now()
        branch = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Archived branch"},
            code="archived-replay",
            created_at=now,
            updated_at=now,
        )
        payload = {
            "full_name": "Archived branch inquiry",
            "email": "archived-replay@example.invalid",
            "branch_id": str(branch.pk),
        }
        created = self._create(payload, key="lead-archived-replay")
        self.assertEqual(created.status_code, 201, created.content)

        branch.status = "archived"
        branch.save(update_fields=["status"])
        replay = self._create(payload, key="lead-archived-replay")

        self.assertEqual(replay.status_code, 201, replay.content)
        self.assertEqual(replay.json(), created.json())
        self.assertEqual(replay["Idempotent-Replayed"], "true")

    def test_create_retry_checks_current_authority_before_idempotency_conflict(self):
        created = self._create(
            {"full_name": "Original", "email": "original@example.com"},
            key="lead-revoked-retry",
        )
        self.assertEqual(created.status_code, 201, created.content)
        Membership.objects.filter(workspace_id=self.workspace_id, user=self.account).update(
            status="revoked"
        )

        retry = self._create(
            {"full_name": "Changed body", "email": "changed@example.com"},
            key="lead-revoked-retry",
        )
        self.assertEqual(retry.status_code, 404, retry.content)
        self.assertEqual(retry.json()["code"], "not_found")
        self.assertEqual(Event.objects.filter(type=LEAD_CREATED).count(), 1)

    def test_create_accepts_international_email_local_part(self):
        response = self._create(
            {
                "full_name": "International lead",
                "email": "δοκιμή@example.com",
            },
            key="lead-international-email",
        )

        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(
            Lead.objects.get(pk=response.json()["id"]).email,
            "δοκιμή@example.com",
        )

    def test_archived_assignee_scope_blocks_new_assignment_but_preserves_history(self):
        now = timezone.now()
        branch = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Archive test"},
            code="archive-assignee-test",
            created_at=now,
            updated_at=now,
        )
        department = Department.objects.create(
            workspace_id=self.workspace_id,
            branch=branch,
            name={"en": "Archive test department"},
            code="archive-assignee-test",
            created_at=now,
            updated_at=now,
        )
        branch_account, _, _ = make_account()
        branch_member = Membership.objects.create(
            workspace_id=self.workspace_id,
            user=branch_account,
            role="receptionist",
            status="active",
            branch=branch,
        )
        department_account, _, _ = make_account()
        department_member = Membership.objects.create(
            workspace_id=self.workspace_id,
            user=department_account,
            role="provider",
            status="active",
            branch=branch,
            department=department,
        )
        created = self._create(
            {
                "full_name": "Historical assignment",
                "email": "historical-assignment@example.invalid",
                "branch_id": str(branch.pk),
                "department_id": str(department.pk),
                "assignee_membership_id": str(branch_member.pk),
            },
            key="lead-archived-assignee",
        )
        self.assertEqual(created.status_code, 201, created.content)
        lead_id = created.json()["id"]

        department.status = "archived"
        department.save(update_fields=["status"])
        visible_assignees = self.client.get(
            "/v1/lead_assignees?visible=1&limit=100",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(visible_assignees.status_code, 200, visible_assignees.content)
        visible_ids = {option["id"] for option in visible_assignees.json()["results"]}
        self.assertIn(str(branch_member.pk), visible_ids)
        self.assertNotIn(str(department_member.pk), visible_ids)
        ordinary_edit = self.client.patch(
            f"{LEADS}/{lead_id}",
            data={"full_name": "Historical assignment remains"},
            content_type="application/json",
            **self._headers(if_match='"v1"'),
        )
        self.assertEqual(ordinary_edit.status_code, 200, ordinary_edit.content)
        self.assertEqual(ordinary_edit.json()["assignee_membership_id"], str(branch_member.pk))

        invalid_assignment = self.client.patch(
            f"{LEADS}/{lead_id}",
            data={"assignee_membership_id": str(department_member.pk)},
            content_type="application/json",
            **self._headers(if_match='"v2"'),
        )
        self.assertEqual(invalid_assignment.status_code, 400)

    def test_entitlement_is_disabled_until_granted_and_read_only_role_cannot_write(self):
        from apps.workspaces.application.entitlements import grant_crm
        from apps.workspaces.models import WorkspaceEntitlement

        WorkspaceEntitlement.objects.filter(
            workspace_id=self.workspace_id, module_code="crm"
        ).delete()
        denied = self.client.get(LEADS, HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "entitlement_required")
        grant_crm(self.workspace_id)

        provider, provider_token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace_id,
            user=provider,
            role="provider",
            status="active",
        )
        self.client.cookies["modora_session"] = provider_token
        listed = self.client.get(LEADS, HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(listed.status_code, 200)
        blocked = self._create({"full_name": "Read only", "email": "readonly@example.com"})
        self.assertEqual(blocked.status_code, 403)

    def test_bearer_scope_and_session_transport_share_the_service(self):
        with patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True),
        ):
            reader = credential_management().issue_credential(
                self.token,
                self.workspace_id,
                "127.0.0.1",
                label="CRM reader",
                scopes=["crm:read"],
                key="crm-reader-key",
                request_id=str(uuid4()),
            )
            writer = credential_management().issue_credential(
                self.token,
                self.workspace_id,
                "127.0.0.1",
                label="CRM writer",
                scopes=["crm:read", "crm:write"],
                key="crm-writer-key",
                request_id=str(uuid4()),
            )
        bearer = Client()
        with patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True),
        ):
            denied = bearer.post(
                LEADS,
                data={"full_name": "Forbidden", "email": "forbidden@example.com"},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {reader.secret}",
                secure=True,
            )
            self.assertEqual(denied.status_code, 403)
            created = bearer.post(
                LEADS,
                data={"full_name": "Bearer inquiry", "email": "bearer@example.com"},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {writer.secret}",
                HTTP_IDEMPOTENCY_KEY="bearer-lead-key",
                secure=True,
            )
            self.assertEqual(created.status_code, 201, created.content)
            replay = bearer.post(
                LEADS,
                data={"full_name": "Bearer inquiry", "email": "bearer@example.com"},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {writer.secret}",
                HTTP_IDEMPOTENCY_KEY="bearer-lead-key",
                secure=True,
            )
            self.assertEqual(replay.status_code, 201, replay.content)
            self.assertEqual(replay["Idempotent-Replayed"], "true")
            detail = bearer.get(
                replay["Location"],
                HTTP_AUTHORIZATION=f"Bearer {writer.secret}",
                secure=True,
            )
            self.assertEqual(detail.status_code, 200, detail.content)
            self.assertEqual(detail.json()["id"], replay.json()["id"])
            self.assertEqual(detail["Cache-Control"], "no-store")
        self.assertEqual(Event.objects.filter(type=LEAD_CREATED).get().actor_type, "api_credential")
        self.assertEqual(
            UUID(str(WorkspaceAuditEntry.objects.get(action=LEAD_CREATED).actor_membership_id)),
            writer.metadata.id,
        )

    def test_cross_tenant_and_branch_scope_are_concealed(self):
        created = self._create()
        lead_id = created.json()["id"]
        _, other_token, _ = make_account()
        other_workspace_id = (
            service()
            .create(other_token, "Other clinic", "en", "other-workspace", "local", str(uuid4()))
            .body["id"]
        )
        self.client.cookies["modora_session"] = other_token
        cross_tenant = self.client.get(
            f"{LEADS}/{lead_id}", HTTP_MODORA_WORKSPACE=self.workspace_id
        )
        self.assertEqual(cross_tenant.status_code, 404)
        self.assertEqual(cross_tenant.json()["code"], "not_found")

        self.client.cookies["modora_session"] = self.token
        branch_a = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "A"},
            code="branch-a",
            created_at=timezone.now(),
            updated_at=timezone.now(),
        )
        branch_b = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "B"},
            code="branch-b",
            created_at=timezone.now(),
            updated_at=timezone.now(),
        )
        scoped = self._create(
            {
                "full_name": "Branch lead",
                "email": "branch@example.com",
                "branch_id": str(branch_a.pk),
            },
            key="branch-lead",
        )
        reader, reader_token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace_id,
            user=reader,
            role="provider",
            status="active",
            branch=branch_b,
        )
        self.client.cookies["modora_session"] = reader_token
        hidden = self.client.get(
            f"{LEADS}/{scoped.json()['id']}", HTTP_MODORA_WORKSPACE=self.workspace_id
        )
        self.assertEqual(hidden.status_code, 404)
        hidden_patch = self.client.patch(
            f"{LEADS}/{scoped.json()['id']}",
            data={"source": "referral"},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(hidden_patch.status_code, 404)
        listing = self.client.get(LEADS, HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["results"], [])
        self.assertNotEqual(other_workspace_id, self.workspace_id)

    def test_validation_and_cursor_filter_binding(self):
        invalid = self._create({"full_name": "Missing contact"})
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.json()["errors"][0]["field"], "email")

        deeply_nested = b"[" * 1100 + b"0" + b"]" * 1100
        malformed = self.client.post(
            LEADS,
            data=deeply_nested,
            content_type="application/json",
            **self._headers(key="deeply-nested-json"),
        )
        self.assertEqual(malformed.status_code, 400, malformed.content)
        self.assertEqual(malformed.json()["code"], "validation_error")

        invalid_json_values = (
            b'{"full_name":"\\ud800","email":"surrogate@example.com"}',
            b'{"\\ud800":"value","full_name":"Lead","email":"key@example.com"}',
            b'{"full_name":"Lead","email":"constant@example.com","notes":NaN}',
        )
        for index, raw_body in enumerate(invalid_json_values):
            with self.subTest(index=index):
                response = self.client.post(
                    LEADS,
                    data=raw_body,
                    content_type="application/json",
                    **self._headers(key=f"invalid-json-value-{index}"),
                )
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(response.json()["code"], "validation_error")

        now = timezone.now()
        for index in range(26):
            Lead.objects.create(
                workspace_id=self.workspace_id,
                full_name=f"Lead {index}",
                email=f"lead-{index}@example.com",
                source="manual",
                version=1,
                created_at=now,
                updated_at=now,
            )
        first = self.client.get(
            f"{LEADS}?limit=10&source=manual", HTTP_MODORA_WORKSPACE=self.workspace_id
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(len(first.json()["results"]), 10)
        self.assertIsNotNone(first.json()["next"])
        self.assertIsNone(first.json()["previous"])
        next_query = first.json()["next"].split("?", 1)[1]
        second = self.client.get(f"{LEADS}?{next_query}", HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(len(second.json()["results"]), 10)
        self.assertIsNone(second.json()["previous"])
        ids = [row["id"] for row in first.json()["results"]]
        page = second.json()
        ids.extend(row["id"] for row in page["results"])
        while page["next"]:
            next_query = page["next"].split("?", 1)[1]
            response = self.client.get(
                f"{LEADS}?{next_query}", HTTP_MODORA_WORKSPACE=self.workspace_id
            )
            self.assertEqual(response.status_code, 200, response.content)
            page = response.json()
            ids.extend(row["id"] for row in page["results"])
        self.assertEqual(len(ids), 26)
        self.assertEqual(len(set(ids)), 26)
        cursor = parse_qs(urlsplit(first.json()["next"]).query)["cursor"][0]
        mismatched = self.client.get(
            f"{LEADS}?limit=10&cursor={cursor}&source=referral",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(mismatched.status_code, 400)

    def test_assignee_picker_assignment_revocation_fallback_and_clear(self):
        now = timezone.now()
        branch = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "North"},
            code="north",
            created_at=now,
            updated_at=now,
        )
        department = Department.objects.create(
            workspace_id=self.workspace_id,
            branch=branch,
            name={"en": "Sales"},
            code="sales",
            created_at=now,
            updated_at=now,
        )
        branch_account, _, _ = make_account()
        branch_member = Membership.objects.create(
            workspace_id=self.workspace_id,
            user=branch_account,
            role="receptionist",
            status="active",
            branch=branch,
        )
        department_account, _, _ = make_account()
        department_member = Membership.objects.create(
            workspace_id=self.workspace_id,
            user=department_account,
            role="provider",
            status="active",
            branch=branch,
            department=department,
        )
        foreign_scope_branch = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "South"},
            code="south",
            created_at=now,
            updated_at=now,
        )
        foreign_scope_department = Department.objects.create(
            workspace_id=self.workspace_id,
            branch=foreign_scope_branch,
            name={"en": "Operations"},
            code="operations",
            created_at=now,
            updated_at=now,
        )
        mismatched_account, _, _ = make_account()
        mismatched_member = Membership.objects.create(
            workspace_id=self.workspace_id,
            user=mismatched_account,
            role="provider",
            status="active",
            branch=branch,
            department=foreign_scope_department,
        )

        picker = self.client.get(
            f"/v1/lead_assignees?branch_id={branch.pk}&department_id={department.pk}",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(picker.status_code, 200, picker.content)
        options = {option["id"]: option["label"] for option in picker.json()["results"]}
        self.assertIn(str(branch_member.pk), options)
        self.assertIn(str(department_member.pk), options)
        self.assertNotIn(str(mismatched_member.pk), options)
        self.assertEqual(options[str(branch_member.pk)], branch_account.email)
        self.assertNotIn("user_id", picker.content.decode())

        all_visible = self.client.get(
            "/v1/lead_assignees?visible=1&limit=100",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(all_visible.status_code, 200, all_visible.content)
        visible_ids = {option["id"] for option in all_visible.json()["results"]}
        self.assertIn(str(branch_member.pk), visible_ids)
        self.assertIn(str(department_member.pk), visible_ids)
        self.assertNotIn(str(mismatched_member.pk), visible_ids)

        malformed_cursor = self.client.get(
            "/v1/lead_assignees?branch_id=" + str(branch.pk) + "&cursor=",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(malformed_cursor.status_code, 400)

        department_writer_scope = ActorScope(
            uuid4(), "receptionist", branch.pk, department.pk, False
        )
        department_options, _, previous = list_crm_assignees(
            self.workspace_id,
            actor_scope=department_writer_scope,
            branch_id=branch.pk,
            department_id=department.pk,
            limit=25,
        )
        self.assertIsNone(previous)
        self.assertIn(str(branch_member.pk), {option["id"] for option in department_options})
        self.assertTrue(
            validate_crm_assignee(
                self.workspace_id,
                branch_member.pk,
                actor_scope=department_writer_scope,
                branch_id=branch.pk,
                department_id=department.pk,
            )
        )

        created = self._create(
            {
                "full_name": "Assigned inquiry",
                "email": "assigned@example.com",
                "branch_id": str(branch.pk),
                "department_id": str(department.pk),
                "assignee_membership_id": str(branch_member.pk),
            },
            key="assigned-lead-key",
        )
        self.assertEqual(created.status_code, 201, created.content)
        detail = self.client.get(
            f"{LEADS}/{created.json()['id']}", HTTP_MODORA_WORKSPACE=self.workspace_id
        )
        self.assertEqual(detail.json()["assignee_membership_id"], str(branch_member.pk))

        Membership.objects.filter(pk=branch_member.pk).update(status="revoked")
        Membership.objects.filter(pk=department_member.pk).update(status="revoked")
        unchanged_assignment = self.client.patch(
            f"{LEADS}/{created.json()['id']}",
            data={"notes": "follow up"},
            content_type="application/json",
            **self._headers(if_match='"v1"'),
        )
        self.assertEqual(unchanged_assignment.status_code, 200, unchanged_assignment.content)
        self.assertEqual(
            unchanged_assignment.json()["assignee_membership_id"], str(branch_member.pk)
        )
        invalid_reassignment = self.client.patch(
            f"{LEADS}/{created.json()['id']}",
            data={"assignee_membership_id": str(department_member.pk)},
            content_type="application/json",
            **self._headers(if_match='"v2"'),
        )
        self.assertEqual(invalid_reassignment.status_code, 400)
        cleared = self.client.patch(
            f"{LEADS}/{created.json()['id']}",
            data={"assignee_membership_id": None},
            content_type="application/json",
            **self._headers(if_match='"v2"'),
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertIsNone(cleared.json()["assignee_membership_id"])

        branch.status = "archived"
        branch.save(update_fields=["status"])
        invalid_target = self.client.get(
            f"/v1/lead_assignees?branch_id={branch.pk}",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
        )
        self.assertEqual(invalid_target.status_code, 400)
