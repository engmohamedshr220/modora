"""End-to-end PostgreSQL tests for P6.02 branches, departments, and scope enforcement."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import UUID

from cryptography.fernet import Fernet
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.booking.application.authority import BookingAuthority, BookingNotFound, BookingSession
from apps.booking.application.availability import AvailabilityService
from apps.booking.application.decisions import DecisionService
from apps.booking.application.reservations import ReservationService
from apps.booking.models import Appointment
from apps.catalog.application.locations import LocationService
from apps.catalog.application.ports import LocationNotFound
from apps.catalog.models import Location, Provider, ProviderAssignment, Service
from apps.customers.models import Customer
from apps.integrations.application.idempotency import IdempotencyService
from apps.integrations.bootstrap import credential_management
from apps.integrations.domain.credentials import BRANCHES_READ, BRANCHES_WRITE
from apps.integrations.models import Event
from apps.workspaces.application.organization import (
    OrganizationService,
)
from apps.workspaces.application.permissions import resolve_membership_scope
from apps.workspaces.application.ports import Admission
from apps.workspaces.application.staff import StaffManagementService
from apps.workspaces.domain.permissions import READ_LOCATIONS
from apps.workspaces.infrastructure.locks import PostgresLocks
from apps.workspaces.infrastructure.staff_delivery import (
    StaffInvitationTokenCipher,
    StaffInvitationTokens,
)
from apps.workspaces.models import (
    Membership,
    StaffInvitation,
    WorkspaceAuditEntry,
    WorkspaceEntitlement,
)
from apps.workspaces.tests.helpers import make_account
from apps.workspaces.tests.helpers import service as workspace_service

TEST_KEY = Fernet.generate_key().decode("ascii")


class _AllowOrgAdmission:
    def admit(self, bucket, *args, **kwargs):
        return Admission(True)


class _NoopBroker:
    def enqueue(self, invitation_id: str):
        pass


def _csrf_client(session_token: str) -> tuple[Client, str]:
    origin = "http://127.0.0.1:5173"
    client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1:5173", HTTP_ORIGIN=origin)
    client.cookies["modora_session"] = session_token
    csrf_resp = client.get("/v1/identity/sessions/csrf")
    assert csrf_resp.status_code == 200, csrf_resp.content
    return client, csrf_resp.json()["csrf_token"]


def _build_services():
    from apps.identity.bootstrap import session_service

    sessions = session_service()
    locks = PostgresLocks()
    adm = _AllowOrgAdmission()
    org = OrganizationService(
        current_account_id=sessions.current_account_id,
        locked_account_id=sessions.locked_account_id,
        admission=adm,
        locks=locks,
    )
    staff = StaffManagementService(
        current_account_id=sessions.current_account_id,
        locked_account_id=sessions.locked_account_id,
        locked_booking_account=sessions.locked_booking_account,
        admission=adm,
        locks=locks,
        tokens=StaffInvitationTokens(),
        token_cipher=StaffInvitationTokenCipher(TEST_KEY),
        broker=_NoopBroker(),
    )
    locations = LocationService(sessions.current_account_id, sessions.locked_account_id, adm, locks)
    authority = BookingAuthority(sessions.current_account_id, sessions.locked_account_id, adm)
    return org, staff, locations, authority


@override_settings(
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    REGISTRATION_ORIGIN="http://127.0.0.1:5173",
    ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"],
)
class BranchDepartmentScopingTests(TestCase):
    def setUp(self):
        self.owner, self.owner_token, _ = make_account()
        self.ws_id = (
            workspace_service()
            .create(self.owner_token, "Multi Branch Clinic", "en", "k-mb-ws", "127.0.0.1", None)
            .body["id"]
        )
        self.ws_uuid = UUID(self.ws_id)
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=self.ws_uuid,
            module_code="appointment_booking",
            defaults={"is_enabled": True, "unit_limit": None},
        )
        self.owner_membership = Membership.objects.get(
            workspace_id=self.ws_uuid, user_id=self.owner.pk
        )
        self.staff_user, self.staff_token, _ = make_account()
        self.other_owner, self.other_token, _ = make_account()
        self.other_ws_id = (
            workspace_service()
            .create(self.other_token, "Other Clinic", "en", "k-other-ws", "127.0.0.1", None)
            .body["id"]
        )

        self.org_svc, self.staff_svc, self.loc_svc, self.authority = _build_services()

    def _reveal_token(self, invitation_id: str) -> str:
        row = StaffInvitation.objects.get(pk=invitation_id)
        return StaffInvitationTokenCipher(TEST_KEY).reveal(
            str(row.pk), row.canonical_email, row.encrypted_token
        )

    def _patches(self):
        return (
            patch(
                "apps.workspaces.api.organization_views.organization_service",
                return_value=self.org_svc,
            ),
            patch(
                "apps.workspaces.api.staff_views.staff_management_service",
                return_value=self.staff_svc,
            ),
        )

    def test_branch_department_lifecycle_and_scoped_staff_enforcement(self):
        owner_client, owner_csrf = _csrf_client(self.owner_token)
        staff_client, staff_csrf = _csrf_client(self.staff_token)
        p_org, p_staff = self._patches()

        with p_org, p_staff:
            # Create Branch 1 (cairo) and Branch 2 (alex)
            b1_resp = owner_client.post(
                "/v1/branches",
                data=json.dumps({"name": {"en": "Cairo", "ar": "القاهرة"}, "code": "CAIRO"}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "b1-create",
                },
            )
            self.assertEqual(b1_resp.status_code, 201)
            b1_id = b1_resp.json()["id"]
            b1_etag = b1_resp["ETag"]
            self.assertEqual(b1_resp.json()["code"], "cairo")

            # Duplicate branch code -> 409 conflict
            dup = owner_client.post(
                "/v1/branches",
                data=json.dumps({"name": {"en": "Dup"}, "code": "cairo"}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "b1-dup",
                },
            )
            self.assertEqual(dup.status_code, 409)

            b2_resp = owner_client.post(
                "/v1/branches",
                data=json.dumps({"name": {"en": "Alex"}, "code": "alex"}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "b2-create",
                },
            )
            self.assertEqual(b2_resp.status_code, 201)
            b2_id = b2_resp.json()["id"]

            # Update branch requires If-Match (428 missing, 412 stale, 200 valid)
            missing_etag = owner_client.patch(
                f"/v1/branches/{b1_id}",
                data=json.dumps({"name": {"en": "Cairo Main"}}),
                content_type="application/json",
                headers={"Modora-Workspace": self.ws_id, "X-CSRFToken": owner_csrf},
            )
            self.assertEqual(missing_etag.status_code, 428)

            stale_etag = owner_client.patch(
                f"/v1/branches/{b1_id}",
                data=json.dumps({"name": {"en": "Cairo Main"}}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "If-Match": '"v99"',
                },
            )
            self.assertEqual(stale_etag.status_code, 412)

            upd_b1 = owner_client.patch(
                f"/v1/branches/{b1_id}",
                data=json.dumps({"name": {"en": "Cairo Main", "ar": "القاهرة الرئيسي"}}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "If-Match": b1_etag,
                },
            )
            self.assertEqual(upd_b1.status_code, 200)
            self.assertEqual(upd_b1["ETag"], '"v2"')

            # Create Dept 1 (dental) and Dept 2 (derma) in B1, plus same code "dental" in B2
            d1_resp = owner_client.post(
                "/v1/departments",
                data=json.dumps(
                    {"branch_id": b1_id, "name": {"en": "Dental", "ar": "أسنان"}, "code": "dental"}
                ),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "d1-create",
                },
            )
            self.assertEqual(d1_resp.status_code, 201)
            d1_id = d1_resp.json()["id"]

            d2_resp = owner_client.post(
                "/v1/departments",
                data=json.dumps({"branch_id": b1_id, "name": {"en": "Derma"}, "code": "derma"}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "d2-create",
                },
            )
            self.assertEqual(d2_resp.status_code, 201)
            d2_id = d2_resp.json()["id"]

            d_b2_resp = owner_client.post(
                "/v1/departments",
                data=json.dumps(
                    {"branch_id": b2_id, "name": {"en": "Dental Alex"}, "code": "dental"}
                ),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "d3-create",
                },
            )
            self.assertEqual(d_b2_resp.status_code, 201)

            # Cannot archive branch with active departments -> 409 conflict
            arch_blocked = owner_client.post(
                f"/v1/branches/{b1_id}/archive",
                data=json.dumps({}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "arch-b1-fail",
                },
            )
            self.assertEqual(arch_blocked.status_code, 409)

            # Invite receptionist scoped to (B1, D1)
            inv_resp = owner_client.post(
                "/v1/staff_invitations",
                data=json.dumps(
                    {
                        "email": self.staff_user.email,
                        "role": "receptionist",
                        "branch_id": b1_id,
                        "department_id": d1_id,
                    }
                ),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "inv-scoped",
                },
            )
            self.assertEqual(inv_resp.status_code, 201)
            self.assertEqual(inv_resp.json()["branch_id"], b1_id)
            self.assertEqual(inv_resp.json()["department_id"], d1_id)

            # Accept invitation -> Membership inherits (B1, D1)
            raw_token = self._reveal_token(inv_resp.json()["id"])
            acc_resp = staff_client.post(
                "/v1/staff_invitations/accept",
                data=json.dumps({"token": raw_token}),
                content_type="application/json",
                headers={"X-CSRFToken": staff_csrf, "Idempotency-Key": "acc-scoped"},
            )
            self.assertEqual(acc_resp.status_code, 200)
            mem_id = acc_resp.json()["membership"]["id"]
            mem_etag = acc_resp["ETag"]
            self.assertEqual(acc_resp.json()["membership"]["branch_id"], b1_id)
            self.assertEqual(acc_resp.json()["membership"]["department_id"], d1_id)

            # Scoped staff sees ONLY B1 and ONLY D1
            staff_branches = staff_client.get(
                "/v1/branches", headers={"Modora-Workspace": self.ws_id}
            )
            self.assertEqual(staff_branches.status_code, 200)
            self.assertEqual([b["id"] for b in staff_branches.json()["results"]], [b1_id])
            self.assertEqual(
                staff_client.get(
                    f"/v1/branches/{b2_id}", headers={"Modora-Workspace": self.ws_id}
                ).status_code,
                404,
            )
            staff_depts = staff_client.get(
                "/v1/departments", headers={"Modora-Workspace": self.ws_id}
            )
            self.assertEqual(staff_depts.status_code, 200)
            self.assertEqual([d["id"] for d in staff_depts.json()["results"]], [d1_id])
            self.assertEqual(
                staff_client.get(
                    f"/v1/departments/{d2_id}", headers={"Modora-Workspace": self.ws_id}
                ).status_code,
                404,
            )

            # Create 3 locations: L1 (B1, D1), L2 (B1, D2), L3 (unscoped)
            now = timezone.now()
            l1 = Location.objects.create(
                workspace_id=self.ws_uuid,
                name={"en": "Room D1"},
                kind="physical",
                time_zone="Africa/Cairo",
                branch_id=UUID(b1_id),
                department_id=UUID(d1_id),
                is_active=True,
                is_public=True,
                version=1,
                created_at=now,
                updated_at=now,
            )
            l2 = Location.objects.create(
                workspace_id=self.ws_uuid,
                name={"en": "Room D2"},
                kind="physical",
                time_zone="Africa/Cairo",
                branch_id=UUID(b1_id),
                department_id=UUID(d2_id),
                is_active=True,
                is_public=True,
                version=1,
                created_at=now,
                updated_at=now,
            )
            l3 = Location.objects.create(
                workspace_id=self.ws_uuid,
                name={"en": "Unscoped Room"},
                kind="physical",
                time_zone="Africa/Cairo",
                branch_id=None,
                department_id=None,
                is_active=True,
                is_public=True,
                version=1,
                created_at=now,
                updated_at=now,
            )

            # Location scope filtering for (B1, D1) receptionist
            loc_page = self.loc_svc.list(self.staff_token, self.ws_uuid)
            self.assertEqual([r["id"] for r in loc_page.results], [str(l1.pk)])
            with self.assertRaises(LocationNotFound):
                self.loc_svc.read(self.staff_token, self.ws_uuid, l2.pk)
            with self.assertRaises(LocationNotFound):
                self.loc_svc.read(self.staff_token, self.ws_uuid, l3.pk)

            # Booking scope filtering for (B1, D1) receptionist
            svc = Service.objects.create(
                workspace_id=self.ws_uuid,
                name={"en": "Checkup"},
                booking_model="appointment",
                duration_minutes=30,
                currency="EGP",
                is_active=True,
                is_public=True,
                version=1,
                created_at=now,
                updated_at=now,
            )
            prov = Provider.objects.create(
                workspace_id=self.ws_uuid,
                display_name={"en": "Dr. A"},
                is_active=True,
                version=1,
                created_at=now,
                updated_at=now,
            )
            cust = Customer.objects.create(
                workspace_id=self.ws_uuid,
                full_name="Patient One",
                created_at=now,
                updated_at=now,
            )
            for loc in (l1, l2):
                ProviderAssignment.objects.create(
                    workspace_id=self.ws_uuid,
                    provider=prov,
                    service=svc,
                    location=loc,
                    created_at=now,
                )
            start = datetime(2027, 2, 1, 10, 0, tzinfo=UTC)
            appt1 = Appointment.objects.create(
                workspace_id=self.ws_uuid,
                service=svc,
                provider=prov,
                location=l1,
                customer=cust,
                starts_at=start,
                ends_at=start + timedelta(minutes=30),
                occupied_start=start,
                occupied_end=start + timedelta(minutes=30),
                status=Appointment.Status.REQUESTED,
                approval_expires_at=start - timedelta(hours=1),
                time_zone="Africa/Cairo",
                source=Appointment.Source.DASHBOARD,
                created_at=now,
                updated_at=now,
            )
            appt2 = Appointment.objects.create(
                workspace_id=self.ws_uuid,
                service=svc,
                provider=prov,
                location=l2,
                customer=cust,
                starts_at=start + timedelta(hours=1),
                ends_at=start + timedelta(hours=1, minutes=30),
                occupied_start=start + timedelta(hours=1),
                occupied_end=start + timedelta(hours=1, minutes=30),
                status=Appointment.Status.REQUESTED,
                approval_expires_at=start - timedelta(hours=1),
                time_zone="Africa/Cairo",
                source=Appointment.Source.DASHBOARD,
                created_at=now,
                updated_at=now,
            )

            decisions = DecisionService(self.authority, PostgresLocks(), IdempotencyService())
            reservations = ReservationService(self.authority, PostgresLocks(), IdempotencyService())
            avail = AvailabilityService(self.authority)
            staff_actor = BookingSession(self.staff_token, "127.0.0.1")

            appts, _, _ = decisions.list_appointments(staff_actor, self.ws_uuid)
            self.assertEqual([a["id"] for a in appts], [str(appt1.pk)])
            self.assertEqual(
                reservations.detail(staff_actor, self.ws_uuid, appt1.pk)["id"], str(appt1.pk)
            )
            with self.assertRaises(BookingNotFound):
                reservations.detail(staff_actor, self.ws_uuid, appt2.pk)
            with self.assertRaises(BookingNotFound):
                decisions.decide(staff_actor, self.ws_uuid, appt2.pk, "confirm", None)
            offerings, _, _ = avail.offerings(staff_actor, self.ws_uuid)
            self.assertEqual([o["location_id"] for o in offerings], [str(l1.pk)])

            # Owner scope protection: cannot scope owner membership -> 409
            owner_scope_patch = owner_client.patch(
                f"/v1/memberships/{self.owner_membership.pk}",
                data=json.dumps({"branch_id": b1_id}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "If-Match": '"membership-v1:x"',
                },
            )
            self.assertEqual(owner_scope_patch.status_code, 409)

            # Owner widens staff scope to B1 (all departments)
            widen = owner_client.patch(
                f"/v1/memberships/{mem_id}",
                data=json.dumps({"branch_id": b1_id, "department_id": None}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "If-Match": mem_etag,
                },
            )
            self.assertEqual(widen.status_code, 200)
            self.assertEqual(widen.json()["branch_id"], b1_id)
            self.assertIsNone(widen.json()["department_id"])

            # Immediately sees BOTH L1 and L2 (still not L3 unscoped!)
            loc_page_b1 = self.loc_svc.list(self.staff_token, self.ws_uuid)
            self.assertEqual(
                {r["id"] for r in loc_page_b1.results},
                {str(l1.pk), str(l2.pk)},
            )
            self.assertEqual(
                reservations.detail(staff_actor, self.ws_uuid, appt2.pk)["id"], str(appt2.pk)
            )

            # Clear back to workspace-wide -> sees L1, L2, AND L3
            clear_scope = owner_client.patch(
                f"/v1/memberships/{mem_id}",
                data=json.dumps({"branch_id": None, "department_id": None}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "If-Match": widen["ETag"],
                },
            )
            self.assertEqual(clear_scope.status_code, 200)
            loc_page_all = self.loc_svc.list(self.staff_token, self.ws_uuid)
            self.assertEqual(len(loc_page_all.results), 3)

            # Fail-closed when assigned branch/department is archived
            owner_client.patch(
                f"/v1/memberships/{mem_id}",
                data=json.dumps({"branch_id": b1_id, "department_id": d1_id}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "If-Match": clear_scope["ETag"],
                },
            )
            owner_client.post(
                f"/v1/departments/{d1_id}/archive",
                data=json.dumps({}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "arch-d1",
                },
            )
            self.assertIsNone(
                resolve_membership_scope(self.staff_user.pk, self.ws_uuid, READ_LOCATIONS)
            )

        # Audit entries & outbox events emitted
        audit_actions = set(
            WorkspaceAuditEntry.objects.filter(workspace_id=self.ws_uuid).values_list(
                "action", flat=True
            )
        )
        for expected in (
            "branch.created",
            "branch.updated",
            "department.created",
            "department.archived",
            "membership.scope_updated",
        ):
            self.assertIn(expected, audit_actions)
        event_types = set(
            Event.objects.filter(workspace_id=self.ws_uuid).values_list("type", flat=True)
        )
        for expected in (
            "branch.created",
            "branch.updated",
            "department.created",
            "department.archived",
            "membership.scope_updated",
        ):
            self.assertIn(expected, event_types)

    def test_bearer_branch_scopes_end_to_end(self):
        issued = credential_management().issue_credential(
            self.owner_token,
            self.ws_id,
            "127.0.0.1",
            label="Org Key",
            scopes=[BRANCHES_READ, BRANCHES_WRITE],
            key="cred-issue-org",
            request_id=None,
        )
        client = Client()
        p_org, _ = self._patches()
        with p_org:
            created = client.post(
                "/v1/branches",
                data=json.dumps({"name": {"en": "HQ"}, "code": "hq"}),
                content_type="application/json",
                headers={
                    "Authorization": f"Bearer {issued.secret}",
                    "Idempotency-Key": "cred-branch-1",
                },
                secure=True,
            )
            self.assertEqual(created.status_code, 201)
            listed = client.get(
                "/v1/branches",
                headers={"Authorization": f"Bearer {issued.secret}"},
                secure=True,
            )
            self.assertEqual(listed.status_code, 200)
            self.assertEqual(len(listed.json()["results"]), 1)
