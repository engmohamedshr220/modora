from uuid import uuid4

from django.db import transaction
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.catalog.application.resources import get_active_resources_for_booking
from apps.catalog.domain.resources import RESOURCE_TYPES
from apps.catalog.models import BookableResource, Location
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.application.entitlements import grant_resource_management
from apps.workspaces.models import Branch, Department, Membership, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
RESOURCES_URL = "/v1/resources"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class ResourceApiTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Cairo Club", "en", "key", "local", str(uuid4()))
            .body["id"]
        )
        now = timezone.now()
        self.loc1 = Location.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Cairo Venue", "ar": "موقع القاهرة"},
            kind="physical",
            time_zone="Africa/Cairo",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.loc2 = Location.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Giza Venue", "ar": "موقع الجيزة"},
            kind="physical",
            time_zone="Africa/Cairo",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token

    def _csrf(self):
        return self.client.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def _post(
        self,
        url,
        data,
        *,
        token=None,
        workspace_id=None,
        idempotency_key=None,
        if_match=None,
        accept_language="en",
    ):
        if token is not None:
            self.client.cookies["modora_session"] = token
        headers = {
            "HTTP_MODORA_WORKSPACE": workspace_id or self.workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self._csrf(),
            "HTTP_ACCEPT_LANGUAGE": accept_language,
        }
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        if if_match is not None:
            headers["HTTP_IF_MATCH"] = if_match
        return self.client.post(url, data=data, content_type="application/json", **headers)

    def _patch(
        self,
        resource_id,
        data,
        *,
        token=None,
        workspace_id=None,
        if_match=None,
        idempotency_key=None,
    ):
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
        return self.client.patch(
            f"{RESOURCES_URL}/{resource_id}",
            data=data,
            content_type="application/json",
            **headers,
        )

    def _get(self, url, *, token=None, workspace_id=None, accept_language="en"):
        if token is not None:
            self.client.cookies["modora_session"] = token
        return self.client.get(
            url,
            HTTP_MODORA_WORKSPACE=workspace_id or self.workspace_id,
            HTTP_ACCEPT_LANGUAGE=accept_language,
        )

    def test_entitlement_required_and_authority_ordering(self):
        # Unauthenticated -> 401
        anon = Client()
        resp = anon.get(RESOURCES_URL, HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(resp.status_code, 401)

        # Foreign workspace caller -> 404 (authority before entitlement!)
        _, other_token, _ = make_account()
        foreign = self._get(RESOURCES_URL, token=other_token)
        self.assertEqual(foreign.status_code, 404)

        # Authorized owner without resource_management -> 403 entitlement_required
        disabled = self._get(RESOURCES_URL, token=self.token)
        self.assertEqual(disabled.status_code, 403)
        self.assertEqual(disabled.json()["code"], "entitlement_required")

        # Arabic error detail
        disabled_ar = self._get(RESOURCES_URL, token=self.token, accept_language="ar")
        self.assertEqual(disabled_ar.status_code, 403)
        self.assertIn("غير مفعلة", disabled_ar.json()["detail"])

        # After enabling, list succeeds
        grant_resource_management(self.workspace_id)
        ok = self._get(RESOURCES_URL, token=self.token)
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["results"], [])

    def test_crud_all_types_uniqueness_etag_and_noop_patch(self):
        grant_resource_management(self.workspace_id)
        created_ids = []
        for idx, rtype in enumerate(RESOURCE_TYPES):
            resp = self._post(
                RESOURCES_URL,
                {
                    "location_id": str(self.loc1.pk),
                    "name": {"en": f"Asset {idx}", "ar": f"مورد {idx}"},
                    "code": f"ASSET-{idx}",
                    "resource_type": rtype,
                    "description": {"en": f"Private note {idx}"},
                },
            )
            self.assertEqual(resp.status_code, 201, resp.content)
            self.assertEqual(resp["ETag"], '"v1"')
            body = resp.json()
            self.assertEqual(body["code"], f"asset-{idx}")
            self.assertEqual(body["resource_type"], rtype)
            self.assertEqual(body["status"], "active")
            created_ids.append(body["id"])

        # Case-insensitive duplicate at same location -> 409 conflict
        dup = self._post(
            RESOURCES_URL,
            {
                "location_id": str(self.loc1.pk),
                "name": {"en": "Duplicate"},
                "code": "asset-0",
                "resource_type": "room",
            },
        )
        self.assertEqual(dup.status_code, 409)
        self.assertEqual(dup.json()["code"], "conflict")

        # Same code at different location -> 201
        same_code_other_loc = self._post(
            RESOURCES_URL,
            {
                "location_id": str(self.loc2.pk),
                "name": {"en": "Asset 0 Giza"},
                "code": "asset-0",
                "resource_type": "room",
            },
        )
        self.assertEqual(same_code_other_loc.status_code, 201)

        # Missing If-Match -> 428 precondition_required
        res_id = created_ids[0]
        missing = self._patch(res_id, {"description": {"en": "Updated"}})
        self.assertEqual(missing.status_code, 428)

        # Stale If-Match -> 412 precondition_failed
        stale = self._patch(res_id, {"description": {"en": "Updated"}}, if_match='"v99"')
        self.assertEqual(stale.status_code, 412)

        # status rejected in PATCH -> 400 validation_error
        bad_status = self._patch(res_id, {"status": "inactive"}, if_match='"v1"')
        self.assertEqual(bad_status.status_code, 400)

        # No-op PATCH returns 200 with unchanged version and zero extra events/audit
        event_count_before = Event.objects.filter(workspace_id=self.workspace_id).count()
        audit_count_before = WorkspaceAuditEntry.objects.filter(
            workspace_id=self.workspace_id, action__startswith="resource."
        ).count()
        noop = self._patch(res_id, {"code": "ASSET-0"}, if_match='"v1"')
        self.assertEqual(noop.status_code, 200)
        self.assertEqual(noop["ETag"], '"v1"')
        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace_id).count(), event_count_before
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action__startswith="resource."
            ).count(),
            audit_count_before,
        )

        # Real update increments version and records PII-free event + audit
        updated = self._patch(res_id, {"description": {"en": "Updated desc"}}, if_match='"v1"')
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated["ETag"], '"v2"')
        upd_event = Event.objects.filter(
            workspace_id=self.workspace_id, type="resource.updated"
        ).latest("occurred_at")
        self.assertNotIn("name", upd_event.data)
        self.assertNotIn("description", upd_event.data)
        upd_audit = WorkspaceAuditEntry.objects.filter(
            workspace_id=self.workspace_id, action="resource.updated"
        ).latest("occurred_at")
        self.assertNotIn("name", upd_audit.changed_fields)
        self.assertNotIn("description", upd_audit.changed_fields)

        # Filters + cursor pagination
        page1 = self._get(f"{RESOURCES_URL}?limit=3&location_id={self.loc1.pk}")
        self.assertEqual(page1.status_code, 200)
        self.assertEqual(len(page1.json()["results"]), 3)
        self.assertIsNotNone(page1.json()["next"])
        page2 = self._get(page1.json()["next"])
        self.assertEqual(page2.status_code, 200)
        self.assertEqual(len(page2.json()["results"]), 3)

        filtered = self._get(f"{RESOURCES_URL}?resource_type=court&status=active")
        self.assertEqual(filtered.status_code, 200)
        self.assertTrue(all(r["resource_type"] == "court" for r in filtered.json()["results"]))

    def test_lifecycle_transitions_and_guards(self):
        grant_resource_management(self.workspace_id)
        created = self._post(
            RESOURCES_URL,
            {
                "location_id": str(self.loc1.pk),
                "name": {"en": "Pitch 1"},
                "code": "pitch-1",
                "resource_type": "court",
            },
        )
        res_id = created.json()["id"]

        # Activate while active -> 409 invalid_state_transition
        bad_act = self._post(f"{RESOURCES_URL}/{res_id}/activate", {})
        self.assertEqual(bad_act.status_code, 409)
        self.assertEqual(bad_act.json()["code"], "invalid_state_transition")

        # Deactivate active -> inactive (v2)
        deact = self._post(f"{RESOURCES_URL}/{res_id}/deactivate", {}, if_match='"v1"')
        self.assertEqual(deact.status_code, 200)
        self.assertEqual(deact.json()["status"], "inactive")
        self.assertEqual(deact["ETag"], '"v2"')

        # Deactivating parent location blocks reactivation -> 409 invalid_state_transition
        self.loc1.is_active = False
        self.loc1.save(update_fields=["is_active"])
        blocked = self._post(f"{RESOURCES_URL}/{res_id}/activate", {})
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["code"], "invalid_state_transition")
        self.loc1.is_active = True
        self.loc1.save(update_fields=["is_active"])

        # Reactivate inactive -> active (v3)
        act = self._post(f"{RESOURCES_URL}/{res_id}/activate", {})
        self.assertEqual(act.status_code, 200)
        self.assertEqual(act.json()["status"], "active")
        self.assertEqual(act["ETag"], '"v3"')

        # Archive active -> archived (v4)
        arch = self._post(f"{RESOURCES_URL}/{res_id}/archive", {})
        self.assertEqual(arch.status_code, 200)
        self.assertEqual(arch.json()["status"], "archived")
        self.assertEqual(arch["ETag"], '"v4"')

        # Archived rejects PATCH and all transitions
        self.assertEqual(
            self._patch(res_id, {"description": {"en": "No"}}, if_match='"v4"').status_code, 409
        )
        for action in ("activate", "deactivate", "archive"):
            resp = self._post(f"{RESOURCES_URL}/{res_id}/{action}", {})
            self.assertEqual(resp.status_code, 409)

        # Verify all lifecycle events and audit entries recorded
        event_types = set(
            Event.objects.filter(
                workspace_id=self.workspace_id, type__startswith="resource."
            ).values_list("type", flat=True)
        )
        self.assertEqual(
            event_types,
            {
                "resource.created",
                "resource.deactivated",
                "resource.activated",
                "resource.archived",
            },
        )

        # Selector helper returns only active resources
        active_res = self._post(
            RESOURCES_URL,
            {
                "location_id": str(self.loc1.pk),
                "name": {"en": "Room A"},
                "code": "room-a",
                "resource_type": "room",
            },
        ).json()
        dtos = get_active_resources_for_booking(
            self.workspace_id, self.loc1.pk, [res_id, active_res["id"]]
        )
        self.assertEqual([str(d.id) for d in dtos], [active_res["id"]])

    def test_actor_scope_isolation_and_fail_closed(self):
        grant_resource_management(self.workspace_id)
        now = timezone.now()
        branch_a = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Branch A"},
            code="branch-a",
            status="active",
            created_at=now,
            updated_at=now,
        )
        branch_b = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Branch B"},
            code="branch-b",
            status="active",
            created_at=now,
            updated_at=now,
        )
        dept_1 = Department.objects.create(
            workspace_id=self.workspace_id,
            branch=branch_a,
            name={"en": "Dept 1"},
            code="dept-1",
            status="active",
            created_at=now,
            updated_at=now,
        )
        dept_2 = Department.objects.create(
            workspace_id=self.workspace_id,
            branch=branch_a,
            name={"en": "Dept 2"},
            code="dept-2",
            status="active",
            created_at=now,
            updated_at=now,
        )
        self.loc1.branch_id = branch_a.pk
        self.loc1.save(update_fields=["branch_id"])
        self.loc2.branch_id = branch_b.pk
        self.loc2.save(update_fields=["branch_id"])

        r1 = self._post(
            RESOURCES_URL,
            {
                "location_id": str(self.loc1.pk),
                "name": {"en": "R1"},
                "code": "r1",
                "resource_type": "room",
                "branch_id": str(branch_a.pk),
                "department_id": str(dept_1.pk),
            },
        ).json()
        r2 = self._post(
            RESOURCES_URL,
            {
                "location_id": str(self.loc1.pk),
                "name": {"en": "R2"},
                "code": "r2",
                "resource_type": "room",
                "department_id": str(dept_2.pk),
            },
        ).json()
        r3 = self._post(
            RESOURCES_URL,
            {
                "location_id": str(self.loc2.pk),
                "name": {"en": "R3"},
                "code": "r3",
                "resource_type": "court",
            },
        ).json()
        self.assertEqual(r3["branch_id"], str(branch_b.pk))

        # Mismatched branch on branch-scoped location -> 400
        bad_scope = self._post(
            RESOURCES_URL,
            {
                "location_id": str(self.loc1.pk),
                "name": {"en": "Bad"},
                "code": "bad",
                "resource_type": "room",
                "branch_id": str(branch_b.pk),
            },
        )
        self.assertEqual(bad_scope.status_code, 400)

        # Dept-scoped receptionist sees ONLY r1
        staff_acct, staff_token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace_id,
            user=staff_acct,
            role="receptionist",
            status="active",
            branch=branch_a,
            department=dept_1,
        )
        staff_list = self._get(RESOURCES_URL, token=staff_token)
        self.assertEqual(staff_list.status_code, 200)
        self.assertEqual([r["id"] for r in staff_list.json()["results"]], [r1["id"]])
        self.assertEqual(
            self._get(f"{RESOURCES_URL}/{r2['id']}", token=staff_token).status_code, 404
        )
        self.assertEqual(
            self._get(f"{RESOURCES_URL}/{r3['id']}", token=staff_token).status_code, 404
        )

        # Staff cannot write
        denied_write = self._post(
            RESOURCES_URL,
            {
                "location_id": str(self.loc1.pk),
                "name": {"en": "X"},
                "code": "x",
                "resource_type": "room",
            },
            token=staff_token,
        )
        self.assertEqual(denied_write.status_code, 404)

        # Archived department fails closed -> 404
        dept_1.status = "archived"
        dept_1.save(update_fields=["status"])
        self.assertEqual(self._get(RESOURCES_URL, token=staff_token).status_code, 404)

    def test_bearer_dual_channel_idempotency_and_rollback(self):
        grant_resource_management(self.workspace_id)
        read_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="res-read",
            scopes=["catalog:read"],
            key="res-read-1",
            request_id=str(uuid4()),
        )
        write_cred = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="res-write",
            scopes=["catalog:read", "catalog:write"],
            key="res-write-1",
            request_id=str(uuid4()),
        )
        bearer_client = Client()

        # Read-only credential cannot create
        denied = bearer_client.post(
            RESOURCES_URL,
            data={
                "location_id": str(self.loc1.pk),
                "name": {"en": "Court 1"},
                "code": "court-1",
                "resource_type": "court",
            },
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION=f"Bearer {read_cred.secret}",
        )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(denied.json()["code"], "permission_denied")

        # Create with Idempotency-Key + replay + mismatch
        payload = {
            "location_id": str(self.loc1.pk),
            "name": {"en": "Court 1"},
            "code": "court-1",
            "resource_type": "court",
        }
        first = bearer_client.post(
            RESOURCES_URL,
            data=payload,
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            HTTP_IDEMPOTENCY_KEY="create-court-1",
        )
        self.assertEqual(first.status_code, 201)
        replay = bearer_client.post(
            RESOURCES_URL,
            data=payload,
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            HTTP_IDEMPOTENCY_KEY="create-court-1",
        )
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(replay.json()["id"], first.json()["id"])

        reused = bearer_client.post(
            RESOURCES_URL,
            data={**payload, "code": "court-2"},
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            HTTP_IDEMPOTENCY_KEY="create-court-1",
        )
        self.assertEqual(reused.status_code, 409)
        self.assertEqual(reused.json()["code"], "idempotency_key_reused")

        # Bearer audit actor_type
        audit = WorkspaceAuditEntry.objects.filter(
            workspace_id=self.workspace_id, action="resource.created"
        ).latest("occurred_at")
        self.assertEqual(audit.changed_fields["actor_type"], "api_credential")

        # Cross-tenant location rejected with 400
        _, other_token, _ = make_account()
        other_ws = (
            service()
            .create(other_token, "Other", "en", "other-k", "local", str(uuid4()))
            .body["id"]
        )
        with transaction.atomic():
            other_loc = Location.objects.create(
                workspace_id=other_ws,
                name={"en": "Foreign Loc"},
                kind="physical",
                time_zone="UTC",
                is_active=True,
                is_public=True,
                created_at=timezone.now(),
                updated_at=timezone.now(),
            )
        cross = bearer_client.post(
            RESOURCES_URL,
            data={**payload, "location_id": str(other_loc.pk), "code": "foreign-1"},
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
        )
        self.assertEqual(cross.status_code, 400)
        self.assertEqual(BookableResource.objects.filter(workspace_id=self.workspace_id).count(), 1)
