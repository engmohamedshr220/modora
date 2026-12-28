"""Real PostgreSQL TransactionTestCase lifecycle concurrency tests for P8.03."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, timedelta
from threading import Barrier
from uuid import UUID, uuid4

from django.db import close_old_connections
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.booking.bootstrap import capacity_hold_expiry_service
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
class CapacityHoldLifecycleConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Lifecycle Races", "en", "key", "local", str(uuid4()))
            .body["id"]
        )
        grant_capacity_booking(self.workspace_id)
        now = timezone.now()
        self.cap_service = Service.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Workshop"},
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
            name={"en": "Room A"},
            kind="physical",
            time_zone="UTC",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.customer = Customer.objects.create(
            workspace_id=self.workspace_id,
            full_name="Salma Hassan",
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        self.future_start = (
            (timezone.now() + timedelta(days=10)).replace(microsecond=0).astimezone(UTC)
        )
        self.occurrence = Occurrence.objects.create(
            workspace_id=self.workspace_id,
            service_id=self.cap_service.id,
            location_id=self.loc.id,
            time_zone="UTC",
            starts_at=self.future_start,
            ends_at=self.future_start + timedelta(hours=2),
            total_capacity=10,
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
            label="cap-lc-write",
            scopes=["capacity:write"],
            key=f"key-{uuid4()}",
            request_id=str(uuid4()),
        )
        return result.secret, str(result.metadata.id)

    def _bearer_post(self, url, data, bearer, idempotency_key=None):
        client = Client(enforce_csrf_checks=True)
        headers = {"HTTP_AUTHORIZATION": f"Bearer {bearer}"}
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        return client.post(url, data=data, content_type="application/json", secure=True, **headers)

    def _create_hold(self, bearer, quantity=3):
        resp = self._bearer_post(
            HOLDS_URL,
            {
                "occurrence_id": str(self.occurrence.id),
                "customer_id": str(self.customer.id),
                "quantity": quantity,
            },
            bearer,
            idempotency_key=f"hold-{uuid4()}",
        )
        self.assertEqual(resp.status_code, 201)
        return resp.json()["id"]

    def test_double_cancel_race_on_confirmed_releases_once(self):
        tok, _ = self._issue_write_credential()
        hold_id = self._create_hold(tok, quantity=3)
        self.assertEqual(
            self._bearer_post(f"{HOLDS_URL}/{hold_id}/confirm", {}, tok).status_code, 200
        )

        barrier = Barrier(2)

        def worker(idx):
            close_old_connections()
            barrier.wait()
            try:
                return self._bearer_post(
                    f"{HOLDS_URL}/{hold_id}/cancel", {}, tok, idempotency_key=f"dbl-x-{idx}"
                ).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(worker, range(2)))

        self.assertEqual(statuses, [200, 409])
        self.occurrence.refresh_from_db()
        self.assertEqual(self.occurrence.reserved_quantity, 0)
        self.assertEqual(
            Event.objects.filter(
                workspace_id=self.workspace_id, type="capacity_booking.cancelled"
            ).count(),
            1,
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action="capacity_booking.cancelled"
            ).count(),
            1,
        )

    def test_confirm_vs_expiry_sweep_race(self):
        tok, _ = self._issue_write_credential()
        hold_id = self._create_hold(tok, quantity=3)
        past = timezone.now() - timedelta(seconds=1)
        CapacityBooking.objects.filter(pk=hold_id).update(
            created_at=past - timedelta(minutes=15),
            hold_expires_at=past,
        )
        barrier = Barrier(2)

        def confirm_worker():
            close_old_connections()
            barrier.wait()
            try:
                return self._bearer_post(f"{HOLDS_URL}/{hold_id}/confirm", {}, tok).status_code
            finally:
                close_old_connections()

        def sweep_worker():
            close_old_connections()
            barrier.wait()
            try:
                return capacity_hold_expiry_service().sweep()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_confirm = pool.submit(confirm_worker)
            f_sweep = pool.submit(sweep_worker)
            confirm_status = f_confirm.result()
            swept = f_sweep.result()

        self.assertEqual(confirm_status, 409)
        self.assertEqual(swept, 1)
        self.occurrence.refresh_from_db()
        self.assertEqual(self.occurrence.reserved_quantity, 0)
        self.assertEqual(CapacityBooking.objects.get(pk=hold_id).status, "expired")

    def test_confirm_vs_cancel_race_is_consistent(self):
        tok, _ = self._issue_write_credential()
        hold_id = self._create_hold(tok, quantity=4)
        barrier = Barrier(2)

        def worker(action):
            close_old_connections()
            barrier.wait()
            try:
                return self._bearer_post(f"{HOLDS_URL}/{hold_id}/{action}", {}, tok).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = dict(
                zip(["confirm", "cancel"], pool.map(worker, ["confirm", "cancel"]), strict=True)
            )

        booking = CapacityBooking.objects.get(pk=hold_id)
        self.occurrence.refresh_from_db()
        self.assertEqual(results["cancel"], 200)
        self.assertIn(results["confirm"], (200, 409))
        self.assertEqual(booking.status, "cancelled")
        self.assertEqual(self.occurrence.reserved_quantity, 0)

    def test_credential_revocation_blocks_confirm_replay(self):
        tok, cred_id = self._issue_write_credential()
        hold_id = self._create_hold(tok, quantity=2)
        first = self._bearer_post(
            f"{HOLDS_URL}/{hold_id}/confirm", {}, tok, idempotency_key="rev-confirm-1"
        )
        self.assertEqual(first.status_code, 200)

        credential_management().revoke_credential(
            self.token, UUID(self.workspace_id), UUID(cred_id), "local", request_id=str(uuid4())
        )
        replay = self._bearer_post(
            f"{HOLDS_URL}/{hold_id}/confirm", {}, tok, idempotency_key="rev-confirm-1"
        )
        self.assertEqual(replay.status_code, 401)

    def test_expiry_backlog_races_booking_confirmation_and_cancellation(self):
        token, _ = self._issue_write_credential()
        active_id = self._create_hold(token, quantity=2)
        now = timezone.now()
        self.occurrence.total_capacity = 103
        self.occurrence.reserved_quantity = 103
        self.occurrence.save(update_fields=["total_capacity", "reserved_quantity"])
        CapacityBooking.objects.bulk_create(
            [
                CapacityBooking(
                    workspace_id=self.workspace_id,
                    occurrence=self.occurrence,
                    customer_id=self.customer.id,
                    quantity=1,
                    source=CapacityBooking.Source.API,
                    hold_expires_at=now - timedelta(minutes=1),
                    created_at=now - timedelta(minutes=2),
                    updated_at=now - timedelta(minutes=2),
                )
                for _ in range(101)
            ]
        )
        barrier = Barrier(5)

        def worker(action):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                if action == "sweep":
                    return capacity_hold_expiry_service().sweep()
                if action in ("confirm", "cancel"):
                    return self._bearer_post(
                        f"{HOLDS_URL}/{active_id}/{action}", {}, token
                    ).status_code
                return self._bearer_post(
                    HOLDS_URL,
                    {
                        "occurrence_id": str(self.occurrence.id),
                        "customer_id": str(self.customer.id),
                        "quantity": 101,
                    },
                    token,
                    idempotency_key=action,
                ).status_code
            finally:
                close_old_connections()

        actions = ("sweep", "confirm", "cancel", "contender-one", "contender-two")
        with ThreadPoolExecutor(max_workers=len(actions)) as pool:
            outcomes = dict(zip(actions, pool.map(worker, actions), strict=True))
        self.assertCountEqual([outcomes["contender-one"], outcomes["contender-two"]], [201, 409])
        self.assertIn(outcomes["confirm"], (200, 409))
        self.assertEqual(outcomes["cancel"], 200)
        self.assertEqual(CapacityBooking.objects.get(pk=active_id).status, "cancelled")
        self.assertEqual(capacity_hold_expiry_service().sweep(), 0)
        self.occurrence.refresh_from_db()
        self.assertEqual(self.occurrence.reserved_quantity, 101)
        self.assertIsNone(self.occurrence.capacity_released_through)
        self.assertEqual(
            Event.objects.filter(
                workspace_id=self.workspace_id, type="capacity_booking.expired"
            ).count(),
            101,
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action="capacity_booking.expired"
            ).count(),
            101,
        )
