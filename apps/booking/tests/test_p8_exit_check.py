"""P8 Exit Check: Event / Training Session end-to-end & final-seat oversell prevention."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, timedelta
from threading import Barrier
from uuid import uuid4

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
OCCURRENCES_URL = "/v1/occurrences"
HOLDS_URL = "/v1/capacity_bookings"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class P8ExitCheckTests(TransactionTestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Modora Training Academy", "en", "key", "local", str(uuid4()))
            .body["id"]
        )
        grant_capacity_booking(self.workspace_id)
        now = timezone.now()
        self.cap_service = Service.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Python Workshop", "ar": "ورشة بايثون"},
            description={},
            booking_model="capacity",
            duration_minutes=120,
            price_amount=None,
            currency="EGP",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.loc = Location.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Downtown Lab", "ar": "معمل وسط البلد"},
            kind="physical",
            time_zone="Africa/Cairo",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.customer = Customer.objects.create(
            workspace_id=self.workspace_id,
            full_name="Omar Training",
            email="omar@example.test",
            phone="+201000000009",
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        self.future_start = (
            (timezone.now() + timedelta(days=7)).replace(microsecond=0).astimezone(UTC)
        )

    def _session_post(self, url, data, *, idempotency_key=None):
        client = Client(enforce_csrf_checks=True)
        client.cookies["modora_session"] = self.token
        csrf = client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        headers = {
            "HTTP_MODORA_WORKSPACE": self.workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": csrf,
        }
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        return client.post(url, data=data, content_type="application/json", **headers)

    def _issue_credential(self, scopes):
        result = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label=f"p8-exit-{uuid4().hex[:6]}",
            scopes=scopes,
            key=f"key-{uuid4()}",
            request_id=str(uuid4()),
        )
        return result.secret

    def test_event_training_session_exit_workflow(self):
        write_tok = self._issue_credential(["capacity:write"])

        # 1. Create a 5-seat training session via Dashboard Session
        occ_resp = self._session_post(
            OCCURRENCES_URL,
            {
                "service_id": str(self.cap_service.id),
                "location_id": str(self.loc.id),
                "starts_at": self.future_start.isoformat().replace("+00:00", "Z"),
                "total_capacity": 5,
                "code": "py-101",
            },
            idempotency_key="exit-occ-1",
        )
        self.assertEqual(occ_resp.status_code, 201)
        occ_id = occ_resp.json()["id"]

        # 2. Confirm 2 seats -> 3 seats remain
        h1 = self._session_post(
            HOLDS_URL,
            {"occurrence_id": occ_id, "customer_id": str(self.customer.id), "quantity": 2},
            idempotency_key="exit-hold-1",
        ).json()
        self.assertEqual(self._session_post(f"{HOLDS_URL}/{h1['id']}/confirm", {}).status_code, 200)

        # 3. 5 concurrent requests (Session + Bearer) contend for 2 seats each when 3 remain
        #    -> EXACTLY 1 winner (201), 4 losers (409 capacity_exhausted), reserved == 4 <= 5
        barrier = Barrier(5)

        def contender(idx):
            close_old_connections()
            barrier.wait()
            try:
                if idx == 0:
                    resp = self._session_post(
                        HOLDS_URL,
                        {
                            "occurrence_id": occ_id,
                            "customer_id": str(self.customer.id),
                            "quantity": 2,
                        },
                        idempotency_key=f"race-final-{idx}",
                    )
                else:
                    client = Client(enforce_csrf_checks=True)
                    resp = client.post(
                        HOLDS_URL,
                        data={
                            "occurrence_id": occ_id,
                            "customer_id": str(self.customer.id),
                            "quantity": 2,
                        },
                        content_type="application/json",
                        secure=True,
                        HTTP_AUTHORIZATION=f"Bearer {write_tok}",
                        HTTP_IDEMPOTENCY_KEY=f"race-final-{idx}",
                    )
                return resp.status_code, resp.json().get("code"), resp.json().get("id")
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=5) as pool:
            outcomes = list(pool.map(contender, range(5)))

        winners = [o for o in outcomes if o[0] == 201]
        losers = [o for o in outcomes if o[0] == 409 and o[1] == "capacity_exhausted"]
        self.assertEqual(len(winners), 1)
        self.assertEqual(len(losers), 4)
        winner_id = winners[0][2]

        occ = Occurrence.objects.get(pk=occ_id)
        self.assertEqual(occ.reserved_quantity, 4)

        # 4. Expire the winning hold -> seats released -> re-book 3 seats and confirm -> cancel
        past = timezone.now() - timedelta(minutes=1)
        CapacityBooking.objects.filter(pk=winner_id).update(
            created_at=past - timedelta(minutes=15),
            hold_expires_at=past,
        )
        self.assertEqual(capacity_hold_expiry_service().sweep(), 1)
        occ.refresh_from_db()
        self.assertEqual(occ.reserved_quantity, 2)

        final_hold = self._session_post(
            HOLDS_URL,
            {"occurrence_id": occ_id, "customer_id": str(self.customer.id), "quantity": 3},
            idempotency_key="exit-final-rebook",
        )
        self.assertEqual(final_hold.status_code, 201)
        final_id = final_hold.json()["id"]
        self.assertEqual(self._session_post(f"{HOLDS_URL}/{final_id}/confirm", {}).status_code, 200)
        occ.refresh_from_db()
        self.assertEqual(occ.reserved_quantity, 5)

        self.assertEqual(self._session_post(f"{HOLDS_URL}/{final_id}/cancel", {}).status_code, 200)
        occ.refresh_from_db()
        self.assertEqual(occ.reserved_quantity, 2)

        # 5. Verify complete PII-free event & audit family
        event_types = set(
            Event.objects.filter(workspace_id=self.workspace_id).values_list("type", flat=True)
        )
        for expected in (
            "occurrence.created",
            "capacity_booking.held",
            "capacity_booking.confirmed",
            "capacity_booking.expired",
            "capacity_booking.cancelled",
        ):
            self.assertIn(expected, event_types)
        for ev in Event.objects.filter(workspace_id=self.workspace_id):
            for forbidden in ("email", "phone", "full_name", "customer_name", "notes"):
                self.assertNotIn(forbidden, ev.data)
        self.assertTrue(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action="capacity_booking.expired"
            ).exists()
        )
