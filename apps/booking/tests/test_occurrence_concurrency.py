"""Real PostgreSQL TransactionTestCase concurrency tests for Occurrence (P8.01)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, timedelta
from threading import Barrier
from uuid import UUID, uuid4

from django.db import close_old_connections
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.booking.models import Occurrence
from apps.catalog.models import Location, Service
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.application.entitlements import grant_capacity_booking
from apps.workspaces.models import WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
OCCURRENCES_URL = "/v1/occurrences"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class OccurrenceConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Concurrent Ops", "en", "key", "local", str(uuid4()))
            .body["id"]
        )
        grant_capacity_booking(self.workspace_id)
        now = timezone.now()
        self.cap_service = Service.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Group Kayak"},
            description={},
            booking_model="capacity",
            duration_minutes=60,
            price_amount=None,
            currency="EGP",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.loc = Location.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Marina"},
            kind="physical",
            time_zone="UTC",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.future_start = (
            (timezone.now() + timedelta(days=20)).replace(microsecond=0).astimezone(UTC)
        )

    def _bearer_post(self, url, data, bearer, *, idempotency_key=None):
        client = Client(enforce_csrf_checks=True)
        headers = {"HTTP_AUTHORIZATION": f"Bearer {bearer}"}
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        return client.post(url, data=data, content_type="application/json", secure=True, **headers)

    def _bearer_patch(self, url, data, bearer, *, if_match):
        client = Client(enforce_csrf_checks=True)
        headers = {
            "HTTP_AUTHORIZATION": f"Bearer {bearer}",
            "HTTP_IF_MATCH": if_match,
        }
        return client.patch(url, data=data, content_type="application/json", secure=True, **headers)

    def _issue_write_credential(self):
        result = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="cap-write",
            scopes=["capacity:write"],
            key=f"key-{uuid4()}",
            request_id=str(uuid4()),
        )
        return result.secret, str(result.metadata.id)

    def test_concurrent_duplicate_code_creation(self):
        tok, _ = self._issue_write_credential()
        payload = {
            "service_id": str(self.cap_service.id),
            "location_id": str(self.loc.id),
            "starts_at": self.future_start.isoformat().replace("+00:00", "Z"),
            "total_capacity": 15,
            "code": "race-trip-1",
        }
        barrier = Barrier(2)

        def worker(idx):
            close_old_connections()
            barrier.wait()
            try:
                resp = self._bearer_post(
                    OCCURRENCES_URL, payload, tok, idempotency_key=f"race-key-{idx}"
                )
                return resp.status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(worker, range(2)))

        self.assertEqual(statuses, [201, 409])
        self.assertEqual(
            Occurrence.objects.filter(workspace_id=self.workspace_id, code="race-trip-1").count(),
            1,
        )
        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace_id, type="occurrence.created").count(),
            1,
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action="occurrence.created"
            ).count(),
            1,
        )

    def test_concurrent_stale_if_match_capacity_edits_and_lifecycle(self):
        tok, _ = self._issue_write_credential()
        created = self._bearer_post(
            OCCURRENCES_URL,
            {
                "service_id": str(self.cap_service.id),
                "location_id": str(self.loc.id),
                "starts_at": self.future_start.isoformat().replace("+00:00", "Z"),
                "total_capacity": 20,
            },
            tok,
        )
        self.assertEqual(created.status_code, 201)
        occ_id = created.json()["id"]
        barrier = Barrier(2)

        def patch_worker(cap):
            close_old_connections()
            barrier.wait()
            try:
                return self._bearer_patch(
                    f"{OCCURRENCES_URL}/{occ_id}",
                    {"total_capacity": cap},
                    tok,
                    if_match='"v1"',
                ).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(patch_worker, [25, 30]))

        self.assertEqual(statuses, [200, 412])
        occ = Occurrence.objects.get(pk=occ_id)
        self.assertEqual(occ.version, 2)
        self.assertIn(occ.total_capacity, (25, 30))
        self.assertEqual(
            Event.objects.filter(
                workspace_id=self.workspace_id, type="occurrence.capacity_changed"
            ).count(),
            1,
        )

        # Parallel close vs cancel
        barrier2 = Barrier(2)

        def action_worker(action):
            close_old_connections()
            barrier2.wait()
            try:
                return self._bearer_post(
                    f"{OCCURRENCES_URL}/{occ_id}/{action}", {}, tok
                ).status_code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            action_statuses = dict(
                zip(["close", "cancel"], pool.map(action_worker, ["close", "cancel"]), strict=True)
            )

        # Cancel always succeeds (from scheduled or closed); close may succeed before cancel or fail after cancel
        self.assertEqual(action_statuses["cancel"], 200)
        self.assertIn(action_statuses["close"], (200, 409))
        occ.refresh_from_db()
        self.assertEqual(occ.status, "cancelled")

    def test_concurrent_credential_revocation_blocks_replay(self):
        tok, cred_id = self._issue_write_credential()
        idem_key = f"revoke-replay-{uuid4()}"
        payload = {
            "service_id": str(self.cap_service.id),
            "location_id": str(self.loc.id),
            "starts_at": self.future_start.isoformat().replace("+00:00", "Z"),
            "total_capacity": 10,
        }
        first = self._bearer_post(OCCURRENCES_URL, payload, tok, idempotency_key=idem_key)
        self.assertEqual(first.status_code, 201)

        credential_management().revoke_credential(
            self.token, UUID(self.workspace_id), UUID(cred_id), "local", request_id=str(uuid4())
        )

        replay = self._bearer_post(OCCURRENCES_URL, payload, tok, idempotency_key=idem_key)
        self.assertEqual(replay.status_code, 401)
