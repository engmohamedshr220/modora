from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from django.core.cache import cache
from django.db import IntegrityError, connection, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.catalog.models import DepartmentProviderAssignment, Provider
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.domain.entitlements import SERVICE_CATALOG
from apps.workspaces.models import (
    Branch,
    Department,
    Membership,
    WorkspaceAuditEntry,
    WorkspaceEntitlement,
)
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
PROVIDERS_URL = "/v1/providers"
ASSIGNMENTS_URL = "/v1/provider_assignments"
DEPT_ASSIGNMENTS_URL = "/v1/department_provider_assignments"
FORBIDDEN_PII_KEYS = {"display_name", "name", "description", "email", "phone", "token"}


def _grant_catalog(workspace_id):
    WorkspaceEntitlement.objects.update_or_create(
        workspace_id=workspace_id,
        module_code=SERVICE_CATALOG,
        defaults={"is_enabled": True, "unit_limit": 50},
    )


def _create_branch(workspace_id, code, name_en):
    now = timezone.now()
    return Branch.objects.create(
        workspace_id=workspace_id,
        code=code,
        name={"en": name_en, "ar": name_en},
        status="active",
        version=1,
        created_at=now,
        updated_at=now,
    )


def _create_department(workspace_id, branch, code, name_en, *, status="active"):
    now = timezone.now()
    return Department.objects.create(
        workspace_id=workspace_id,
        branch=branch,
        code=code,
        name={"en": name_en, "ar": name_en},
        status=status,
        version=1,
        created_at=now,
        updated_at=now,
    )


def _add_staff(workspace_id, role, *, branch=None, department=None):
    account, token, _ = make_account()
    Membership.objects.create(
        workspace_id=workspace_id,
        user=account,
        role=role,
        status="active",
        branch=branch,
        department=department,
    )
    return account, token


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class DepartmentProviderAssignmentApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service().create(self.token, "MedCenter", "en", "key", "local", str(uuid4())).body["id"]
        )
        _grant_catalog(self.workspace_id)
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token
        self.branch_cairo = _create_branch(self.workspace_id, "cairo", "Cairo")
        self.branch_alex = _create_branch(self.workspace_id, "alex", "Alex")
        self.dept_cardio = _create_department(
            self.workspace_id, self.branch_cairo, "cardio", "Cardiology"
        )
        self.dept_internal = _create_department(
            self.workspace_id, self.branch_cairo, "internal", "Internal Med"
        )
        self.dept_peds = _create_department(
            self.workspace_id, self.branch_cairo, "peds", "Pediatrics"
        )
        self.dept_alex_dental = _create_department(
            self.workspace_id, self.branch_alex, "dental", "Dental"
        )

    def _csrf(self, client=None):
        target = client or self.client
        return target.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def _headers(
        self, *, client=None, token=None, workspace_id=None, if_match=None, idempotency_key=None
    ):
        target = client or self.client
        if token is not None:
            target.cookies["modora_session"] = token
        headers = {
            "HTTP_MODORA_WORKSPACE": workspace_id or self.workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self._csrf(target),
        }
        if if_match is not None:
            headers["HTTP_IF_MATCH"] = if_match
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        return headers

    def _create_provider(self, name_en, *, is_active=True):
        resp = self.client.post(
            PROVIDERS_URL,
            data={"display_name": {"en": name_en}, "is_active": is_active},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()["id"]

    def _create_location(self, name_en, *, branch=None, department=None):
        payload = {"name": {"en": name_en}, "kind": "physical", "time_zone": "Africa/Cairo"}
        if branch is not None:
            payload["branch_id"] = str(branch.pk)
        if department is not None:
            payload["department_id"] = str(department.pk)
        resp = self.client.post(
            "/v1/locations",
            data=payload,
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()["id"]

    def _create_service(self, name_en="Consult"):
        resp = self.client.post(
            "/v1/services",
            data={"name": {"en": name_en}, "duration_minutes": 30, "currency": "EGP"},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()["id"]

    def test_department_assignment_crud_primary_switch_idempotency_and_audit(self):
        prov_id = self._create_provider("Dr. Salma")
        payload_cardio = {
            "provider_id": prov_id,
            "branch_id": str(self.branch_cairo.pk),
            "department_id": str(self.dept_cardio.pk),
            "is_primary": True,
        }

        # Create primary assignment with Idempotency-Key
        created = self.client.post(
            DEPT_ASSIGNMENTS_URL,
            data=payload_cardio,
            content_type="application/json",
            **self._headers(idempotency_key="da-key-1"),
        )
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created["ETag"], '"v1"')
        self.assertEqual(created["Cache-Control"], "no-store")
        self.assertIn("Authorization", created["Vary"])
        self.assertIn("Modora-Workspace", created["Vary"])
        cardio_id = created.json()["id"]
        self.assertTrue(created.json()["is_primary"])

        # Replay returns 201 + Idempotent-Replayed: true with zero duplicate events/audit
        replayed = self.client.post(
            DEPT_ASSIGNMENTS_URL,
            data=payload_cardio,
            content_type="application/json",
            **self._headers(idempotency_key="da-key-1"),
        )
        self.assertEqual(replayed.status_code, 201, replayed.content)
        self.assertEqual(replayed["Idempotent-Replayed"], "true")
        self.assertEqual(replayed.json()["id"], cardio_id)
        self.assertEqual(Event.objects.filter(type="assignment.changed").count(), 1)
        self.assertEqual(WorkspaceAuditEntry.objects.filter(action="assignment.changed").count(), 1)

        # Idempotency key reused with different payload -> 409 idempotency_key_reused
        reused = self.client.post(
            DEPT_ASSIGNMENTS_URL,
            data={**payload_cardio, "is_primary": False},
            content_type="application/json",
            **self._headers(idempotency_key="da-key-1"),
        )
        self.assertEqual(reused.status_code, 409)
        self.assertEqual(reused.json()["code"], "idempotency_key_reused")

        # Duplicate (provider, department) without key -> 409 conflict
        dup = self.client.post(
            DEPT_ASSIGNMENTS_URL,
            data={**payload_cardio, "is_primary": False},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(dup.status_code, 409)

        # Secondary assignment
        sec = self.client.post(
            DEPT_ASSIGNMENTS_URL,
            data={
                "provider_id": prov_id,
                "branch_id": str(self.branch_cairo.pk),
                "department_id": str(self.dept_internal.pk),
                "is_primary": False,
            },
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(sec.status_code, 201, sec.content)
        internal_id = sec.json()["id"]

        # Missing If-Match -> 428
        self.assertEqual(
            self.client.patch(
                f"{DEPT_ASSIGNMENTS_URL}/{internal_id}",
                data={"is_primary": True},
                content_type="application/json",
                **self._headers(),
            ).status_code,
            428,
        )
        # Malformed or * If-Match -> 400
        self.assertEqual(
            self.client.patch(
                f"{DEPT_ASSIGNMENTS_URL}/{internal_id}",
                data={"is_primary": True},
                content_type="application/json",
                **self._headers(if_match="*"),
            ).status_code,
            400,
        )
        # Stale If-Match -> 412
        self.assertEqual(
            self.client.patch(
                f"{DEPT_ASSIGNMENTS_URL}/{internal_id}",
                data={"is_primary": True},
                content_type="application/json",
                **self._headers(if_match='"v9"'),
            ).status_code,
            412,
        )

        # No-op PATCH -> 200, unchanged version, 0 new events/audit
        event_count_before = Event.objects.filter(type="assignment.changed").count()
        audit_count_before = WorkspaceAuditEntry.objects.filter(action="assignment.changed").count()
        noop = self.client.patch(
            f"{DEPT_ASSIGNMENTS_URL}/{internal_id}",
            data={"is_primary": False},
            content_type="application/json",
            **self._headers(if_match='"v1"'),
        )
        self.assertEqual(noop.status_code, 200)
        self.assertEqual(noop["ETag"], '"v1"')
        self.assertEqual(
            Event.objects.filter(type="assignment.changed").count(), event_count_before
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(action="assignment.changed").count(),
            audit_count_before,
        )

        # Promote internal to primary -> atomically demotes cardio
        promoted = self.client.patch(
            f"{DEPT_ASSIGNMENTS_URL}/{internal_id}",
            data={"is_primary": True},
            content_type="application/json",
            **self._headers(if_match='"v1"'),
        )
        self.assertEqual(promoted.status_code, 200, promoted.content)
        self.assertEqual(promoted["ETag"], '"v2"')
        self.assertTrue(promoted.json()["is_primary"])
        cardio_row = DepartmentProviderAssignment.objects.get(pk=cardio_id)
        self.assertFalse(cardio_row.is_primary)
        self.assertEqual(cardio_row.version, 2)

        # Demote the only primary -> succeeds cleanly
        demoted = self.client.patch(
            f"{DEPT_ASSIGNMENTS_URL}/{internal_id}",
            data={"is_primary": False},
            content_type="application/json",
            **self._headers(if_match='"v2"'),
        )
        self.assertEqual(demoted.status_code, 200)
        self.assertFalse(demoted.json()["is_primary"])
        self.assertEqual(
            DepartmentProviderAssignment.objects.filter(
                workspace_id=self.workspace_id, provider_id=prov_id, is_primary=True
            ).count(),
            0,
        )

        # DELETE with non-empty body -> 400
        self.assertEqual(
            self.client.delete(
                f"{DEPT_ASSIGNMENTS_URL}/{cardio_id}",
                data='{"x":1}',
                content_type="application/json",
                **self._headers(),
            ).status_code,
            400,
        )
        # DELETE -> 204
        deleted = self.client.delete(
            f"{DEPT_ASSIGNMENTS_URL}/{cardio_id}",
            **self._headers(),
        )
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(deleted.content, b"")
        # Repeat DELETE -> 404
        self.assertEqual(
            self.client.delete(
                f"{DEPT_ASSIGNMENTS_URL}/{cardio_id}", **self._headers()
            ).status_code,
            404,
        )

        # Verify PII-free events & audit entries
        events = list(Event.objects.filter(type="assignment.changed").order_by("occurred_at"))
        self.assertEqual(
            [e.data["action"] for e in events],
            ["assigned", "assigned", "updated", "updated", "unassigned"],
        )
        for ev in events:
            self.assertFalse(FORBIDDEN_PII_KEYS & set(ev.data.keys()))
        audits = list(WorkspaceAuditEntry.objects.filter(action="assignment.changed"))
        self.assertEqual(len(audits), 5)
        for audit in audits:
            self.assertFalse(FORBIDDEN_PII_KEYS & set(audit.changed_fields.keys()))

    def test_validation_inactive_archived_cross_tenant_and_bearer_scopes(self):
        active_prov = self._create_provider("Dr. Active", is_active=True)
        inactive_prov = self._create_provider("Dr. Inactive", is_active=False)
        archived_dept = _create_department(
            self.workspace_id, self.branch_cairo, "old", "Old Dept", status="archived"
        )

        # Other workspace setup
        _, other_token, _ = make_account()
        other_ws = (
            service().create(other_token, "Other", "en", "key", "local", str(uuid4())).body["id"]
        )
        _grant_catalog(other_ws)
        other_branch = _create_branch(other_ws, "other", "Other Branch")
        other_dept = _create_department(other_ws, other_branch, "odept", "Other Dept")
        other_client = Client(enforce_csrf_checks=True)
        other_client.cookies["modora_session"] = other_token
        other_prov = other_client.post(
            PROVIDERS_URL,
            data={"display_name": {"en": "Dr. Other"}},
            content_type="application/json",
            **self._headers(client=other_client, token=other_token, workspace_id=other_ws),
        ).json()["id"]

        # Inactive provider -> 409
        self.assertEqual(
            self.client.post(
                DEPT_ASSIGNMENTS_URL,
                data={
                    "provider_id": inactive_prov,
                    "branch_id": str(self.branch_cairo.pk),
                    "department_id": str(self.dept_cardio.pk),
                },
                content_type="application/json",
                **self._headers(),
            ).status_code,
            409,
        )
        # Archived department -> 400 validation_error
        self.assertEqual(
            self.client.post(
                DEPT_ASSIGNMENTS_URL,
                data={
                    "provider_id": active_prov,
                    "branch_id": str(self.branch_cairo.pk),
                    "department_id": str(archived_dept.pk),
                },
                content_type="application/json",
                **self._headers(),
            ).status_code,
            400,
        )
        # Mismatched branch/department pair -> 400 validation_error
        self.assertEqual(
            self.client.post(
                DEPT_ASSIGNMENTS_URL,
                data={
                    "provider_id": active_prov,
                    "branch_id": str(self.branch_cairo.pk),
                    "department_id": str(self.dept_alex_dental.pk),
                },
                content_type="application/json",
                **self._headers(),
            ).status_code,
            400,
        )
        # Cross-tenant branch/department -> 400 validation_error
        self.assertEqual(
            self.client.post(
                DEPT_ASSIGNMENTS_URL,
                data={
                    "provider_id": active_prov,
                    "branch_id": str(other_branch.pk),
                    "department_id": str(other_dept.pk),
                },
                content_type="application/json",
                **self._headers(),
            ).status_code,
            400,
        )
        # Cross-tenant provider -> 404 not_found
        self.assertEqual(
            self.client.post(
                DEPT_ASSIGNMENTS_URL,
                data={
                    "provider_id": other_prov,
                    "branch_id": str(self.branch_cairo.pk),
                    "department_id": str(self.dept_cardio.pk),
                },
                content_type="application/json",
                **self._headers(),
            ).status_code,
            404,
        )
        # Zero events/audit emitted on failed attempts
        self.assertEqual(Event.objects.filter(type="assignment.changed").count(), 0)
        self.assertEqual(WorkspaceAuditEntry.objects.filter(action="assignment.changed").count(), 0)

        # Bearer credentials
        read_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="Reader",
            scopes=["catalog:read"],
            key="da-read-1",
            request_id=str(uuid4()),
        )
        write_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="Writer",
            scopes=["catalog:read", "catalog:write"],
            key="da-write-1",
            request_id=str(uuid4()),
        )
        bearer = Client()
        # Missing catalog:write -> 403 permission_denied
        self.assertEqual(
            bearer.post(
                DEPT_ASSIGNMENTS_URL,
                data={
                    "provider_id": active_prov,
                    "branch_id": str(self.branch_cairo.pk),
                    "department_id": str(self.dept_cardio.pk),
                    "is_primary": True,
                },
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {read_cred.secret}",
                secure=True,
            ).status_code,
            403,
        )
        # Write credential succeeds end-to-end
        bc = bearer.post(
            DEPT_ASSIGNMENTS_URL,
            data={
                "provider_id": active_prov,
                "branch_id": str(self.branch_cairo.pk),
                "department_id": str(self.dept_cardio.pk),
                "is_primary": True,
            },
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            HTTP_IDEMPOTENCY_KEY="bearer-da-1",
            secure=True,
        )
        self.assertEqual(bc.status_code, 201, bc.content)
        da_id = bc.json()["id"]
        # Read credential lists it
        bl = bearer.get(
            f"{DEPT_ASSIGNMENTS_URL}?is_primary=true&department_id={self.dept_cardio.pk}",
            HTTP_AUTHORIZATION=f"Bearer {read_cred.secret}",
            secure=True,
        )
        self.assertEqual(bl.status_code, 200)
        self.assertEqual(len(bl.json()["results"]), 1)
        # Cross-tenant delete -> 404
        self.assertEqual(
            other_client.delete(
                f"{DEPT_ASSIGNMENTS_URL}/{da_id}",
                **self._headers(client=other_client, token=other_token, workspace_id=other_ws),
            ).status_code,
            404,
        )
        # Writer deletes cleanly
        self.assertEqual(
            bearer.delete(
                f"{DEPT_ASSIGNMENTS_URL}/{da_id}",
                HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
                secure=True,
            ).status_code,
            204,
        )

    def test_fail_closed_actor_scope_across_provider_endpoints(self):
        dr_salma = self._create_provider("Dr. Salma")
        dr_omar = self._create_provider("Dr. Omar")
        dr_alex = self._create_provider("Dr. Alex")

        # Assign Salma -> Cairo/Cardio, Omar -> Cairo/Peds, Alex -> Alex/Dental
        for prov_id, branch, dept in (
            (dr_salma, self.branch_cairo, self.dept_cardio),
            (dr_omar, self.branch_cairo, self.dept_peds),
            (dr_alex, self.branch_alex, self.dept_alex_dental),
        ):
            r = self.client.post(
                DEPT_ASSIGNMENTS_URL,
                data={
                    "provider_id": prov_id,
                    "branch_id": str(branch.pk),
                    "department_id": str(dept.pk),
                    "is_primary": True,
                },
                content_type="application/json",
                **self._headers(),
            )
            self.assertEqual(r.status_code, 201)
            if prov_id == dr_salma:
                salma_da_id = r.json()["id"]

        # Location-based ProviderAssignment for Omar in Peds and Salma in Cardio
        svc_id = self._create_service()
        loc_cardio = self._create_location(
            "Cardio Room", branch=self.branch_cairo, department=self.dept_cardio
        )
        loc_peds = self._create_location(
            "Peds Room", branch=self.branch_cairo, department=self.dept_peds
        )
        self.client.post(
            ASSIGNMENTS_URL,
            data={"provider_id": dr_salma, "service_id": svc_id, "location_id": loc_cardio},
            content_type="application/json",
            **self._headers(),
        )
        self.client.post(
            ASSIGNMENTS_URL,
            data={"provider_id": dr_omar, "service_id": svc_id, "location_id": loc_peds},
            content_type="application/json",
            **self._headers(),
        )

        # Department-scoped receptionist (Cairo / Cardiology)
        _, rec_token = _add_staff(
            self.workspace_id, "receptionist", branch=self.branch_cairo, department=self.dept_cardio
        )
        rec_client = Client(enforce_csrf_checks=True)
        rec_client.cookies["modora_session"] = rec_token

        # Sees only Salma on /v1/providers, /v1/department_provider_assignments, /v1/provider_assignments
        provs = rec_client.get(PROVIDERS_URL, HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(provs.status_code, 200)
        self.assertEqual([p["id"] for p in provs.json()["results"]], [dr_salma])

        das = rec_client.get(DEPT_ASSIGNMENTS_URL, HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(das.status_code, 200)
        self.assertEqual([d["provider_id"] for d in das.json()["results"]], [dr_salma])

        pas = rec_client.get(ASSIGNMENTS_URL, HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(pas.status_code, 200)
        self.assertEqual([a["provider_id"] for a in pas.json()["results"]], [dr_salma])

        # Can read Salma detail, cannot read Omar detail -> 404
        self.assertEqual(
            rec_client.get(
                f"{PROVIDERS_URL}/{dr_salma}", HTTP_MODORA_WORKSPACE=self.workspace_id
            ).status_code,
            200,
        )
        self.assertEqual(
            rec_client.get(
                f"{PROVIDERS_URL}/{dr_omar}", HTTP_MODORA_WORKSPACE=self.workspace_id
            ).status_code,
            404,
        )
        # Out-of-scope filter -> 404
        self.assertEqual(
            rec_client.get(
                f"{PROVIDERS_URL}?department_id={self.dept_peds.pk}",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
            ).status_code,
            404,
        )
        self.assertEqual(
            rec_client.get(
                f"{DEPT_ASSIGNMENTS_URL}?branch_id={self.branch_alex.pk}",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
            ).status_code,
            404,
        )
        self.assertEqual(
            rec_client.get(
                f"{ASSIGNMENTS_URL}?department_id={self.dept_peds.pk}",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
            ).status_code,
            404,
        )
        # Non-owner writes -> uniform 404
        self.assertEqual(
            rec_client.post(
                DEPT_ASSIGNMENTS_URL,
                data={
                    "provider_id": dr_salma,
                    "branch_id": str(self.branch_cairo.pk),
                    "department_id": str(self.dept_internal.pk),
                },
                content_type="application/json",
                **self._headers(client=rec_client, token=rec_token),
            ).status_code,
            404,
        )
        self.assertEqual(
            rec_client.patch(
                f"{DEPT_ASSIGNMENTS_URL}/{salma_da_id}",
                data={"is_primary": False},
                content_type="application/json",
                **self._headers(client=rec_client, token=rec_token, if_match='"v1"'),
            ).status_code,
            404,
        )
        self.assertEqual(
            rec_client.delete(
                f"{DEPT_ASSIGNMENTS_URL}/{salma_da_id}",
                **self._headers(client=rec_client, token=rec_token),
            ).status_code,
            404,
        )

        # Branch-scoped provider sees both Cairo providers, not Alex
        _, prov_token = _add_staff(self.workspace_id, "provider", branch=self.branch_cairo)
        prov_client = Client(enforce_csrf_checks=True)
        prov_client.cookies["modora_session"] = prov_token
        branch_provs = prov_client.get(PROVIDERS_URL, HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(branch_provs.status_code, 200)
        self.assertEqual(
            {p["id"] for p in branch_provs.json()["results"]},
            {dr_salma, dr_omar},
        )
        self.assertEqual(
            prov_client.get(
                f"{PROVIDERS_URL}/{dr_alex}", HTTP_MODORA_WORKSPACE=self.workspace_id
            ).status_code,
            404,
        )

        # Archiving Cardiology makes Receptionist fail closed with 404 on all reads
        self.dept_cardio.status = "archived"
        self.dept_cardio.save(update_fields=["status"])
        self.assertEqual(
            rec_client.get(PROVIDERS_URL, HTTP_MODORA_WORKSPACE=self.workspace_id).status_code,
            404,
        )
        self.assertEqual(
            rec_client.get(
                DEPT_ASSIGNMENTS_URL, HTTP_MODORA_WORKSPACE=self.workspace_id
            ).status_code,
            404,
        )
        self.assertEqual(
            rec_client.get(ASSIGNMENTS_URL, HTTP_MODORA_WORKSPACE=self.workspace_id).status_code,
            404,
        )

    def test_provider_branch_filter_deduplicates_and_is_o1_queries(self):
        def _seed_providers(start_idx, count):
            now = timezone.now()
            for idx in range(start_idx, start_idx + count):
                prov = Provider.objects.create(
                    workspace_id=self.workspace_id,
                    display_name={"en": f"Dr. Q{idx}"},
                    is_active=True,
                    version=1,
                    created_at=now,
                    updated_at=now,
                )
                for dept in (self.dept_cardio, self.dept_internal, self.dept_peds):
                    DepartmentProviderAssignment.objects.create(
                        workspace_id=self.workspace_id,
                        provider=prov,
                        branch_id=self.branch_cairo.pk,
                        department_id=dept.pk,
                        is_primary=dept == self.dept_cardio,
                        version=1,
                        created_at=now,
                        updated_at=now,
                    )

        _seed_providers(0, 2)
        with CaptureQueriesContext(connection) as ctx_small:
            resp_small = self.client.get(
                f"{PROVIDERS_URL}?branch_id={self.branch_cairo.pk}",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
            )
        self.assertEqual(resp_small.status_code, 200)
        self.assertEqual(len(resp_small.json()["results"]), 2)

        _seed_providers(2, 8)
        with CaptureQueriesContext(connection) as ctx_large:
            resp_large = self.client.get(
                f"{PROVIDERS_URL}?branch_id={self.branch_cairo.pk}",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
            )
        self.assertEqual(resp_large.status_code, 200)
        ids = [p["id"] for p in resp_large.json()["results"]]
        self.assertEqual(len(ids), 10)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ctx_small), len(ctx_large))


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class DepartmentProviderAssignmentConcurrencyTests(TransactionTestCase):
    def test_concurrent_primary_promotions_serialize_with_one_primary(self):
        cache.clear()
        _, token, _ = make_account()
        workspace_id = (
            service().create(token, "MedCenter", "en", "key", "local", str(uuid4())).body["id"]
        )
        _grant_catalog(workspace_id)
        branch = _create_branch(workspace_id, "cairo", "Cairo")
        dept_a = _create_department(workspace_id, branch, "cardio", "Cardiology")
        dept_b = _create_department(workspace_id, branch, "internal", "Internal Med")

        c = Client(enforce_csrf_checks=True)
        c.cookies["modora_session"] = token
        csrf = c.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        headers = {
            "HTTP_MODORA_WORKSPACE": workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": csrf,
        }
        prov_id = c.post(
            PROVIDERS_URL,
            data={"display_name": {"en": "Dr. Race"}},
            content_type="application/json",
            **headers,
        ).json()["id"]
        da_a = c.post(
            DEPT_ASSIGNMENTS_URL,
            data={
                "provider_id": prov_id,
                "branch_id": str(branch.pk),
                "department_id": str(dept_a.pk),
                "is_primary": False,
            },
            content_type="application/json",
            **headers,
        ).json()["id"]
        da_b = c.post(
            DEPT_ASSIGNMENTS_URL,
            data={
                "provider_id": prov_id,
                "branch_id": str(branch.pk),
                "department_id": str(dept_b.pk),
                "is_primary": False,
            },
            content_type="application/json",
            **headers,
        ).json()["id"]

        def _promote(da_id):
            connections.close_all()
            try:
                wc = Client(enforce_csrf_checks=True)
                wc.cookies["modora_session"] = token
                w_csrf = wc.get("/v1/identity/sessions/csrf").json()["csrf_token"]
                resp = wc.patch(
                    f"{DEPT_ASSIGNMENTS_URL}/{da_id}",
                    data={"is_primary": True},
                    content_type="application/json",
                    HTTP_MODORA_WORKSPACE=workspace_id,
                    HTTP_ORIGIN=ORIGIN,
                    HTTP_X_CSRFTOKEN=w_csrf,
                    HTTP_IF_MATCH='"v1"',
                )
                return resp.status_code
            except IntegrityError:
                return 500
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(_promote, [da_a, da_b]))

        self.assertEqual(statuses, [200, 200])
        self.assertEqual(
            DepartmentProviderAssignment.objects.filter(
                workspace_id=workspace_id, provider_id=prov_id, is_primary=True
            ).count(),
            1,
        )
