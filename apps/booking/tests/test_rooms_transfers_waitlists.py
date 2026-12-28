"""Integration coverage for P13.03 mutations."""

from datetime import timedelta

from django.test import Client, TestCase
from django.utils import timezone

from apps.booking.models import Appointment, AppointmentWaitlistEntry
from apps.booking.tests.test_reservations import BROWSER, ReservationFixture
from apps.catalog.models import BookableResource
from apps.integrations.models import Event
from apps.workspaces.models import WorkspaceAuditEntry, WorkspaceEntitlement


@BROWSER
class OrganizationCoordinationTests(ReservationFixture, TestCase):
    def test_inactive_location_keeps_waitlist_history_and_allows_cancel(self):
        body = {
            "customer_id": str(self.customer.pk),
            "service_id": str(self.offering.pk),
            "location_id": str(self.location.pk),
            "preferred_start": self.start.isoformat(),
            "preferred_end": (self.start + timedelta(days=1)).isoformat(),
        }
        first = self.manage("post", "/v1/appointment_waitlist", data=body)
        second = self.manage("post", "/v1/appointment_waitlist", data=body)
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(second.status_code, 201, second.content)
        self.location.is_active = False
        self.location.save(update_fields=["is_active"])
        self.assertEqual(
            self.manage("get", f"/v1/appointment_waitlist/{first.json()['id']}").status_code, 200
        )
        self.assertEqual(len(self.manage("get", "/v1/appointment_waitlist").json()["results"]), 2)
        cancelled = self.manage(
            "post",
            f"/v1/appointment_waitlist/{first.json()['id']}/cancel",
            data={},
            HTTP_IF_MATCH='"v1"',
        )
        self.assertEqual(cancelled.status_code, 200, cancelled.content)
        promoted = self.manage(
            "post",
            f"/v1/appointment_waitlist/{second.json()['id']}/promote",
            data={"provider_id": str(self.provider.pk), "starts_at": self.start.isoformat()},
            HTTP_IF_MATCH='"v1"',
        )
        self.assertEqual(promoted.status_code, 404, promoted.content)
        self.assertEqual(
            self.manage("post", "/v1/appointment_waitlist", data=body).status_code, 404
        )

    def test_promotion_replay_rechecks_resource_entitlement(self):
        entitlement = WorkspaceEntitlement.objects.create(
            workspace_id=self.workspace, module_code="resource_management", is_enabled=True
        )
        now = timezone.now()
        room = BookableResource.objects.create(
            workspace_id=self.workspace,
            location=self.location,
            code="room",
            resource_type="room",
            name={"en": "Room"},
            status="active",
            created_at=now,
            updated_at=now,
        )
        body = {
            "customer_id": str(self.customer.pk),
            "service_id": str(self.offering.pk),
            "location_id": str(self.location.pk),
            "preferred_start": self.start.isoformat(),
            "preferred_end": (self.start + timedelta(days=1)).isoformat(),
        }
        created = self.manage("post", "/v1/appointment_waitlist", data=body)
        self.assertEqual(created.status_code, 201, created.content)
        path = f"/v1/appointment_waitlist/{created.json()['id']}/promote"
        promotion = {
            "provider_id": str(self.provider.pk),
            "starts_at": self.start.isoformat(),
            "resource_ids": [str(room.pk)],
        }
        first = self.manage(
            "post", path, data=promotion, HTTP_IF_MATCH='"v1"', key="resource-replay"
        )
        self.assertEqual(first.status_code, 200, first.content)
        entitlement.is_enabled = False
        entitlement.save(update_fields=["is_enabled"])
        replay = self.manage(
            "post", path, data=promotion, HTTP_IF_MATCH='"v1"', key="resource-replay"
        )
        self.assertEqual(replay.status_code, 403, replay.content)

    def test_transfer_and_replay(self):
        original = self.reserve()
        self.assertEqual(original.status_code, 201, original.content)
        appointment_id = original.json()["id"]
        destination = self.create_second_location()
        body = {
            "provider_id": str(self.provider.pk),
            "location_id": str(destination.pk),
            "starts_at": (self.start + timedelta(minutes=30)).isoformat(),
        }
        path = f"/v1/appointments/{appointment_id}/transfer"
        first = self.manage("post", path, data=body, key="transfer-key")
        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(first.json()["location_id"], str(destination.pk))
        self.assertIn("occupied_start", first.json())
        self.assertIn("occupied_end", first.json())
        replay = self.manage("post", path, data=body, key="transfer-key")
        self.assertEqual(replay.status_code, 200, replay.content)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        mismatch = self.manage(
            "post",
            path,
            data={**body, "starts_at": (self.start + timedelta(minutes=45)).isoformat()},
            key="transfer-key",
        )
        self.assertEqual(mismatch.status_code, 409)
        self.assertEqual(mismatch.json()["code"], "idempotency_key_reused")
        self.assertEqual(
            Event.objects.filter(
                workspace_id=self.workspace, type="appointment.transferred"
            ).count(),
            1,
        )
        event = Event.objects.get(workspace_id=self.workspace, type="appointment.transferred")
        audit = WorkspaceAuditEntry.objects.get(
            workspace_id=self.workspace, action="appointment.transferred"
        )
        for secret in ("full_name", "customer_name", "email", "phone", "notes"):
            self.assertNotIn(secret, event.data)
            self.assertNotIn(secret, audit.changed_fields)

    def test_waitlist_conflict_rollback_then_promote_and_cancel(self):
        original = self.reserve()
        self.assertEqual(original.status_code, 201, original.content)
        body = {
            "customer_id": str(self.customer.pk),
            "service_id": str(self.offering.pk),
            "location_id": str(self.location.pk),
            "preferred_start": self.start.isoformat(),
            "preferred_end": (self.start + timedelta(days=1)).isoformat(),
        }
        created = self.manage("post", "/v1/appointment_waitlist", data=body, key="waitlist-one")
        self.assertEqual(created.status_code, 201, created.content)
        entry_id = created.json()["id"]
        path = f"/v1/appointment_waitlist/{entry_id}/promote"
        promotion = {"provider_id": str(self.provider.pk), "starts_at": self.start.isoformat()}
        conflict = self.manage(
            "post", path, data=promotion, HTTP_IF_MATCH='"v1"', key="failed-promotion"
        )
        self.assertEqual(conflict.status_code, 409, conflict.content)
        self.assertEqual(AppointmentWaitlistEntry.objects.get(pk=entry_id).status, "waiting")
        self.assertEqual(Appointment.objects.filter(workspace_id=self.workspace).count(), 1)
        promotion["starts_at"] = (self.start + timedelta(minutes=30)).isoformat()
        success = self.manage(
            "post", path, data=promotion, HTTP_IF_MATCH='"v1"', key="success-promotion"
        )
        self.assertEqual(success.status_code, 200, success.content)
        self.assertEqual(success.json()["entry"]["status"], "promoted")
        self.assertEqual(success["ETag"], '"v2"')
        event = (
            Event.objects.filter(workspace_id=self.workspace, type="waitlist.updated")
            .order_by("-occurred_at")
            .first()
        )
        self.assertIsNotNone(event)
        self.assertEqual(event.data["action"], "promoted")
        self.assertNotIn("customer_id", event.data)
        second = self.manage("post", "/v1/appointment_waitlist", data=body, key="waitlist-two")
        self.assertEqual(second.status_code, 201, second.content)
        cancel = self.manage(
            "post",
            f"/v1/appointment_waitlist/{second.json()['id']}/cancel",
            data={},
            HTTP_IF_MATCH='"v1"',
        )
        self.assertEqual(cancel.status_code, 200, cancel.content)
        self.assertEqual(cancel.json()["status"], "cancelled")

    def test_bearer_waitlist_scope_and_version_preconditions(self):
        credential = self.issue(scopes=["appointments:read", "appointments:write"]).json()["secret"]
        client = Client()
        headers = {"HTTP_AUTHORIZATION": "Bearer " + credential}
        body = {
            "customer_id": str(self.customer.pk),
            "service_id": str(self.offering.pk),
            "location_id": str(self.location.pk),
            "preferred_start": self.start.isoformat(),
            "preferred_end": (self.start + timedelta(days=1)).isoformat(),
        }
        created = client.post(
            "/v1/appointment_waitlist",
            body,
            content_type="application/json",
            secure=True,
            **headers,
        )
        self.assertEqual(created.status_code, 201, created.content)
        entry_id = created.json()["id"]
        listing = client.get(
            f"/v1/appointment_waitlist?status=waiting&location_id={self.location.pk}",
            secure=True,
            **headers,
        )
        self.assertEqual(listing.status_code, 200, listing.content)
        self.assertEqual([row["id"] for row in listing.json()["results"]], [entry_id])
        path = f"/v1/appointment_waitlist/{entry_id}/cancel"
        missing = client.post(path, {}, content_type="application/json", secure=True, **headers)
        self.assertEqual(missing.status_code, 428, missing.content)
        stale = client.post(
            path, {}, content_type="application/json", secure=True, HTTP_IF_MATCH='"v9"', **headers
        )
        self.assertEqual(stale.status_code, 412, stale.content)
        success = client.post(
            path, {}, content_type="application/json", secure=True, HTTP_IF_MATCH='"v1"', **headers
        )
        self.assertEqual(success.status_code, 200, success.content)
        self.assertEqual(success.json()["status"], "cancelled")
        read_only = self.issue(
            scopes=["appointments:read"], label="Read only", key="readonly"
        ).json()["secret"]
        forbidden = client.post(
            "/v1/appointment_waitlist",
            body,
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION="Bearer " + read_only,
        )
        self.assertEqual(forbidden.status_code, 403, forbidden.content)

    def test_bearer_transfer(self):
        original = self.reserve()
        self.assertEqual(original.status_code, 201, original.content)
        destination = self.create_second_location()
        secret = self.issue(scopes=["appointments:write"]).json()["secret"]
        response = Client().post(
            f"/v1/appointments/{original.json()['id']}/transfer",
            {
                "provider_id": str(self.provider.pk),
                "location_id": str(destination.pk),
                "starts_at": (self.start + timedelta(minutes=30)).isoformat(),
            },
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION="Bearer " + secret,
            HTTP_IDEMPOTENCY_KEY="bearer-transfer",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["location_id"], str(destination.pk))

    def test_bearer_waitlist_promotion(self):
        secret = self.issue(scopes=["appointments:read", "appointments:write"]).json()["secret"]
        client = Client()
        headers = {"HTTP_AUTHORIZATION": "Bearer " + secret}
        created = client.post(
            "/v1/appointment_waitlist",
            {
                "customer_id": str(self.customer.pk),
                "service_id": str(self.offering.pk),
                "location_id": str(self.location.pk),
                "preferred_start": self.start.isoformat(),
                "preferred_end": (self.start + timedelta(days=1)).isoformat(),
            },
            content_type="application/json",
            secure=True,
            **headers,
        )
        self.assertEqual(created.status_code, 201, created.content)
        promoted = client.post(
            f"/v1/appointment_waitlist/{created.json()['id']}/promote",
            {"provider_id": str(self.provider.pk), "starts_at": self.start.isoformat()},
            content_type="application/json",
            secure=True,
            HTTP_IF_MATCH='"v1"',
            **headers,
        )
        self.assertEqual(promoted.status_code, 200, promoted.content)
        self.assertEqual(promoted.json()["entry"]["status"], "promoted")
