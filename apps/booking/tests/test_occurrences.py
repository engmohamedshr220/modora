"""Comprehensive PostgreSQL API, RBAC, ActorScope, O(1), event & audit tests for Occurrence (P8.01)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from django.db import connection, transaction
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.booking.application.occurrences import lock_occurrence_for_capacity
from apps.booking.models import Occurrence
from apps.catalog.models import Location, Provider, Service
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.application.entitlements import grant_capacity_booking
from apps.workspaces.models import Branch, Department, Membership, WorkspaceAuditEntry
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
class OccurrenceApiTests(TestCase):
    def setUp(self):
        self.account, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.token, "Safari Ops", "en", "key", "local", str(uuid4()))
            .body["id"]
        )
        now = timezone.now()
        self.cap_service = Service.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Desert Safari", "ar": "سفاري صحراوية"},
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
        self.appt_service = Service.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Private Session", "ar": "جلسة خاصة"},
            description={},
            booking_model="appointment",
            duration_minutes=60,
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
        self.loc2 = Location.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Giza Hub", "ar": "مركز الجيزة"},
            kind="physical",
            time_zone="UTC",
            is_active=True,
            is_public=True,
            created_at=now,
            updated_at=now,
        )
        self.provider1 = Provider.objects.create(
            workspace_id=self.workspace_id,
            display_name={"en": "Omar Hassan", "ar": "عمر حسن"},
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token
        self.future_start = (
            (timezone.now() + timedelta(days=30)).replace(microsecond=0).astimezone(UTC)
        )

    def _csrf(self):
        return self.client.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def _issue_credential(self, scopes):
        result = credential_management().issue_credential(
            self.token,
            self.workspace_id,
            "local",
            label="cap-cred",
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
        if_match=None,
        accept_language="en",
    ):
        headers = {"HTTP_ACCEPT_LANGUAGE": accept_language}
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        if if_match is not None:
            headers["HTTP_IF_MATCH"] = if_match
        if bearer is not None:
            client = Client(enforce_csrf_checks=True)
            headers["HTTP_AUTHORIZATION"] = f"Bearer {bearer}"
            return client.post(
                url, data=data, content_type="application/json", secure=True, **headers
            )
        if token is not None:
            self.client.cookies["modora_session"] = token
        else:
            self.client.cookies["modora_session"] = self.token
        headers["HTTP_MODORA_WORKSPACE"] = workspace_id or self.workspace_id
        headers["HTTP_ORIGIN"] = ORIGIN
        headers["HTTP_X_CSRFTOKEN"] = self._csrf()
        return self.client.post(url, data=data, content_type="application/json", **headers)

    def _patch(
        self,
        occurrence_id,
        data,
        *,
        token=None,
        bearer=None,
        workspace_id=None,
        if_match=None,
        idempotency_key=None,
        accept_language="en",
    ):
        headers = {"HTTP_ACCEPT_LANGUAGE": accept_language}
        if if_match is not None:
            headers["HTTP_IF_MATCH"] = if_match
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        url = f"{OCCURRENCES_URL}/{occurrence_id}"
        if bearer is not None:
            client = Client(enforce_csrf_checks=True)
            headers["HTTP_AUTHORIZATION"] = f"Bearer {bearer}"
            return client.patch(
                url, data=data, content_type="application/json", secure=True, **headers
            )
        if token is not None:
            self.client.cookies["modora_session"] = token
        else:
            self.client.cookies["modora_session"] = self.token
        headers["HTTP_MODORA_WORKSPACE"] = workspace_id or self.workspace_id
        headers["HTTP_ORIGIN"] = ORIGIN
        headers["HTTP_X_CSRFTOKEN"] = self._csrf()
        return self.client.patch(url, data=data, content_type="application/json", **headers)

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
        if token is not None:
            self.client.cookies["modora_session"] = token
        else:
            self.client.cookies["modora_session"] = self.token
        return self.client.get(
            url,
            HTTP_MODORA_WORKSPACE=workspace_id or self.workspace_id,
            HTTP_ACCEPT_LANGUAGE=accept_language,
        )

    def _create_payload(self, **overrides):
        base = {
            "service_id": str(self.cap_service.id),
            "location_id": str(self.loc1.id),
            "starts_at": self.future_start.isoformat().replace("+00:00", "Z"),
            "total_capacity": 25,
        }
        base.update(overrides)
        return base

    def test_entitlement_gate_and_authority_ordering(self):
        # Authority before entitlement: unauthenticated gets 401
        anon = Client()
        resp = anon.get(OCCURRENCES_URL, HTTP_MODORA_WORKSPACE=self.workspace_id)
        self.assertEqual(resp.status_code, 401)

        # Foreign user gets 404 (not 403 entitlement_required)
        _, other_token, _ = make_account()
        resp = self._get(OCCURRENCES_URL, token=other_token)
        self.assertEqual(resp.status_code, 404)

        # Authorized owner gets 403 entitlement_required when disabled (EN & AR)
        en = self._get(OCCURRENCES_URL, accept_language="en")
        self.assertEqual(en.status_code, 403)
        self.assertEqual(en.json()["code"], "entitlement_required")
        ar = self._get(OCCURRENCES_URL, accept_language="ar")
        self.assertEqual(ar.status_code, 403)
        self.assertTrue(any("\u0600" <= ch <= "\u06ff" for ch in ar.json()["detail"]))

        # Enable entitlement -> succeeds
        self.assertTrue(grant_capacity_booking(self.workspace_id))
        resp = self._get(OCCURRENCES_URL)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["results"], [])

    def test_write_admission_and_auth_before_validation_and_etag(self):
        from unittest.mock import patch

        occ_id = str(uuid4())
        # Unentitled owner gets 403 entitlement_required even with empty POST / missing If-Match PATCH
        self.assertEqual(self._post(OCCURRENCES_URL, {}).status_code, 403)
        self.assertEqual(
            self._patch(occ_id, {"total_capacity": 10}).status_code,
            403,
        )

        # Foreign caller gets 404 (not 400 / 428 / 403)
        _, other_token, _ = make_account()
        self.assertEqual(self._post(OCCURRENCES_URL, {}, token=other_token).status_code, 404)
        self.assertEqual(
            self._patch(occ_id, {"total_capacity": 10}, token=other_token).status_code,
            404,
        )

        # Staff member gets 404 (not 400 / 428)
        staff_acc, staff_token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace_id,
            user=staff_acc,
            role="receptionist",
            status="active",
        )
        self.assertEqual(self._post(OCCURRENCES_URL, {}, token=staff_token).status_code, 404)
        self.assertEqual(
            self._patch(occ_id, {"total_capacity": 10}, token=staff_token).status_code,
            404,
        )

        # Unauthenticated caller gets 401 (not 400 / 428)
        anon = Client(enforce_csrf_checks=True)
        csrf = anon.get("/v1/identity/sessions/csrf").json()["csrf_token"]
        headers = {
            "HTTP_MODORA_WORKSPACE": self.workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": csrf,
        }
        self.assertEqual(
            anon.post(
                OCCURRENCES_URL, data={}, content_type="application/json", **headers
            ).status_code,
            401,
        )
        self.assertEqual(
            anon.patch(
                f"{OCCURRENCES_URL}/{occ_id}",
                data={"total_capacity": 10},
                content_type="application/json",
                **headers,
            ).status_code,
            401,
        )

        # Session write admission (Redis rate limiting) runs on writes
        grant_capacity_booking(self.workspace_id)
        with patch(
            "apps.catalog.infrastructure.rate_limits.ProviderAdmission.admit",
            return_value=type("D", (), {"allowed": False, "retry_after": 12})(),
        ) as mocked_admit:
            limited = self._post(OCCURRENCES_URL, self._create_payload())
            self.assertEqual(limited.status_code, 429)
            self.assertEqual(limited.json()["code"], "rate_limited")
            mocked_admit.assert_called_once()
            self.assertEqual(mocked_admit.call_args.args[0], "write")

    def test_crud_defaults_validation_and_events_audit(self):
        grant_capacity_booking(self.workspace_id)

        # Rejects appointment service
        bad = self._post(
            OCCURRENCES_URL,
            self._create_payload(service_id=str(self.appt_service.id)),
        )
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()["errors"][0]["field"], "service_id")

        # Creates with omitted ends_at -> defaults to service.duration_minutes (90m)
        created = self._post(
            OCCURRENCES_URL,
            self._create_payload(
                provider_id=str(self.provider1.id),
                title={"en": "Morning Group A", "ar": "المجموعة الصباحية أ"},
                code="SAFARI-0900",
            ),
            idempotency_key="occ-create-1",
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created["ETag"], '"v1"')
        body = created.json()
        self.assertEqual(body["code"], "safari-0900")
        self.assertEqual(body["total_capacity"], 25)
        self.assertEqual(body["reserved_quantity"], 0)
        self.assertEqual(body["remaining_capacity"], 25)
        self.assertEqual(body["status"], "scheduled")
        self.assertEqual(body["time_zone"], "Africa/Cairo")
        self.assertTrue(body["local_starts_at"].endswith(("+02:00", "+03:00")))
        starts_dt = datetime.fromisoformat(body["starts_at"].replace("Z", "+00:00"))
        ends_dt = datetime.fromisoformat(body["ends_at"].replace("Z", "+00:00"))
        self.assertEqual(ends_dt - starts_dt, timedelta(minutes=90))

        # Idempotent replay returns 201 + Idempotent-Replayed
        replay = self._post(
            OCCURRENCES_URL,
            self._create_payload(
                provider_id=str(self.provider1.id),
                title={"en": "Morning Group A", "ar": "المجموعة الصباحية أ"},
                code="SAFARI-0900",
            ),
            idempotency_key="occ-create-1",
        )
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay["Idempotent-Replayed"], "true")
        self.assertEqual(replay.json()["id"], body["id"])

        # Same idempotency key with different payload -> 409 idempotency_key_reused
        mismatch = self._post(
            OCCURRENCES_URL,
            self._create_payload(total_capacity=30),
            idempotency_key="occ-create-1",
        )
        self.assertEqual(mismatch.status_code, 409)
        self.assertEqual(mismatch.json()["code"], "idempotency_key_reused")

        # Duplicate code (case-insensitive) -> 409 conflict
        dup = self._post(OCCURRENCES_URL, self._create_payload(code="safari-0900"))
        self.assertEqual(dup.status_code, 409)
        self.assertEqual(dup.json()["code"], "conflict")

        # Unlimited code=null occurrences allowed
        null1 = self._post(OCCURRENCES_URL, self._create_payload(code=None))
        null2 = self._post(OCCURRENCES_URL, self._create_payload(code=None))
        self.assertEqual(null1.status_code, 201)
        self.assertEqual(null2.status_code, 201)

        # Verify PII-free event & audit (title and display names strictly excluded)
        ev = Event.objects.filter(workspace_id=self.workspace_id, type="occurrence.created").get(
            data__id=body["id"]
        )
        self.assertNotIn("title", ev.data)
        self.assertNotIn("service_name", ev.data)
        self.assertNotIn("location_name", ev.data)
        self.assertNotIn("provider_name", ev.data)
        audit = WorkspaceAuditEntry.objects.filter(
            workspace_id=self.workspace_id, action="occurrence.created"
        ).get(changed_fields__occurrence_id=body["id"])
        self.assertNotIn("title", audit.changed_fields)
        self.assertNotIn("name", audit.changed_fields)

    def test_patch_etag_capacity_events_and_lifecycle(self):
        grant_capacity_booking(self.workspace_id)
        created = self._post(OCCURRENCES_URL, self._create_payload(total_capacity=20))
        occ_id = created.json()["id"]

        # Missing If-Match -> 428
        self.assertEqual(
            self._patch(occ_id, {"total_capacity": 25}).status_code,
            428,
        )
        # Stale If-Match -> 412
        self.assertEqual(
            self._patch(occ_id, {"total_capacity": 25}, if_match='"v99"').status_code,
            412,
        )
        # Forbidden fields in PATCH -> 400
        for forbidden in ("status", "service_id", "reserved_quantity"):
            resp = self._patch(occ_id, {forbidden: "x"}, if_match='"v1"')
            self.assertEqual(resp.status_code, 400)

        # No-op PATCH emits zero events/audit and keeps version
        before_events = Event.objects.filter(workspace_id=self.workspace_id).count()
        before_audits = WorkspaceAuditEntry.objects.filter(workspace_id=self.workspace_id).count()
        noop = self._patch(occ_id, {"total_capacity": 20}, if_match='"v1"')
        self.assertEqual(noop.status_code, 200)
        self.assertEqual(noop["ETag"], '"v1"')
        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace_id).count(), before_events
        )
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(workspace_id=self.workspace_id).count(),
            before_audits,
        )

        # Combined capacity + non-capacity PATCH emits BOTH events & audits
        updated = self._patch(
            occ_id,
            {"total_capacity": 30, "location_id": str(self.loc2.id)},
            if_match='"v1"',
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated["ETag"], '"v2"')
        self.assertEqual(updated.json()["time_zone"], "UTC")
        self.assertTrue(
            Event.objects.filter(
                workspace_id=self.workspace_id,
                type="occurrence.capacity_changed",
                data__previous_total_capacity=20,
                data__total_capacity=30,
            ).exists()
        )
        self.assertTrue(
            Event.objects.filter(
                workspace_id=self.workspace_id, type="occurrence.updated", data__id=occ_id
            ).exists()
        )

        # Simulate reserved_quantity=10 and verify capacity reduction below reserved -> 409
        Occurrence.objects.filter(pk=occ_id).update(reserved_quantity=10)
        too_low = self._patch(occ_id, {"total_capacity": 9}, if_match='"v2"')
        self.assertEqual(too_low.status_code, 409)
        self.assertEqual(too_low.json()["code"], "conflict")

        # Cancel blocked when reserved_quantity > 0
        cancel_blocked = self._post(f"{OCCURRENCES_URL}/{occ_id}/cancel", {})
        self.assertEqual(cancel_blocked.status_code, 409)
        self.assertEqual(cancel_blocked.json()["code"], "invalid_state_transition")

        # Release seats and test close -> reopen (blocked if service inactive) -> reopen -> cancel
        Occurrence.objects.filter(pk=occ_id).update(reserved_quantity=0)
        closed = self._post(f"{OCCURRENCES_URL}/{occ_id}/close", {})
        self.assertEqual(closed.status_code, 200)
        self.assertEqual(closed.json()["status"], "closed")

        self.cap_service.is_active = False
        self.cap_service.save(update_fields=["is_active"])
        reopen_blocked = self._post(f"{OCCURRENCES_URL}/{occ_id}/reopen", {})
        self.assertEqual(reopen_blocked.status_code, 409)
        self.cap_service.is_active = True
        self.cap_service.save(update_fields=["is_active"])

        reopened = self._post(f"{OCCURRENCES_URL}/{occ_id}/reopen", {})
        self.assertEqual(reopened.status_code, 200)
        self.assertEqual(reopened.json()["status"], "scheduled")

        cancelled = self._post(f"{OCCURRENCES_URL}/{occ_id}/cancel", {})
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["status"], "cancelled")

        # Cancelled occurrence rejects PATCH & transitions
        self.assertEqual(
            self._patch(occ_id, {"total_capacity": 40}, if_match=cancelled["ETag"]).status_code,
            409,
        )
        self.assertEqual(self._post(f"{OCCURRENCES_URL}/{occ_id}/close", {}).status_code, 409)

        # lock_occurrence_for_capacity helper
        with transaction.atomic():
            locked = lock_occurrence_for_capacity(self.workspace_id, occ_id)
            self.assertIsNotNone(locked)
            self.assertEqual(str(locked.id), occ_id)

    def test_bearer_dual_channel_and_scopes(self):
        grant_capacity_booking(self.workspace_id)
        read_tok, _ = self._issue_credential(["capacity:read"])
        write_tok, _ = self._issue_credential(["capacity:write"])
        other_tok, _ = self._issue_credential(["appointments:write"])

        # unrelated scope denied
        self.assertEqual(self._get(OCCURRENCES_URL, bearer=other_tok).status_code, 403)
        self.assertEqual(
            self._post(OCCURRENCES_URL, self._create_payload(), bearer=other_tok).status_code,
            403,
        )

        # capacity:read cannot write; capacity:write cannot read
        self.assertEqual(
            self._post(OCCURRENCES_URL, self._create_payload(), bearer=read_tok).status_code,
            403,
        )
        self.assertEqual(self._get(OCCURRENCES_URL, bearer=write_tok).status_code, 403)

        created = self._post(
            OCCURRENCES_URL,
            self._create_payload(code="api-trip-1"),
            bearer=write_tok,
        )
        self.assertEqual(created.status_code, 201)
        occ_id = created.json()["id"]

        listed = self._get(OCCURRENCES_URL, bearer=read_tok)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["results"]), 1)
        self.assertEqual(listed.json()["results"][0]["id"], occ_id)

    def test_actor_scope_isolation_and_fail_closed_archived_branch(self):
        grant_capacity_booking(self.workspace_id)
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
        branch2 = Branch.objects.create(
            workspace_id=self.workspace_id,
            name={"en": "Alex"},
            code="alex",
            status="active",
            created_at=now,
            updated_at=now,
        )

        occ1 = self._post(
            OCCURRENCES_URL,
            self._create_payload(branch_id=str(branch1.id), department_id=str(dept1.id)),
        ).json()["id"]
        occ2 = self._post(
            OCCURRENCES_URL,
            self._create_payload(branch_id=str(branch2.id)),
        ).json()["id"]

        staff_acc, staff_token, _ = make_account()
        Membership.objects.create(
            workspace_id=self.workspace_id,
            user=staff_acc,
            role="receptionist",
            status="active",
            branch=branch1,
            department=dept1,
        )

        # Staff sees only occ1
        listed = self._get(OCCURRENCES_URL, token=staff_token)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([item["id"] for item in listed.json()["results"]], [occ1])
        self.assertEqual(self._get(f"{OCCURRENCES_URL}/{occ2}", token=staff_token).status_code, 404)

        # Staff cannot write
        self.assertEqual(
            self._post(OCCURRENCES_URL, self._create_payload(), token=staff_token).status_code,
            404,
        )

        # Archived assigned branch fails closed with 404
        branch1.status = "archived"
        branch1.save(update_fields=["status"])
        self.assertEqual(self._get(OCCURRENCES_URL, token=staff_token).status_code, 404)

    def test_o1_query_count_and_pagination_filters(self):
        grant_capacity_booking(self.workspace_id)
        now = timezone.now()
        # Create 1 occurrence and measure query count
        self._post(
            OCCURRENCES_URL,
            self._create_payload(
                provider_id=str(self.provider1.id),
                starts_at=(self.future_start + timedelta(hours=1))
                .isoformat()
                .replace("+00:00", "Z"),
            ),
        )
        with CaptureQueriesContext(connection) as ctx1:
            r1 = self._get(f"{OCCURRENCES_URL}?limit=25")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(len(r1.json()["results"]), 1)

        # Add 14 more occurrences across distinct services, locations, providers
        for i in range(14):
            svc = Service.objects.create(
                workspace_id=self.workspace_id,
                name={"en": f"Tour {i}"},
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
            loc = Location.objects.create(
                workspace_id=self.workspace_id,
                name={"en": f"Hub {i}"},
                kind="physical",
                time_zone="UTC",
                is_active=True,
                is_public=True,
                created_at=now,
                updated_at=now,
            )
            prov = Provider.objects.create(
                workspace_id=self.workspace_id,
                display_name={"en": f"Guide {i}"},
                is_active=True,
                created_at=now,
                updated_at=now,
            )
            Occurrence.objects.create(
                workspace_id=self.workspace_id,
                service_id=svc.id,
                location_id=loc.id,
                provider_id=prov.id,
                time_zone="UTC",
                starts_at=self.future_start + timedelta(hours=i + 2),
                ends_at=self.future_start + timedelta(hours=i + 3),
                total_capacity=10,
                reserved_quantity=0,
                status="scheduled",
                is_public=True,
                version=1,
                created_at=now,
                updated_at=now,
            )

        with CaptureQueriesContext(connection) as ctx15:
            r15 = self._get(f"{OCCURRENCES_URL}?limit=25")
        self.assertEqual(r15.status_code, 200)
        self.assertEqual(len(r15.json()["results"]), 15)
        self.assertEqual(len(ctx1.captured_queries), len(ctx15.captured_queries))

        # Paired range & > 93 days rejected
        self.assertEqual(
            self._get(f"{OCCURRENCES_URL}?starts_from=2027-02-01T00:00:00Z").status_code,
            400,
        )
        self.assertEqual(
            self._get(
                f"{OCCURRENCES_URL}?starts_from=2027-02-01T00:00:00Z&starts_to=2027-06-01T00:00:00Z"
            ).status_code,
            400,
        )

        # Cursor pagination chronological order
        p1 = self._get(f"{OCCURRENCES_URL}?limit=5").json()
        self.assertEqual(len(p1["results"]), 5)
        self.assertIsNotNone(p1["next"])
        p2_url = p1["next"].replace("http://testserver", "")
        p2 = self._get(p2_url).json()
        self.assertEqual(len(p2["results"]), 5)
        self.assertIsNotNone(p2["previous"])
        self.assertGreater(p2["results"][0]["starts_at"], p1["results"][-1]["starts_at"])
