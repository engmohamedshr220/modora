from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event as ThreadEvent
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.db import connection, connections
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.booking.models import Appointment, AppointmentResource, FreeBusyGrant
from apps.catalog.models import BookableResource, Location, Provider, Service
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.domain.entitlements import (
    APPOINTMENT_BOOKING,
    RESOURCE_MANAGEMENT,
    SERVICE_CATALOG,
)
from apps.workspaces.models import Membership, WorkspaceAuditEntry, WorkspaceEntitlement
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
GRANTS_URL = "/v1/free_busy_grants"
FREE_BUSY_URL = "/v1/cross_workspace_free_busy"
FORBIDDEN_PII_KEYS = {
    "name",
    "display_name",
    "description",
    "email",
    "phone",
    "token",
    "customer_id",
    "appointment_id",
}


def _enable_modules(workspace_id, *, resources=True):
    WorkspaceEntitlement.objects.update_or_create(
        workspace_id=workspace_id,
        module_code=SERVICE_CATALOG,
        defaults={"is_enabled": True, "unit_limit": 20},
    )
    WorkspaceEntitlement.objects.update_or_create(
        workspace_id=workspace_id,
        module_code=APPOINTMENT_BOOKING,
        defaults={"is_enabled": True, "unit_limit": None},
    )
    if resources:
        WorkspaceEntitlement.objects.update_or_create(
            workspace_id=workspace_id,
            module_code=RESOURCE_MANAGEMENT,
            defaults={"is_enabled": True, "unit_limit": None},
        )


def _seed_catalog_subject(workspace_id, *, provider_name="SECRET-DR-SALMA", res_name="SECRET-MRI"):
    now = timezone.now()
    loc = Location.objects.create(
        workspace_id=workspace_id,
        name={"en": "SECRET-CLINIC-LOC"},
        kind="physical",
        time_zone="UTC",
        is_active=True,
        is_public=True,
        version=1,
        created_at=now,
        updated_at=now,
    )
    svc = Service.objects.create(
        workspace_id=workspace_id,
        name={"en": "SECRET-CARDIOLOGY-CONSULT"},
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
        workspace_id=workspace_id,
        display_name={"en": provider_name},
        is_active=True,
        version=1,
        created_at=now,
        updated_at=now,
    )
    res = BookableResource.objects.create(
        workspace_id=workspace_id,
        location=loc,
        name={"en": res_name},
        code="SECRET-CODE-99",
        resource_type="room",
        status="active",
        version=1,
        created_at=now,
        updated_at=now,
    )
    return loc, svc, prov, res


def _seed_appointment(
    workspace_id,
    loc,
    svc,
    prov,
    start_dt,
    end_dt,
    *,
    status=Appointment.Status.CONFIRMED,
    guest_name="SECRET-PATIENT-ALI",
    guest_email="secret-ali@example.com",
    approval_expires_at=None,
    resource=None,
):
    now = timezone.now()
    appt = Appointment.objects.create(
        workspace_id=workspace_id,
        service=svc,
        provider=prov,
        location=loc,
        guest_full_name=guest_name,
        guest_email=guest_email,
        guest_access_digest=uuid4().hex + uuid4().hex,
        time_zone="UTC",
        source=Appointment.Source.PUBLIC,
        starts_at=start_dt,
        ends_at=end_dt,
        occupied_start=start_dt,
        occupied_end=end_dt,
        status=status,
        approval_expires_at=approval_expires_at,
        version=1,
        created_at=now - timedelta(hours=1),
        updated_at=now,
    )
    if resource is not None:
        AppointmentResource.objects.create(
            workspace_id=workspace_id,
            appointment=appt,
            resource_id=resource.pk,
        )
    return appt


def _make_client(token):
    client = Client(enforce_csrf_checks=True)
    client.cookies["modora_session"] = token
    return client


def _headers(client, workspace_id, *, if_match=None, idempotency_key=None):
    csrf = client.get("/v1/identity/sessions/csrf").json()["csrf_token"]
    headers = {
        "HTTP_MODORA_WORKSPACE": str(workspace_id),
        "HTTP_ORIGIN": ORIGIN,
        "HTTP_X_CSRFTOKEN": csrf,
    }
    if if_match is not None:
        headers["HTTP_IF_MATCH"] = if_match
    if idempotency_key is not None:
        headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
    return headers


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class FreeBusySharingApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.acc_a, self.tok_a, _ = make_account()
        self.ws_a = (
            service()
            .create(self.tok_a, "SECRET-HOSPITAL-A", "en", "key", "local", str(uuid4()))
            .body["id"]
        )
        _enable_modules(self.ws_a, resources=True)
        self.client_a = _make_client(self.tok_a)
        self.loc_a, self.svc_a, self.prov_a, self.res_a = _seed_catalog_subject(self.ws_a)

        self.acc_b, self.tok_b, _ = make_account()
        self.ws_b = (
            service()
            .create(self.tok_b, "Partner Clinic B", "en", "key", "local", str(uuid4()))
            .body["id"]
        )
        _enable_modules(self.ws_b, resources=False)
        self.client_b = _make_client(self.tok_b)

        self.acc_c, self.tok_c, _ = make_account()
        self.ws_c = (
            service()
            .create(self.tok_c, "Unrelated Org C", "en", "key", "local", str(uuid4()))
            .body["id"]
        )
        _enable_modules(self.ws_c, resources=False)
        self.client_c = _make_client(self.tok_c)

    def test_bilateral_lifecycle_isolation_idempotency_bearer_and_audit(self):
        payload = {
            "target_workspace_id": self.ws_b,
            "subject_type": "provider",
            "subject_id": str(self.prov_a.pk),
            "expires_at": (timezone.now() + timedelta(days=30))
            .astimezone(UTC)
            .isoformat()
            .replace("+00:00", "Z"),
        }
        # Create pending grant with Idempotency-Key
        created = self.client_a.post(
            GRANTS_URL,
            data=payload,
            content_type="application/json",
            **_headers(self.client_a, self.ws_a, idempotency_key="fbg-1"),
        )
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(created["ETag"], '"v1"')
        self.assertEqual(created["Cache-Control"], "no-store")
        grant_id = created.json()["id"]
        self.assertEqual(created.json()["status"], "pending")
        self.assertEqual(created.json()["direction"], "outgoing")
        # Zero grantor/subject names leaked
        self.assertNotIn("SECRET-HOSPITAL-A", created.content.decode())
        self.assertNotIn("SECRET-DR-SALMA", created.content.decode())

        # Replay returns 201 + Idempotent-Replayed: true
        replayed = self.client_a.post(
            GRANTS_URL,
            data=payload,
            content_type="application/json",
            **_headers(self.client_a, self.ws_a, idempotency_key="fbg-1"),
        )
        self.assertEqual(replayed.status_code, 201)
        self.assertEqual(replayed["Idempotent-Replayed"], "true")
        self.assertEqual(replayed.json()["id"], grant_id)

        # Duplicate open grant -> 409 conflict
        dup = self.client_a.post(
            GRANTS_URL,
            data=payload,
            content_type="application/json",
            **_headers(self.client_a, self.ws_a),
        )
        self.assertEqual(dup.status_code, 409)

        # Self-grant & nonexistent target workspace -> 400 validation_error
        self.assertEqual(
            self.client_a.post(
                GRANTS_URL,
                data={**payload, "target_workspace_id": self.ws_a},
                content_type="application/json",
                **_headers(self.client_a, self.ws_a),
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client_a.post(
                GRANTS_URL,
                data={**payload, "target_workspace_id": str(uuid4())},
                content_type="application/json",
                **_headers(self.client_a, self.ws_a),
            ).status_code,
            400,
        )

        # Grantor A cannot accept its own grant -> 404
        self.assertEqual(
            self.client_a.post(
                f"{GRANTS_URL}/{grant_id}/accept",
                data={},
                content_type="application/json",
                **_headers(self.client_a, self.ws_a, if_match='"v1"'),
            ).status_code,
            404,
        )

        # Unrelated Workspace C gets 404 on every endpoint
        self.assertEqual(
            self.client_c.get(
                f"{GRANTS_URL}/{grant_id}", HTTP_MODORA_WORKSPACE=self.ws_c
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client_c.post(
                f"{GRANTS_URL}/{grant_id}/accept",
                data={},
                content_type="application/json",
                **_headers(self.client_c, self.ws_c, if_match='"v1"'),
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client_c.post(
                f"{GRANTS_URL}/{grant_id}/revoke",
                data={},
                content_type="application/json",
                **_headers(self.client_c, self.ws_c, if_match='"v1"'),
            ).status_code,
            404,
        )

        # Pending grant cannot be queried for free/busy -> 404
        today = timezone.now().date().isoformat()
        self.assertEqual(
            self.client_b.get(
                f"{FREE_BUSY_URL}?grant_id={grant_id}&start_date={today}&end_date={today}",
                HTTP_MODORA_WORKSPACE=self.ws_b,
            ).status_code,
            404,
        )

        # Grantee B sees incoming grant; staff cannot create/accept/revoke (404)
        staff_acc, staff_tok, _ = make_account()
        Membership.objects.create(
            workspace_id=self.ws_b, user=staff_acc, role="receptionist", status="active"
        )
        staff_client = _make_client(staff_tok)
        self.assertEqual(
            staff_client.get(
                f"{GRANTS_URL}?direction=incoming", HTTP_MODORA_WORKSPACE=self.ws_b
            ).status_code,
            200,
        )
        self.assertEqual(
            staff_client.post(
                f"{GRANTS_URL}/{grant_id}/accept",
                data={},
                content_type="application/json",
                **_headers(staff_client, self.ws_b, if_match='"v1"'),
            ).status_code,
            404,
        )

        # Missing If-Match -> 428; stale If-Match -> 412
        self.assertEqual(
            self.client_b.post(
                f"{GRANTS_URL}/{grant_id}/accept",
                data={},
                content_type="application/json",
                **_headers(self.client_b, self.ws_b),
            ).status_code,
            428,
        )
        self.assertEqual(
            self.client_b.post(
                f"{GRANTS_URL}/{grant_id}/accept",
                data={},
                content_type="application/json",
                **_headers(self.client_b, self.ws_b, if_match='"v9"'),
            ).status_code,
            412,
        )

        # Grantee B accepts -> 200 active
        accepted = self.client_b.post(
            f"{GRANTS_URL}/{grant_id}/accept",
            data={},
            content_type="application/json",
            **_headers(self.client_b, self.ws_b, if_match='"v1"'),
        )
        self.assertEqual(accepted.status_code, 200, accepted.content)
        self.assertEqual(accepted["ETag"], '"v2"')
        self.assertEqual(accepted.json()["status"], "active")
        self.assertEqual(accepted.json()["direction"], "incoming")

        # Accepting again -> 409 invalid_state_transition
        self.assertEqual(
            self.client_b.post(
                f"{GRANTS_URL}/{grant_id}/accept",
                data={},
                content_type="application/json",
                **_headers(self.client_b, self.ws_b, if_match='"v2"'),
            ).status_code,
            409,
        )

        # Grantor A revokes via Bearer appointments:write credential
        write_cred = credential_management().issue_credential(
            self.tok_a,
            self.ws_a,
            "local",
            label="FB Writer",
            scopes=["appointments:read", "appointments:write"],
            key="fb-write-1",
            request_id=str(uuid4()),
        )
        read_cred = credential_management().issue_credential(
            self.tok_a,
            self.ws_a,
            "local",
            label="FB Reader",
            scopes=["appointments:read"],
            key="fb-read-1",
            request_id=str(uuid4()),
        )
        bearer = Client()
        # Missing write scope -> 403
        self.assertEqual(
            bearer.post(
                f"{GRANTS_URL}/{grant_id}/revoke",
                data={},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {read_cred.secret}",
                HTTP_IF_MATCH='"v2"',
                secure=True,
            ).status_code,
            403,
        )
        revoked = bearer.post(
            f"{GRANTS_URL}/{grant_id}/revoke",
            data={},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {write_cred.secret}",
            HTTP_IF_MATCH='"v2"',
            secure=True,
        )
        self.assertEqual(revoked.status_code, 200, revoked.content)
        self.assertEqual(revoked.json()["status"], "revoked")

        # Immediately denied after revocation -> 404
        self.assertEqual(
            self.client_b.get(
                f"{FREE_BUSY_URL}?grant_id={grant_id}&start_date={today}&end_date={today}",
                HTTP_MODORA_WORKSPACE=self.ws_b,
            ).status_code,
            404,
        )

        # Re-granting after revocation succeeds
        regrant = self.client_a.post(
            GRANTS_URL,
            data=payload,
            content_type="application/json",
            **_headers(self.client_a, self.ws_a),
        )
        self.assertEqual(regrant.status_code, 201)

        # Outbox events & audit strictly scoped to acting workspace and PII-free
        self.assertEqual(
            list(
                Event.objects.filter(workspace_id=self.ws_a, type__startswith="free_busy_grant.")
                .order_by("occurred_at")
                .values_list("type", flat=True)
            ),
            ["free_busy_grant.created", "free_busy_grant.revoked", "free_busy_grant.created"],
        )
        self.assertEqual(
            list(
                Event.objects.filter(
                    workspace_id=self.ws_b, type__startswith="free_busy_grant."
                ).values_list("type", flat=True)
            ),
            ["free_busy_grant.accepted"],
        )
        for audit in WorkspaceAuditEntry.objects.filter(action__startswith="free_busy_grant."):
            self.assertFalse(FORBIDDEN_PII_KEYS & set(audit.changed_fields.keys()))

    def test_resource_grant_requires_resource_management_entitlement(self):
        # Workspace B lacks resource_management entitlement
        _, _, _, res_b = _seed_catalog_subject(self.ws_b)
        resp = self.client_b.post(
            GRANTS_URL,
            data={
                "target_workspace_id": self.ws_a,
                "subject_type": "resource",
                "subject_id": str(res_b.pk),
            },
            content_type="application/json",
            **_headers(self.client_b, self.ws_b),
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()["code"], "entitlement_required")

    def test_opaque_free_busy_privacy_coalescing_expiry_and_o1_queries(self):
        now = timezone.now()
        base_day = (now + timedelta(days=2)).date()
        base_dt = datetime(base_day.year, base_day.month, base_day.day, 0, 0, tzinfo=UTC)

        # Active commitments (must appear coalesced)
        a1 = _seed_appointment(
            self.ws_a,
            self.loc_a,
            self.svc_a,
            self.prov_a,
            base_dt + timedelta(hours=9),
            base_dt + timedelta(hours=10),
            status=Appointment.Status.CONFIRMED,
            resource=self.res_a,
        )
        a2 = _seed_appointment(
            self.ws_a,
            self.loc_a,
            self.svc_a,
            self.prov_a,
            base_dt + timedelta(hours=10),  # adjacent -> coalesce!
            base_dt + timedelta(hours=11),
            status=Appointment.Status.CHECKED_IN,
            resource=self.res_a,
        )
        a3 = _seed_appointment(
            self.ws_a,
            self.loc_a,
            self.svc_a,
            self.prov_a,
            base_dt + timedelta(hours=14),
            base_dt + timedelta(hours=15),
            status=Appointment.Status.REQUESTED,
            approval_expires_at=base_dt + timedelta(hours=13),
        )
        # Non-blocking commitments (must be omitted!)
        for st, exp in (
            (Appointment.Status.CANCELLED, None),
            (Appointment.Status.DECLINED, None),
            (Appointment.Status.COMPLETED, None),
            (Appointment.Status.NO_SHOW, None),
            (Appointment.Status.REQUESTED, now - timedelta(minutes=5)),
        ):
            _seed_appointment(
                self.ws_a,
                self.loc_a,
                self.svc_a,
                self.prov_a,
                base_dt + timedelta(hours=16),
                base_dt + timedelta(hours=17),
                status=st,
                approval_expires_at=exp,
                resource=self.res_a,
            )

        # Create & accept provider grant + resource grant
        prov_grant = FreeBusyGrant.objects.create(
            source_workspace_id=self.ws_a,
            target_workspace_id=self.ws_b,
            provider_id=self.prov_a.pk,
            status=FreeBusyGrant.Status.ACTIVE,
            accepted_at=now,
            version=2,
            created_at=now,
            updated_at=now,
        )
        res_grant = FreeBusyGrant.objects.create(
            source_workspace_id=self.ws_a,
            target_workspace_id=self.ws_b,
            resource_id=self.res_a.pk,
            status=FreeBusyGrant.Status.ACTIVE,
            accepted_at=now,
            version=2,
            created_at=now,
            updated_at=now,
        )
        expired_grant = FreeBusyGrant.objects.create(
            source_workspace_id=self.ws_a,
            target_workspace_id=self.ws_b,
            provider_id=self.prov_a.pk,
            status=FreeBusyGrant.Status.REVOKED,
            expires_at=now - timedelta(minutes=1),
            revoked_at=now - timedelta(minutes=1),
            revoked_by_workspace_id=self.ws_a,
            version=3,
            created_at=now - timedelta(days=1),
            updated_at=now,
        )

        # Query provider grant with O(1) query check
        d_str = base_day.isoformat()
        with CaptureQueriesContext(connection) as ctx_small:
            resp = self.client_b.get(
                f"{FREE_BUSY_URL}?grant_id={prov_grant.pk}&start_date={d_str}&end_date={d_str}",
                HTTP_MODORA_WORKSPACE=self.ws_b,
            )
        self.assertEqual(resp.status_code, 200, resp.content)
        body = resp.json()
        raw = resp.content.decode()
        self.assertEqual(
            set(body.keys()),
            {
                "grant_id",
                "subject_type",
                "subject_id",
                "start_date",
                "end_date",
                "opaque_busy_intervals",
            },
        )
        self.assertEqual(len(body["opaque_busy_intervals"]), 2)
        for interval in body["opaque_busy_intervals"]:
            self.assertEqual(set(interval.keys()), {"occupied_start", "occupied_end", "reason"})
            self.assertEqual(interval["reason"], "unavailable")
        self.assertEqual(
            body["opaque_busy_intervals"][0]["occupied_start"],
            (base_dt + timedelta(hours=9)).isoformat().replace("+00:00", "Z"),
        )
        self.assertEqual(
            body["opaque_busy_intervals"][0]["occupied_end"],
            (base_dt + timedelta(hours=11)).isoformat().replace("+00:00", "Z"),
        )
        # Zero private metadata leaked
        for secret in (
            "SECRET-HOSPITAL-A",
            "SECRET-DR-SALMA",
            "SECRET-MRI",
            "SECRET-CODE-99",
            "SECRET-CLINIC-LOC",
            "SECRET-CARDIOLOGY-CONSULT",
            "SECRET-PATIENT-ALI",
            "secret-ali@example.com",
            str(a1.pk),
            str(a2.pk),
            str(a3.pk),
        ):
            self.assertNotIn(secret, raw)

        # Query resource grant
        r_resp = self.client_b.get(
            f"{FREE_BUSY_URL}?grant_id={res_grant.pk}&start_date={d_str}&end_date={d_str}",
            HTTP_MODORA_WORKSPACE=self.ws_b,
        )
        self.assertEqual(r_resp.status_code, 200)
        self.assertEqual(len(r_resp.json()["opaque_busy_intervals"]), 1)

        # Range > 7 days -> 400
        too_wide = (base_day + timedelta(days=7)).isoformat()
        self.assertEqual(
            self.client_b.get(
                f"{FREE_BUSY_URL}?grant_id={prov_grant.pk}&start_date={d_str}&end_date={too_wide}",
                HTTP_MODORA_WORKSPACE=self.ws_b,
            ).status_code,
            400,
        )
        # Expired/revoked grant -> 404
        self.assertEqual(
            self.client_b.get(
                f"{FREE_BUSY_URL}?grant_id={expired_grant.pk}&start_date={d_str}&end_date={d_str}",
                HTTP_MODORA_WORKSPACE=self.ws_b,
            ).status_code,
            404,
        )

        # Add 8 more appointments and verify constant O(1) SQL query count
        for idx in range(8):
            _seed_appointment(
                self.ws_a,
                self.loc_a,
                self.svc_a,
                self.prov_a,
                base_dt + timedelta(hours=18, minutes=idx * 10),
                base_dt + timedelta(hours=18, minutes=idx * 10 + 5),
                status=Appointment.Status.CONFIRMED,
            )
        with CaptureQueriesContext(connection) as ctx_large:
            resp2 = self.client_b.get(
                f"{FREE_BUSY_URL}?grant_id={prov_grant.pk}&start_date={d_str}&end_date={d_str}",
                HTTP_MODORA_WORKSPACE=self.ws_b,
            )
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(len(ctx_small), len(ctx_large))


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class FreeBusySharingConcurrencyTests(TransactionTestCase):
    def _setup_pair(self):
        cache.clear()
        _, tok_a, _ = make_account()
        ws_a = service().create(tok_a, "Org A", "en", "key", "local", str(uuid4())).body["id"]
        _enable_modules(ws_a, resources=True)
        _, _, prov_a, _ = _seed_catalog_subject(ws_a)

        _, tok_b, _ = make_account()
        ws_b = service().create(tok_b, "Org B", "en", "key", "local", str(uuid4())).body["id"]
        _enable_modules(ws_b, resources=False)
        return tok_a, ws_a, prov_a, tok_b, ws_b

    def test_concurrent_accept_vs_revoke_no_deadlock_deterministic_state(self):
        tok_a, ws_a, prov_a, tok_b, ws_b = self._setup_pair()
        now = timezone.now()
        grant = FreeBusyGrant.objects.create(
            source_workspace_id=ws_a,
            target_workspace_id=ws_b,
            provider_id=prov_a.pk,
            status=FreeBusyGrant.Status.PENDING,
            version=1,
            created_at=now,
            updated_at=now,
        )

        def _call(role):
            connections.close_all()
            try:
                tok, ws, action = (
                    (tok_a, ws_a, "revoke") if role == "grantor" else (tok_b, ws_b, "accept")
                )
                c = _make_client(tok)
                resp = c.post(
                    f"{GRANTS_URL}/{grant.pk}/{action}",
                    data={},
                    content_type="application/json",
                    **_headers(c, ws, if_match='"v1"'),
                )
                return resp.status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(_call, ["grantor", "grantee"]))

        self.assertEqual(sorted(statuses), [200, 412])
        grant.refresh_from_db()
        self.assertIn(grant.status, (FreeBusyGrant.Status.ACTIVE, FreeBusyGrant.Status.REVOKED))
        self.assertEqual(grant.version, 2)

    def test_concurrent_revoke_vs_query_denies_after_commit(self):
        tok_a, ws_a, prov_a, tok_b, ws_b = self._setup_pair()
        now = timezone.now()
        grant = FreeBusyGrant.objects.create(
            source_workspace_id=ws_a,
            target_workspace_id=ws_b,
            provider_id=prov_a.pk,
            status=FreeBusyGrant.Status.ACTIVE,
            accepted_at=now,
            version=2,
            created_at=now,
            updated_at=now,
        )
        d_str = now.date().isoformat()

        def _worker(kind):
            connections.close_all()
            try:
                if kind == "revoke":
                    c = _make_client(tok_a)
                    return c.post(
                        f"{GRANTS_URL}/{grant.pk}/revoke",
                        data={},
                        content_type="application/json",
                        **_headers(c, ws_a, if_match='"v2"'),
                    ).status_code
                c = _make_client(tok_b)
                return c.get(
                    f"{FREE_BUSY_URL}?grant_id={grant.pk}&start_date={d_str}&end_date={d_str}",
                    HTTP_MODORA_WORKSPACE=ws_b,
                ).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            revoke_status, query_status = list(pool.map(_worker, ["revoke", "query"]))

        self.assertEqual(revoke_status, 200)
        self.assertIn(query_status, (200, 404))
        # Post-commit query MUST return 404 immediately
        c_b = _make_client(tok_b)
        self.assertEqual(
            c_b.get(
                f"{FREE_BUSY_URL}?grant_id={grant.pk}&start_date={d_str}&end_date={d_str}",
                HTTP_MODORA_WORKSPACE=ws_b,
            ).status_code,
            404,
        )

    def test_revocation_waits_for_authorized_snapshot_and_new_occupancy_stays_private(self):
        from apps.booking.application.free_busy import shared_provider_context

        tok_a, ws_a, prov_a, tok_b, ws_b = self._setup_pair()
        now = timezone.now()
        grant = FreeBusyGrant.objects.create(
            source_workspace_id=ws_a,
            target_workspace_id=ws_b,
            provider_id=prov_a.pk,
            status="active",
            accepted_at=now,
            version=2,
            created_at=now,
            updated_at=now,
        )
        started, release, revoked = ThreadEvent(), ThreadEvent(), ThreadEvent()
        day = now.date().isoformat()
        url = f"{FREE_BUSY_URL}?grant_id={grant.pk}&start_date={day}&end_date={day}"

        def pause_after_grant(*args, **kwargs):
            started.set()
            if not release.wait(10):
                raise TimeoutError("reader did not resume")
            return shared_provider_context(*args, **kwargs)

        def read():
            connections.close_all()
            try:
                return _make_client(tok_b).get(url, HTTP_MODORA_WORKSPACE=ws_b)
            finally:
                connections.close_all()

        def revoke():
            connections.close_all()
            try:
                client = _make_client(tok_a)
                response = client.post(
                    f"{GRANTS_URL}/{grant.pk}/revoke",
                    data={},
                    content_type="application/json",
                    **_headers(client, ws_a, if_match='"v2"'),
                )
                revoked.set()
                return response
            finally:
                connections.close_all()

        with (
            patch(
                "apps.booking.application.free_busy.shared_provider_context",
                side_effect=pause_after_grant,
            ),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            reader = pool.submit(read)
            self.assertTrue(started.wait(10))
            writer = pool.submit(revoke)
            self.assertFalse(revoked.wait(0.25))
            release.set()
            read_response, revoke_response = reader.result(timeout=15), writer.result(timeout=15)
        self.assertEqual(read_response.status_code, 200)
        self.assertEqual(read_response.json()["opaque_busy_intervals"], [])
        self.assertEqual(revoke_response.status_code, 200)
        loc = Location.objects.filter(workspace_id=ws_a).first()
        svc = Service.objects.filter(workspace_id=ws_a).first()
        _seed_appointment(ws_a, loc, svc, prov_a, now, now + timedelta(minutes=30))
        self.assertEqual(_make_client(tok_b).get(url, HTTP_MODORA_WORKSPACE=ws_b).status_code, 404)
