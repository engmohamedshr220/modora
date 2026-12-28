"""Real PostgreSQL TransactionTestCase oversell-prevention & concurrency tests for P8.02."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, timedelta
from threading import Barrier
from uuid import UUID, uuid4

from django.db import close_old_connections
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.booking.models import CapacityBooking, Occurrence
from apps.catalog.models import Location, Service
from apps.customers.models import Customer
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.application.entitlements import grant_capacity_booking
from apps.workspaces.models import WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
HOLDS_URL = "/v1/capacity_bookings"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class CapacityHoldConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Concurrent Holds", "en", "key", "local", str(uuid4()))
            .body["id"]
        )
        grant_capacity_booking(self.workspace_id)
        now = timezone.now()
        self.cap_service = Service.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Group Dive"},
            description={},
            booking_model="capacity",
            duration_minutes=90,
            price_amount=None,
            currency="EGP",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.loc = Location.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Sharm Pier"},
            kind="physical",
            time_zone="UTC",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.customer = Customer.objects.create(
            workspace_id=self.workspace_id,
            full_name="Karim Adel",
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        self.future_start = (
            (timezone.now() + timedelta(days=15)).replace(microsecond=0).astimezone(UTC)
        )
        self.occurrence = Occurrence.objects.create(
            workspace_id=self.workspace_id,
            service_id=self.cap_service.id,
            location_id=self.loc.id,
            time_zone="UTC",
            starts_at=self.future_start,
            ends_at=self.future_start + timedelta(hours=2),
            total_capacity=5,
            reserved_quantity=0,
            status="scheduled",
            is_public=True,
            version=1,
            created_at=now,
            updated_at=now,
        )

    def _issue_write_credential(self):
        result = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="cap-hold-write",
            scopes=["capacity:write"],
            key=f"key-{uuid4()}",
            request_id=str(uuid4()),
        )
        return result.secret, str(result.metadata.id)

    def _bearer_post(self, data, bearer, idempotency_key):
        client = Client(enforce_csrf_checks=True)
        return client.post(
            HOLDS_URL,
            data=data,
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION=f"Bearer {bearer}",
            HTTP_IDEMPOTENCY_KEY=idempotency_key,
        )

    def test_concurrent_holds_cannot_oversell_final_seats(self):
        tok, _ = self._issue_write_credential()
        payload = {
            "occurrence_id": str(self.occurrence.id),
            "customer_id": str(self.customer.id),
            "quantity": 2,
        }
        barrier = Barrier(4)

        def worker(idx):
            close_old_connections()
            barrier.wait()
            try:
                resp = self._bearer_post(payload, tok, f"oversell-{idx}")
                return resp.status_code, resp.json().get("code")
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(worker, range(4)))

        created = [o for o in outcomes if o[0] == 201]
        exhausted = [o for o in outcomes if o[0] == 409 and o[1] == "capacity_exhausted"]
        self.assertEqual(len(created), 2)
        self.assertEqual(len(exhausted), 2)

        self.occurrence.refresh_from_db()
        self.assertEqual(self.occurrence.reserved_quantity, 4)
        self.assertEqual(
            CapacityBooking.objects.filter(workspace_id=self.workspace_id).count(),
            2,
        )
        self.assertEqual(
            Event.objects.filter(
                workspace_id=self.workspace_id, type="capacity_booking.held"
            ).count(),
            2,
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action="capacity_booking.held"
            ).count(),
            2,
        )

    def test_concurrent_same_key_idempotent_retry(self):
        tok, _ = self._issue_write_credential()
        payload = {
            "occurrence_id": str(self.occurrence.id),
            "customer_id": str(self.customer.id),
            "quantity": 2,
        }
        barrier = Barrier(3)

        def worker(_):
            close_old_connections()
            barrier.wait()
            try:
                resp = self._bearer_post(payload, tok, "same-hold-key")
                return resp.status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=3) as pool:
            statuses = list(pool.map(worker, range(3)))

        self.assertIn(201, statuses)
        self.assertTrue(all(code in (201, 409) for code in statuses))
        self.occurrence.refresh_from_db()
        self.assertEqual(self.occurrence.reserved_quantity, 2)
        self.assertEqual(
            CapacityBooking.objects.filter(workspace_id=self.workspace_id).count(),
            1,
        )
        self.assertEqual(
            Event.objects.filter(
                workspace_id=self.workspace_id, type="capacity_booking.held"
            ).count(),
            1,
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action="capacity_booking.held"
            ).count(),
            1,
        )

        replay = self._bearer_post(payload, tok, "same-hold-key")
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay["Idempotent-Replayed"], "true")

    def test_credential_revocation_blocks_replay(self):
        tok, cred_id = self._issue_write_credential()
        payload = {
            "occurrence_id": str(self.occurrence.id),
            "customer_id": str(self.customer.id),
            "quantity": 2,
        }
        first = self._bearer_post(payload, tok, "revoke-hold-key")
        self.assertEqual(first.status_code, 201)

        credential_management().revoke_credential(
            self.token, UUID(self.workspace_id), UUID(cred_id), "local", request_id=str(uuid4())
        )
        replay = self._bearer_post(payload, tok, "revoke-hold-key")
        self.assertEqual(replay.status_code, 401)
