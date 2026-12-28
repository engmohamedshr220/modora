"""End-to-end API, RBAC, dual-channel, idempotency, audit, and isolation tests for P6.01."""

from __future__ import annotations

import json
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from cryptography.fernet import Fernet
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from apps.integrations.application.idempotency import (
    IdempotencyKeyReused,
)
from apps.integrations.bootstrap import credential_management
from apps.integrations.domain.credentials import MEMBERSHIPS_READ, MEMBERSHIPS_WRITE
from apps.integrations.models import Event
from apps.workspaces.application.ports import Admission
from apps.workspaces.application.staff import (
    StaffCredentialActor,
    StaffManagementService,
    StaffNotFound,
)
from apps.workspaces.infrastructure.locks import PostgresLocks
from apps.workspaces.infrastructure.staff_delivery import (
    StaffInvitationTokenCipher,
    StaffInvitationTokens,
)
from apps.workspaces.models import Membership, StaffInvitation, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account
from apps.workspaces.tests.helpers import service as workspace_service

TEST_KEY = Fernet.generate_key().decode("ascii")


class _AllowStaffAdmission:
    def admit(self, bucket, *, account_id=None, workspace_id=None, source=""):
        return Admission(True)


class _DenyStaffAdmission:
    def admit(self, bucket, *, account_id=None, workspace_id=None, source=""):
        return Admission(False, 30)


class _RecordingBroker:
    def __init__(self):
        self.enqueued = []

    def enqueue(self, invitation_id: str):
        self.enqueued.append(invitation_id)


def _csrf_client(session_token: str) -> tuple[Client, str]:
    origin = "http://127.0.0.1:5173"
    client = Client(
        enforce_csrf_checks=True,
        HTTP_HOST="127.0.0.1:5173",
        HTTP_ORIGIN=origin,
    )
    client.cookies["modora_session"] = session_token
    csrf_resp = client.get("/v1/identity/sessions/csrf")
    assert csrf_resp.status_code == 200, csrf_resp.content
    csrf_token = csrf_resp.json()["csrf_token"]
    return client, csrf_token


def _staff_service(broker=None, admission=None):
    from apps.identity.bootstrap import session_service

    sessions = session_service()
    return StaffManagementService(
        current_account_id=sessions.current_account_id,
        locked_account_id=sessions.locked_account_id,
        locked_booking_account=sessions.locked_booking_account,
        admission=admission or _AllowStaffAdmission(),
        locks=PostgresLocks(),
        tokens=StaffInvitationTokens(),
        token_cipher=StaffInvitationTokenCipher(TEST_KEY),
        broker=broker or _RecordingBroker(),
    )


@override_settings(
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    REGISTRATION_ORIGIN="http://127.0.0.1:5173",
    ALLOWED_HOSTS=["localhost", "127.0.0.1", "testserver"],
)
class StaffInvitationApiTests(TestCase):
    def setUp(self):
        self.owner, self.owner_token, _ = make_account()
        self.ws_id = (
            workspace_service()
            .create(self.owner_token, "Cairo Clinic", "en", "k-ws-1", "127.0.0.1", None)
            .body["id"]
        )
        self.owner_membership = Membership.objects.get(
            workspace_id=self.ws_id, user_id=self.owner.pk
        )

        self.invitee, self.invitee_token, _ = make_account()
        self.invitee_own_ws_id = (
            workspace_service()
            .create(self.invitee_token, "Invitee Own Clinic", "ar", "k-ws-2", "127.0.0.1", None)
            .body["id"]
        )

        self.other_owner, self.other_owner_token, _ = make_account()
        self.other_ws_id = (
            workspace_service()
            .create(self.other_owner_token, "Other Clinic", "en", "k-ws-3", "127.0.0.1", None)
            .body["id"]
        )

        self.broker = _RecordingBroker()
        self.svc = _staff_service(broker=self.broker)

    def _reveal_token(self, invitation_id: str) -> str:
        row = StaffInvitation.objects.get(pk=invitation_id)
        return StaffInvitationTokenCipher(TEST_KEY).reveal(
            str(row.pk), row.canonical_email, row.encrypted_token
        )

    def _patch_svc(self, svc=None):
        return patch(
            "apps.workspaces.api.staff_views.staff_management_service", return_value=svc or self.svc
        )

    def test_full_session_lifecycle_privacy_audit_and_events(self):
        owner_client, owner_csrf = _csrf_client(self.owner_token)
        invitee_client, invitee_csrf = _csrf_client(self.invitee_token)

        with self._patch_svc():
            # Reject inviting owner role
            bad_role = owner_client.post(
                "/v1/staff_invitations",
                data=json.dumps({"email": self.invitee.email, "role": "owner"}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "inv-bad-role",
                },
            )
            self.assertEqual(bad_role.status_code, 400)

            # Invite receptionist (case variant normalized)
            with self.captureOnCommitCallbacks(execute=True):
                create_resp = owner_client.post(
                    "/v1/staff_invitations",
                    data=json.dumps({"email": self.invitee.email.upper(), "role": "receptionist"}),
                    content_type="application/json",
                    headers={
                        "Modora-Workspace": self.ws_id,
                        "X-CSRFToken": owner_csrf,
                        "Idempotency-Key": "inv-1",
                    },
                )
            self.assertEqual(create_resp.status_code, 201)
            self.assertEqual(create_resp["Cache-Control"], "no-store")
            inv_body = create_resp.json()
            inv_id = inv_body["id"]
            self.assertEqual(inv_body["status"], "pending")
            self.assertEqual(inv_body["role"], "receptionist")
            self.assertNotIn("token", inv_body)
            self.assertNotIn("token_digest", inv_body)
            self.assertNotIn("encrypted_token", inv_body)
            self.assertEqual(self.broker.enqueued, [inv_id])

            # Idempotent replay
            with self.captureOnCommitCallbacks(execute=True):
                replay_resp = owner_client.post(
                    "/v1/staff_invitations",
                    data=json.dumps({"email": self.invitee.email.upper(), "role": "receptionist"}),
                    content_type="application/json",
                    headers={
                        "Modora-Workspace": self.ws_id,
                        "X-CSRFToken": owner_csrf,
                        "Idempotency-Key": "inv-1",
                    },
                )
            self.assertEqual(replay_resp.status_code, 201)
            self.assertEqual(replay_resp["Idempotent-Replayed"], "true")
            self.assertEqual(replay_resp.json()["id"], inv_id)
            self.assertEqual(len(self.broker.enqueued), 1)

            # Duplicate email with fresh key -> 409 conflict
            dup_resp = owner_client.post(
                "/v1/staff_invitations",
                data=json.dumps({"email": self.invitee.email, "role": "provider"}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "inv-dup",
                },
            )
            self.assertEqual(dup_resp.status_code, 409)
            self.assertEqual(dup_resp.json()["code"], "conflict")

            # Owner self-invite -> 409 conflict
            self_invite = owner_client.post(
                "/v1/staff_invitations",
                data=json.dumps({"email": self.owner.email, "role": "receptionist"}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "inv-self",
                },
            )
            self.assertEqual(self_invite.status_code, 409)

            # Wrong account acceptance -> uniform 404
            raw_token = self._reveal_token(inv_id)
            other_client, other_csrf = _csrf_client(self.other_owner_token)
            wrong_accept = other_client.post(
                "/v1/staff_invitations/accept",
                data=json.dumps({"token": raw_token}),
                content_type="application/json",
                headers={"X-CSRFToken": other_csrf, "Idempotency-Key": "acc-wrong"},
            )
            self.assertEqual(wrong_accept.status_code, 404)

            # Unknown token acceptance -> uniform 404
            unknown_accept = invitee_client.post(
                "/v1/staff_invitations/accept",
                data=json.dumps({"token": "msi_" + ("Z" * 43)}),
                content_type="application/json",
                headers={"X-CSRFToken": invitee_csrf, "Idempotency-Key": "acc-unknown"},
            )
            self.assertEqual(unknown_accept.status_code, 404)

            # Valid acceptance by matching invitee (who also owns another workspace)
            accept_resp = invitee_client.post(
                "/v1/staff_invitations/accept",
                data=json.dumps({"token": raw_token}),
                content_type="application/json",
                headers={"X-CSRFToken": invitee_csrf, "Idempotency-Key": "acc-1"},
            )
            self.assertEqual(accept_resp.status_code, 200)
            staff_membership_id = accept_resp.json()["membership"]["id"]
            self.assertEqual(accept_resp.json()["membership"]["role"], "receptionist")
            self.assertEqual(accept_resp.json()["membership"]["status"], "active")
            self.assertEqual(StaffInvitation.objects.get(pk=inv_id).encrypted_token, "")

            # Invitee sees BOTH own workspace and joined workspace in accessible list
            with self.assertNumQueries(2):
                accessible = invitee_client.get("/v1/workspaces/accessible")
            self.assertEqual(accessible.status_code, 200)
            accessible_ids = {item["workspace"]["id"] for item in accessible.json()["results"]}
            self.assertEqual(accessible_ids, {self.invitee_own_ws_id, self.ws_id})

            # Owner protection: cannot revoke owner membership
            owner_revoke = owner_client.post(
                f"/v1/memberships/{self.owner_membership.pk}/revoke",
                data=json.dumps({}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "rev-owner",
                },
            )
            self.assertEqual(owner_revoke.status_code, 409)
            self.assertEqual(owner_revoke.json()["code"], "invalid_state_transition")

            # Stale If-Match rejected with 412
            detail = owner_client.get(
                f"/v1/memberships/{staff_membership_id}",
                headers={"Modora-Workspace": self.ws_id},
            )
            self.assertEqual(detail.status_code, 200)
            current_etag = detail["ETag"]
            stale_revoke = owner_client.post(
                f"/v1/memberships/{staff_membership_id}/revoke",
                data=json.dumps({}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "rev-stale",
                    "If-Match": '"membership-v1:stale"',
                },
            )
            self.assertEqual(stale_revoke.status_code, 412)

            # Revoke active receptionist with exact If-Match
            revoke_resp = owner_client.post(
                f"/v1/memberships/{staff_membership_id}/revoke",
                data=json.dumps({}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "rev-1",
                    "If-Match": current_etag,
                },
            )
            self.assertEqual(revoke_resp.status_code, 200)
            self.assertEqual(revoke_resp.json()["status"], "revoked")

            # Immediately removed from accessible list, own workspace preserved
            accessible_after = invitee_client.get("/v1/workspaces/accessible")
            self.assertEqual(accessible_after.status_code, 200)
            self.assertEqual(
                {item["workspace"]["id"] for item in accessible_after.json()["results"]},
                {self.invitee_own_ws_id},
            )

            # Staff cannot call owner-only team endpoints
            denied = invitee_client.get("/v1/memberships", headers={"Modora-Workspace": self.ws_id})
            self.assertEqual(denied.status_code, 404)

            # Cross-tenant membership ID probe -> uniform 404
            cross = other_client.get(
                f"/v1/memberships/{staff_membership_id}",
                headers={"Modora-Workspace": self.other_ws_id},
            )
            self.assertEqual(cross.status_code, 404)

            # Re-inviting previously revoked member reactivates same membership row
            reinvite = owner_client.post(
                "/v1/staff_invitations",
                data=json.dumps({"email": self.invitee.email, "role": "provider"}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "inv-reinvite",
                },
            )
            self.assertEqual(reinvite.status_code, 201)
            new_token = self._reveal_token(reinvite.json()["id"])
            reaccept = invitee_client.post(
                "/v1/staff_invitations/accept",
                data=json.dumps({"token": new_token}),
                content_type="application/json",
                headers={"X-CSRFToken": invitee_csrf, "Idempotency-Key": "acc-reinvite"},
            )
            self.assertEqual(reaccept.status_code, 200)
            self.assertEqual(reaccept.json()["membership"]["id"], staff_membership_id)
            self.assertEqual(reaccept.json()["membership"]["role"], "provider")
            self.assertEqual(reaccept.json()["membership"]["status"], "active")

        # Verify transactional audit & outbox events contain zero emails or tokens
        audits = list(WorkspaceAuditEntry.objects.filter(workspace_id=self.ws_id))
        audit_actions = [a.action for a in audits]
        for expected in (
            "membership.invited",
            "membership.accepted",
            "membership.revoked",
        ):
            self.assertIn(expected, audit_actions)
        for audit in audits:
            serialized = json.dumps(audit.changed_fields)
            self.assertNotIn(self.invitee.email, serialized)
            self.assertNotIn(raw_token, serialized)

        events = list(Event.objects.filter(workspace_id=self.ws_id))
        event_types = [e.type for e in events]
        for expected in (
            "membership.invited",
            "membership.accepted",
            "membership.revoked",
        ):
            self.assertIn(expected, event_types)
        for event in events:
            serialized = json.dumps(event.data)
            self.assertNotIn(self.invitee.email, serialized)
            self.assertNotIn(raw_token, serialized)

    def test_expired_pending_auto_replaces_and_revoke_pending_suppresses(self):
        from uuid import UUID

        ws_uuid = UUID(self.ws_id)
        actor = StaffCredentialActor(
            credential_id=uuid4(),
            workspace_id=ws_uuid,
            scopes=frozenset({MEMBERSHIPS_READ, MEMBERSHIPS_WRITE}),
            source="127.0.0.1",
        )
        # Create via credential actor
        first = self.svc.create_invitation(
            actor,
            ws_uuid,
            email="newstaff@example.com",
            role="receptionist",
            idempotency_key="cred-inv-1",
        )
        inv_id = first.body["id"]

        # Simulate expiration past 7 days
        StaffInvitation.objects.filter(pk=inv_id).update(
            expires_at=timezone.now() - timedelta(hours=1),
            created_at=timezone.now() - timedelta(days=8),
        )
        # Re-invite auto-expires stale pending row and creates a fresh one
        second = self.svc.create_invitation(
            actor,
            ws_uuid,
            email="newstaff@example.com",
            role="provider",
            idempotency_key="cred-inv-2",
        )
        self.assertNotEqual(second.body["id"], inv_id)
        stale = StaffInvitation.objects.get(pk=inv_id)
        self.assertEqual(stale.status, "expired")
        self.assertEqual(stale.encrypted_token, "")
        self.assertEqual(stale.delivery_state, "suppressed")

        # Revoking pending suppresses delivery and wipes token
        revoked = self.svc.revoke_invitation(
            actor, ws_uuid, UUID(second.body["id"]), idempotency_key="cred-rev-1"
        )
        self.assertEqual(revoked.body["status"], "revoked")
        self.assertEqual(revoked.body["delivery_state"], "suppressed")
        self.assertEqual(StaffInvitation.objects.get(pk=second.body["id"]).encrypted_token, "")

        # Idempotency key reuse with different payload -> IdempotencyKeyReused
        with self.assertRaises(IdempotencyKeyReused):
            self.svc.create_invitation(
                actor,
                ws_uuid,
                email="other@example.com",
                role="provider",
                idempotency_key="cred-inv-2",
            )

        # Cross-tenant credential actor -> StaffNotFound
        with self.assertRaises(StaffNotFound):
            self.svc.list_memberships(actor, UUID(self.other_ws_id))

    def test_bearer_credential_scopes_end_to_end(self):
        issued = credential_management().issue_credential(
            self.owner_token,
            self.ws_id,
            "127.0.0.1",
            label="Team Key",
            scopes=[MEMBERSHIPS_READ, MEMBERSHIPS_WRITE],
            key="cred-issue-team",
            request_id=None,
        )
        secret = issued.secret
        client = Client()
        with self._patch_svc():
            resp = client.get(
                "/v1/memberships",
                headers={"Authorization": f"Bearer {secret}"},
                secure=True,
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(len(resp.json()["results"]), 1)

    def test_rate_limit_rejection_returns_429(self):
        owner_client, owner_csrf = _csrf_client(self.owner_token)
        denied_svc = _staff_service(admission=_DenyStaffAdmission())
        with self._patch_svc(denied_svc):
            resp = owner_client.post(
                "/v1/staff_invitations",
                data=json.dumps({"email": "rl@example.com", "role": "receptionist"}),
                content_type="application/json",
                headers={
                    "Modora-Workspace": self.ws_id,
                    "X-CSRFToken": owner_csrf,
                    "Idempotency-Key": "rl-1",
                },
            )
            self.assertEqual(resp.status_code, 429)
            self.assertEqual(resp["Retry-After"], "30")
