"""Comprehensive PostgreSQL API, RBAC, ActorScope, O(1), event & audit tests for CapacityBooking (P8.02)."""

from __future__ import annotations

from datetime import UTC, timedelta
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, transaction
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.booking.bootstrap import capacity_hold_expiry_service
from apps.booking.models import CapacityBooking, Occurrence
from apps.catalog.models import Location, Service
from apps.customers.models import Customer
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event, IdempotencyRecord
from apps.workspaces.application.entitlements import grant_capacity_booking
from apps.workspaces.models import Branch, Department, Membership, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
HOLDS_URL = "/v1/capacity_bookings"
OCCURRENCES_URL = "/v1/occurrences"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class CapacityBookingApiTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Safari Holds", "en", "key", "local", str(uuid4()))
            .body["id"]
        )
        now = timezone.now()
        self.cap_service = Service.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Desert Safari", "ar": "سفاري صحراوية"},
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
        self.loc1 = Location.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Cairo Hub", "ar": "مركز القاهرة"},
            kind="physical",
            time_zone="Africa/Cairo",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.customer = Customer.objects.create(
            workspace_id=self.workspace_id,
            full_name="Nadia Mansour",
            email="nadia@example.test",
            phone="+201000000001",
            notes="VIP note should never leak",
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        self.inactive_customer = Customer.objects.create(
            workspace_id=self.workspace_id,
            full_name="Inactive Guest",
            is_active=False,
            created_at=now,
            updated_at=now,
        )
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token
        self.future_start = (
            (timezone.now() + timedelta(days=10)).replace(microsecond=0).astimezone(UTC)
        )
        self.occurrence = Occurrence.objects.create(
            workspace_id=self.workspace_id,
            service_id=self.cap_service.id,
            location_id=self.loc1.id,
            title={"en": "Morning Tour Secret Title"},
            time_zone="Africa/Cairo",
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

    def _csrf(self):
        return self.client.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def _issue_credential(self, scopes):
        result = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="cap-hold-cred",
            scopes=scopes,
            key=f"key-{uuid4()}",
            request_id=str(uuid4()),
        )
        return result.secret, str(result.metadata.id)

    def _post(
        self,
        url,
        data,
        *,
        token=None,
        bearer=None,
        workspace_id=None,
        idempotency_key=None,
        accept_language="en",
    ):
        headers = {"HTTP_ACCEPT_LANGUAGE": accept_language}
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        if bearer is not None:
            client = Client(enforce_csrf_checks=True)
            headers["HTTP_AUTHORIZATION"] = f"Bearer {bearer}"
            return client.post(
                url, data=data, content_type="application/json", secure=True, **headers
            )
        self.client.cookies["modora_session"] = token or self.token
        headers["HTTP_MODORA_WORKSPACE"] = workspace_id or self.workspace_id
        headers["HTTP_ORIGIN"] = ORIGIN
        headers["HTTP_X_CSRFTOKEN"] = self._csrf()
        return self.client.post(url, data=data, content_type="application/json", **headers)

    def _patch(self, url, data, *, if_match):
        self.client.cookies["modora_session"] = self.token
        return self.client.patch(
            url,
            data=data,
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=self._csrf(),
            HTTP_IF_MATCH=if_match,
        )

    def _get(
        self,
        url,
        *,
        token=None,
        bearer=None,
        workspace_id=None,
        accept_language="en",
    ):
        if bearer is not None:
            client = Client(enforce_csrf_checks=True)
            return client.get(
                url,
                secure=True,
                HTTP_AUTHORIZATION=f"Bearer {bearer}",
                HTTP_ACCEPT_LANGUAGE=accept_language,
            )
        self.client.cookies["modora_session"] = token or self.token
        return self.client.get(
            url,
            HTTP_MODORA_WORKSPACE=workspace_id or self.workspace_id,
            HTTP_ACCEPT_LANGUAGE=accept_language,
        )

    def _hold_payload(self, **overrides):
        base = {
            "occurrence_id": str(self.occurrence.id),
            "customer_id": str(self.customer.id),
            "quantity": 3,
        }
        base.update(overrides)
        return base

    def _seed_due_holds(self, count):
        now = timezone.now()
        self.occurrence.total_capacity = max(1, count) + self.occurrence.reserved_quantity
        self.occurrence.reserved_quantity += count
        self.occurrence.save(update_fields=["total_capacity", "reserved_quantity"])
        CapacityBooking.objects.bulk_create(
            [
                CapacityBooking(
                    workspace_id=self.workspace_id,
                    occurrence=self.occurrence,
                    customer_id=self.customer.id,
                    quantity=1,
                    source=CapacityBooking.Source.DASHBOARD,
                    hold_expires_at=now - timedelta(minutes=1),
                    created_at=now - timedelta(minutes=2),
                    updated_at=now - timedelta(minutes=2),
                )
                for _ in range(count)
            ]
        )

    def test_hold_admission_counts_all_due_seats_at_batch_boundaries(self):
        grant_capacity_booking(self.workspace_id)
        for count in (0, 1, 99, 100, 101, 351):
            with self.subTest(count=count), transaction.atomic():
                self.occurrence.refresh_from_db()
                self._seed_due_holds(count)
                response = self._post(
                    HOLDS_URL,
                    self._hold_payload(quantity=max(1, count)),
                    idempotency_key=f"expiry-boundary-{count}",
                )
                self.assertEqual(response.status_code, 201, response.json())
                self.assertEqual(response.json()["occurrence_reserved_quantity"], max(1, count))
                expired = CapacityBooking.objects.filter(
                    occurrence=self.occurrence, status=CapacityBooking.Status.EXPIRED
                )
                self.assertEqual(expired.count(), min(100, count))
                self.assertEqual(capacity_hold_expiry_service().sweep(), max(0, count - 100))
                self.assertEqual(capacity_hold_expiry_service().sweep(), 0)
                self.assertEqual(expired.count(), count)
                self.occurrence.refresh_from_db()
                self.assertEqual(self.occurrence.reserved_quantity, max(1, count))
                self.assertIsNone(self.occurrence.capacity_released_through)
                events = Event.objects.filter(
                    workspace_id=self.workspace_id, type="capacity_booking.expired"
                )
                audits = WorkspaceAuditEntry.objects.filter(
                    workspace_id=self.workspace_id, action="capacity_booking.expired"
                )
                self.assertCountEqual(
                    events.values_list("data__id", flat=True),
                    [str(booking_id) for booking_id in expired.values_list("id", flat=True)],
                )
                self.assertEqual(audits.count(), count)
                transaction.set_rollback(True)

    def test_failed_admission_commits_expiry_and_keeps_the_key_retryable(self):
        grant_capacity_booking(self.workspace_id)
        active = self._post(HOLDS_URL, self._hold_payload(quantity=2), idempotency_key="active")
        self.assertEqual(active.status_code, 201)
        self.occurrence.refresh_from_db()
        self._seed_due_holds(101)
        payload = self._hold_payload(quantity=102)

        rejected = self._post(HOLDS_URL, payload, idempotency_key="retry-after-cancel")
        self.assertEqual(rejected.status_code, 409)
        self.assertEqual(rejected.json()["code"], "capacity_exhausted")
        self.occurrence.refresh_from_db()
        self.assertEqual(self.occurrence.reserved_quantity, 2)
        self.assertEqual(
            CapacityBooking.objects.filter(
                occurrence=self.occurrence, status=CapacityBooking.Status.EXPIRED
            ).count(),
            100,
        )
        self.assertEqual(
            Event.objects.filter(
                workspace_id=self.workspace_id, type="capacity_booking.held"
            ).count(),
            1,
        )
        cancelled = self._post(f"{HOLDS_URL}/{active.json()['id']}/cancel", {})
        self.assertEqual(cancelled.status_code, 200)
        admitted = self._post(HOLDS_URL, payload, idempotency_key="retry-after-cancel")
        self.assertEqual(admitted.status_code, 201)
        self.assertEqual(admitted.json()["occurrence_reserved_quantity"], 102)
        self.assertEqual(
            Event.objects.filter(
                workspace_id=self.workspace_id, type="capacity_booking.expired"
            ).count(),
            101,
        )

    def test_unexpected_hold_failure_rolls_back_expiry_and_the_hold(self):
        grant_capacity_booking(self.workspace_id)
        self._seed_due_holds(101)
        payload = self._hold_payload(quantity=101)
        with patch(
            "apps.booking.application.capacity_bookings.record_capacity_booking_event",
            side_effect=RuntimeError("simulated outbox failure"),
        ):
            failed = self._post(HOLDS_URL, payload, idempotency_key="outbox-rollback")
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(failed.json()["code"], "internal_error")
        self.occurrence.refresh_from_db()
        self.assertEqual(self.occurrence.reserved_quantity, 101)
        self.assertIsNone(self.occurrence.capacity_released_through)
        self.assertEqual(
            CapacityBooking.objects.filter(
                occurrence=self.occurrence, status=CapacityBooking.Status.HELD
            ).count(),
            101,
        )
        self.assertFalse(
            Event.objects.filter(
                workspace_id=self.workspace_id, type="capacity_booking.expired"
            ).exists()
        )
        retry = self._post(HOLDS_URL, payload, idempotency_key="outbox-rollback")
        self.assertEqual(retry.status_code, 201)

    def test_authority_entitlement_and_rate_limit_before_validation(self):
        # Unentitled owner gets 403 entitlement_required even with missing Idempotency-Key and {}
        resp = self._post(HOLDS_URL, {})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()["code"], "entitlement_required")

        # Foreign user gets 404 (not 400 / 403)
        _, other_token, _ = make_account()
        self.assertEqual(self._post(HOLDS_URL, {}, token=other_token).status_code, 404)

        # Unauthenticated gets 401 (not 400)
        anon = Client(enforce_csrf_checks=True)
        csrf = anon.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        unauth = anon.post(
            HOLDS_URL,
            data={},
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(unauth.status_code, 401)

        # Session write rate limiting runs before Idempotency-Key / body validation
        grant_capacity_booking(self.workspace_id)
        with patch(
            "apps.catalog.infrastructure.rate_limits.ProviderAdmission.admit",
            return_value=type("D", (), {"allowed": False, "retry_after": 9})(),
        ) as mocked_admit:
            limited = self._post(HOLDS_URL, {})
            self.assertEqual(limited.status_code, 429)
            self.assertEqual(limited.json()["code"], "rate_limited")
            mocked_admit.assert_called_once()
            self.assertEqual(mocked_admit.call_args.args[0], "write")

    def test_hold_creation_clamping_idempotency_conflicts_and_pii_free_events(self):
        grant_capacity_booking(self.workspace_id)

        # Missing Idempotency-Key -> 400 validation_error
        missing_key = self._post(HOLDS_URL, self._hold_payload())
        self.assertEqual(missing_key.status_code, 400)
        self.assertEqual(missing_key.json()["errors"][0]["field"], "idempotency_key")

        # Inactive customer -> 400 validation_error (and zero idempotency records persisted)
        bad_cust = self._post(
            HOLDS_URL,
            self._hold_payload(customer_id=str(self.inactive_customer.id)),
            idempotency_key="bad-cust-key",
        )
        self.assertEqual(bad_cust.status_code, 400)
        self.assertEqual(bad_cust.json()["errors"][0]["field"], "customer_id")
        self.assertEqual(
            IdempotencyRecord.objects.filter(workspace_id=self.workspace_id).count(), 0
        )

        # Create hold of 3 with default 15m TTL
        created = self._post(HOLDS_URL, self._hold_payload(), idempotency_key="hold-1")
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created["ETag"], '"v1"')
        body = created.json()
        self.assertEqual(body["status"], "held")
        self.assertEqual(body["source"], "dashboard")
        self.assertEqual(body["quantity"], 3)
        self.assertEqual(body["customer_name"], "Nadia Mansour")
        self.assertEqual(body["occurrence_total_capacity"], 10)
        self.assertEqual(body["occurrence_reserved_quantity"], 3)
        self.assertEqual(body["occurrence_remaining_capacity"], 7)

        # Occurrence version incremented -> stale PATCH with "v1" returns 412
        self.assertEqual(
            self._patch(
                f"{OCCURRENCES_URL}/{self.occurrence.id}",
                {"total_capacity": 12},
                if_match='"v1"',
            ).status_code,
            412,
        )
        # Reducing total_capacity below reserved_quantity (3) fails with 409 conflict
        self.assertEqual(
            self._patch(
                f"{OCCURRENCES_URL}/{self.occurrence.id}",
                {"total_capacity": 2},
                if_match='"v2"',
            ).status_code,
            409,
        )
        # Cancelling occurrence with held seats fails with 409 invalid_state_transition
        self.assertEqual(
            self._post(f"{OCCURRENCES_URL}/{self.occurrence.id}/cancel", {}).status_code,
            409,
        )

        # Idempotent replay returns 201 + Idempotent-Replayed without double-incrementing seats
        replay = self._post(HOLDS_URL, self._hold_payload(), idempotency_key="hold-1")
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(replay.json()["id"], body["id"])
        self.occurrence.refresh_from_db()
        self.assertEqual(self.occurrence.reserved_quantity, 3)

        # Same key with different payload -> 409 idempotency_key_reused
        reused = self._post(
            HOLDS_URL,
            self._hold_payload(quantity=4),
            idempotency_key="hold-1",
        )
        self.assertEqual(reused.status_code, 409)
        self.assertEqual(reused.json()["code"], "idempotency_key_reused")

        # Repeat hold by same customer with distinct key succeeds
        second = self._post(
            HOLDS_URL,
            self._hold_payload(quantity=4),
            idempotency_key="hold-2",
        )
        self.assertEqual(second.status_code, 201)
        self.assertEqual(second.json()["occurrence_reserved_quantity"], 7)

        # Requesting 4 more seats when only 3 remain -> 409 capacity_exhausted (EN & AR)
        exhausted = self._post(
            HOLDS_URL,
            self._hold_payload(quantity=4),
            idempotency_key="hold-3",
            accept_language="ar",
        )
        self.assertEqual(exhausted.status_code, 409)
        self.assertEqual(exhausted.json()["code"], "capacity_exhausted")
        self.assertTrue(any("\u0600" <= ch <= "\u06ff" for ch in exhausted.json()["detail"]))

        # Verify PII-free event & audit
        ev = Event.objects.filter(workspace_id=self.workspace_id, type="capacity_booking.held").get(
            data__id=body["id"]
        )
        for forbidden in ("customer_name", "full_name", "email", "phone", "notes", "title"):
            self.assertNotIn(forbidden, ev.data)
        audit = WorkspaceAuditEntry.objects.filter(
            workspace_id=self.workspace_id, action="capacity_booking.held"
        ).get(changed_fields__capacity_booking_id=body["id"])
        for forbidden in ("customer_name", "full_name", "email", "phone", "notes", "title"):
            self.assertNotIn(forbidden, audit.changed_fields)

        # Near-future occurrence clamps hold_expires_at <= occurrence.starts_at
        now = timezone.now()
        soon_occ = Occurrence.objects.create(
            workspace_id=self.workspace_id,
            service_id=self.cap_service.id,
            location_id=self.loc1.id,
            time_zone="UTC",
            starts_at=now + timedelta(minutes=5),
            ends_at=now + timedelta(hours=1),
            total_capacity=5,
            reserved_quantity=0,
            status="scheduled",
            is_public=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        clamped = self._post(
            HOLDS_URL,
            self._hold_payload(occurrence_id=str(soon_occ.id), quantity=1, hold_ttl_minutes=60),
            idempotency_key="hold-clamp",
        )
        self.assertEqual(clamped.status_code, 201)
        self.assertEqual(clamped.json()["hold_expires_at"], clamped.json()["occurrence_starts_at"])

        # Closed occurrence rejects hold with 409 invalid_state_transition
        soon_occ.status = "closed"
        soon_occ.save(update_fields=["status"])
        closed_resp = self._post(
            HOLDS_URL,
            self._hold_payload(occurrence_id=str(soon_occ.id), quantity=1),
            idempotency_key="hold-closed",
        )
        self.assertEqual(closed_resp.status_code, 409)
        self.assertEqual(closed_resp.json()["code"], "invalid_state_transition")

    def test_bearer_dual_channel_and_actor_scope(self):
        grant_capacity_booking(self.workspace_id)
        read_tok, _ = self._issue_credential(["capacity:read"])
        write_tok, _ = self._issue_credential(["capacity:write"])
        other_tok, _ = self._issue_credential(["appointments:write"])

        self.assertEqual(self._get(HOLDS_URL, bearer=other_tok).status_code, 403)
        self.assertEqual(
            self._post(
                HOLDS_URL, self._hold_payload(), bearer=read_tok, idempotency_key="x"
            ).status_code,
            403,
        )
        self.assertEqual(self._get(HOLDS_URL, bearer=write_tok).status_code, 403)

        created = self._post(
            HOLDS_URL,
            self._hold_payload(quantity=2),
            bearer=write_tok,
            idempotency_key="api-hold-1",
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["source"], "api")
        hold_id = created.json()["id"]

        listed = self._get(HOLDS_URL, bearer=read_tok)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([item["id"] for item in listed.json()["results"]], [hold_id])

        # ActorScope isolation: branch-scoped staff can hold/read only in-scope occurrences
        now = timezone.now()
        branch1 = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Cairo"},
            code="cairo",
            status="active",
            created_at=now,
            updated_at=now,
        )
        dept1 = Department.objects.create(
            workspace_id=self.workspace_id,
            branch=branch1,
            name={"en": "Tours"},
            code="tours",
            status="active",
            created_at=now,
            updated_at=now,
        )
        in_scope_occ = Occurrence.objects.create(
            workspace_id=self.workspace_id,
            service_id=self.cap_service.id,
            location_id=self.loc1.id,
            branch_id=branch1.id,
            department_id=dept1.id,
            time_zone="UTC",
            starts_at=self.future_start + timedelta(days=1),
            ends_at=self.future_start + timedelta(days=1, hours=2),
            total_capacity=10,
            reserved_quantity=0,
            status="scheduled",
            is_public=True,
            version=1,
            created_at=now,
            updated_at=now,
        )
        staff_acc, staff_token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace_id,
            user=staff_acc,
            role="receptionist",
            status="active",
            branch=branch1,
            department=dept1,
        )
        # Out-of-scope occurrence -> 404 on hold create and booking read
        self.assertEqual(
            self._post(
                HOLDS_URL,
                self._hold_payload(quantity=1),
                token=staff_token,
                idempotency_key="staff-oos",
            ).status_code,
            404,
        )
        self.assertEqual(self._get(f"{HOLDS_URL}/{hold_id}", token=staff_token).status_code, 404)

        # In-scope occurrence -> 201 and visible in list
        staff_hold = self._post(
            HOLDS_URL,
            self._hold_payload(occurrence_id=str(in_scope_occ.id), quantity=2),
            token=staff_token,
            idempotency_key="staff-ok",
        )
        self.assertEqual(staff_hold.status_code, 201)
        staff_list = self._get(HOLDS_URL, token=staff_token)
        self.assertEqual(
            [item["id"] for item in staff_list.json()["results"]], [staff_hold.json()["id"]]
        )

        # Archived assigned branch fails closed with 404
        branch1.status = "archived"
        branch1.save(update_fields=["status"])
        self.assertEqual(self._get(HOLDS_URL, token=staff_token).status_code, 404)

    def test_o1_query_count_and_pagination_filters(self):
        grant_capacity_booking(self.workspace_id)
        now = timezone.now()
        self._post(HOLDS_URL, self._hold_payload(quantity=1), idempotency_key="q-1")
        with CaptureQueriesContext(connection) as ctx1:
            r1 = self._get(f"{HOLDS_URL}?limit=25")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(len(r1.json()["results"]), 1)

        # Add 14 more bookings across distinct customers & occurrences
        for i in range(14):
            cust = Customer.objects.create(
                workspace_id=self.workspace_id,
                full_name=f"Guest {i}",
                is_active=True,
                created_at=now,
                updated_at=now,
            )
            occ = Occurrence.objects.create(
                workspace_id=self.workspace_id,
                service_id=self.cap_service.id,
                location_id=self.loc1.id,
                time_zone="UTC",
                starts_at=self.future_start + timedelta(days=i + 1),
                ends_at=self.future_start + timedelta(days=i + 1, hours=2),
                total_capacity=5,
                reserved_quantity=1,
                status="scheduled",
                is_public=True,
                version=1,
                created_at=now + timedelta(seconds=i + 1),
                updated_at=now + timedelta(seconds=i + 1),
            )
            CapacityBooking.objects.create(
                workspace_id=self.workspace_id,
                occurrence=occ,
                customer_id=cust.id,
                quantity=1,
                status="held",
                source="dashboard",
                hold_expires_at=now + timedelta(minutes=15),
                version=1,
                created_at=now + timedelta(seconds=i + 1),
                updated_at=now + timedelta(seconds=i + 1),
            )

        with CaptureQueriesContext(connection) as ctx15:
            r15 = self._get(f"{HOLDS_URL}?limit=25")
        self.assertEqual(r15.status_code, 200)
        self.assertEqual(len(r15.json()["results"]), 15)
        self.assertEqual(len(ctx1.captured_queries), len(ctx15.captured_queries))

        # Pagination + filters
        p1 = self._get(f"{HOLDS_URL}?limit=5").json()
        self.assertEqual(len(p1["results"]), 5)
        self.assertIsNotNone(p1["next"])
        p2 = self._get(p1["next"].replace("http://testserver", "")).json()
        self.assertEqual(len(p2["results"]), 5)
        self.assertIsNotNone(p2["previous"])

        filtered = self._get(f"{HOLDS_URL}?occurrence_id={self.occurrence.id}&status=held").json()
        self.assertEqual(len(filtered["results"]), 1)

    def test_confirm_cancel_lazy_expiry_and_sweep(self):
        from apps.booking.domain.capacity_bookings import SYSTEM_ACTOR_ID
        from apps.booking.tasks import sweep_expired_capacity_holds

        grant_capacity_booking(self.workspace_id)

        # 1. Confirm active hold: seats retained (not double-counted), version incremented
        h1 = self._post(HOLDS_URL, self._hold_payload(quantity=3), idempotency_key="lc-1").json()
        c1 = self._post(
            f"{HOLDS_URL}/{h1['id']}/confirm",
            {},
            idempotency_key="lc-confirm-1",
        )
        self.assertEqual(c1.status_code, 200)
        self.assertEqual(c1["ETag"], '"v2"')
        self.assertEqual(c1.json()["status"], "confirmed")
        self.assertEqual(c1.json()["occurrence_reserved_quantity"], 3)
        self.assertIsNotNone(c1.json()["confirmed_at"])

        # Idempotent replay on confirm
        c1_replay = self._post(
            f"{HOLDS_URL}/{h1['id']}/confirm",
            {},
            idempotency_key="lc-confirm-1",
        )
        self.assertEqual(c1_replay.status_code, 200)
        self.assertEqual(c1_replay["Idempotent-Replayed"], "true")

        # Confirming already-confirmed -> 409 with booking-transition copy
        dup_confirm = self._post(f"{HOLDS_URL}/{h1['id']}/confirm", {})
        self.assertEqual(dup_confirm.status_code, 409)
        self.assertEqual(dup_confirm.json()["code"], "invalid_state_transition")
        self.assertEqual(
            dup_confirm.json()["detail"],
            "This capacity booking cannot transition from its current status.",
        )

        # Single HTTP confirm/cancel calls ProviderAdmission.admit("write", ...) exactly once
        with patch(
            "apps.catalog.infrastructure.rate_limits.ProviderAdmission.admit",
            return_value=type("D", (), {"allowed": True, "retry_after": 0})(),
        ) as mocked_admit:
            self.assertEqual(self._post(f"{HOLDS_URL}/{h1['id']}/confirm", {}).status_code, 409)
            self.assertEqual(mocked_admit.call_count, 1)
            self.assertEqual(mocked_admit.call_args.args[0], "write")

        # "v0" If-Match returns 400 validation_error (not 412)
        client = Client(enforce_csrf_checks=True)
        client.cookies["modora_session"] = self.token
        v0_resp = client.post(
            f"{HOLDS_URL}/{h1['id']}/cancel",
            data={},
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=client.get("/v1/identity/sessions/csrf").json()["csrf_token"],
            HTTP_IF_MATCH='"v0"',
        )
        self.assertEqual(v0_resp.status_code, 400)
        self.assertEqual(v0_resp.json()["errors"][0]["field"], "if_match")

        # Stale If-Match on cancel -> 412
        stale = client.post(
            f"{HOLDS_URL}/{h1['id']}/cancel",
            data={},
            content_type="application/json",
            HTTP_MODORA_WORKSPACE=self.workspace_id,
            HTTP_ORIGIN=ORIGIN,
            HTTP_X_CSRFTOKEN=client.get("/v1/identity/sessions/csrf").json()["csrf_token"],
            HTTP_IF_MATCH='"v1"',
        )
        self.assertEqual(stale.status_code, 412)

        # Cancel confirmed booking releases seats once and consumes exactly one write token
        with patch(
            "apps.catalog.infrastructure.rate_limits.ProviderAdmission.admit",
            return_value=type("D", (), {"allowed": True, "retry_after": 0})(),
        ) as mocked_admit:
            x1 = self._post(f"{HOLDS_URL}/{h1['id']}/cancel", {})
            self.assertEqual(x1.status_code, 200)
            self.assertEqual(mocked_admit.call_count, 1)
            self.assertEqual(mocked_admit.call_args.args[0], "write")
        self.assertEqual(x1.json()["status"], "cancelled")
        self.assertEqual(x1.json()["occurrence_reserved_quantity"], 0)
        dup_cancel = self._post(f"{HOLDS_URL}/{h1['id']}/cancel", {}, accept_language="ar")
        self.assertEqual(dup_cancel.status_code, 409)
        self.assertEqual(
            dup_cancel.json()["detail"],
            "لا يمكن تغيير حالة حجز السعة هذا من حالته الحالية.",
        )

        # 2. Release active hold restores seats
        h2 = self._post(HOLDS_URL, self._hold_payload(quantity=4), idempotency_key="lc-2").json()
        x2 = self._post(f"{HOLDS_URL}/{h2['id']}/cancel", {})
        self.assertEqual(x2.status_code, 200)
        self.assertEqual(x2.json()["occurrence_reserved_quantity"], 0)

        # 3. Past-due hold cannot be confirmed/cancelled, expires lazily on create_hold
        h3 = self._post(HOLDS_URL, self._hold_payload(quantity=8), idempotency_key="lc-3").json()
        past = timezone.now() - timedelta(minutes=2)
        CapacityBooking.objects.filter(pk=h3["id"]).update(
            created_at=past - timedelta(minutes=15),
            hold_expires_at=past,
        )
        self.assertEqual(self._post(f"{HOLDS_URL}/{h3['id']}/confirm", {}).status_code, 409)
        self.assertEqual(self._post(f"{HOLDS_URL}/{h3['id']}/cancel", {}).status_code, 409)

        # GET read MUST NOT expire or emit events
        before_exp_events = Event.objects.filter(
            workspace_id=self.workspace_id, type="capacity_booking.expired"
        ).count()
        self.assertEqual(self._get(f"{HOLDS_URL}/{h3['id']}").json()["status"], "held")
        self.assertEqual(
            Event.objects.filter(
                workspace_id=self.workspace_id, type="capacity_booking.expired"
            ).count(),
            before_exp_events,
        )

        # Next create_hold lazily expires h3 (8 seats) so 10-seat hold succeeds!
        h4 = self._post(HOLDS_URL, self._hold_payload(quantity=10), idempotency_key="lc-4")
        self.assertEqual(h4.status_code, 201)
        self.assertEqual(CapacityBooking.objects.get(pk=h3["id"]).status, "expired")

        # 4. Celery Beat sweep expires past-due hold with system actor & request_id=None
        CapacityBooking.objects.filter(pk=h4.json()["id"]).update(
            created_at=past - timedelta(minutes=15),
            hold_expires_at=past,
        )
        swept = sweep_expired_capacity_holds()
        self.assertEqual(swept, 1)
        self.assertEqual(capacity_hold_expiry_service().sweep(), 0)
        self.occurrence.refresh_from_db()
        self.assertEqual(self.occurrence.reserved_quantity, 0)

        exp_ev = Event.objects.filter(
            workspace_id=self.workspace_id,
            type="capacity_booking.expired",
            data__id=h4.json()["id"],
        ).get()
        self.assertEqual(exp_ev.actor_type, "system")
        self.assertEqual(exp_ev.actor_id, SYSTEM_ACTOR_ID)
        self.assertIsNone(exp_ev.request_id)
        for forbidden in ("customer_name", "full_name", "email", "phone", "notes", "title"):
            self.assertNotIn(forbidden, exp_ev.data)

        # Verify lazy expiry during Occurrence cancel when only an expired hold remains
        h5 = self._post(HOLDS_URL, self._hold_payload(quantity=2), idempotency_key="lc-5").json()
        CapacityBooking.objects.filter(pk=h5["id"]).update(
            created_at=past - timedelta(minutes=15),
            hold_expires_at=past,
        )
        occ_cancelled = self._post(f"{OCCURRENCES_URL}/{self.occurrence.id}/cancel", {})
        self.assertEqual(occ_cancelled.status_code, 200)
        self.assertEqual(occ_cancelled.json()["status"], "cancelled")
        self.assertEqual(occ_cancelled.json()["reserved_quantity"], 0)
