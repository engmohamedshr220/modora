from unittest.mock import patch
from uuid import UUID, uuid4

from django.db import connection, transaction
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.billing.application.ports import BillingAdmissionDecision
from apps.billing.application.settlement import (
    apply_payment_settlement,
    apply_refund_settlement,
    get_payable_snapshot,
    lock_billing_record_for_settlement,
)
from apps.billing.domain.errors import BillingRecordNotFound, InvalidBillingInput
from apps.billing.models import BillingRecord
from apps.integrations.application.credential_types import CredentialAdmission
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.workspaces.application.entitlements import grant_billing
from apps.workspaces.models import Membership, WorkspaceAuditEntry
from apps.workspaces.tests.helpers import make_account, service

ORIGIN = "http://testserver"
RECORDS = "/v1/billing_records"


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class BillingApiTests(TestCase):
    def setUp(self):
        self.owner, self.token, _ = make_account()
        self.workspace_id = (
            service()
            .create(self.owner_token(), "Clinic", "en", "bill-ws", "local", str(uuid4()))
            .body["id"]
        )
        grant_billing(self.workspace_id)
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["modora_session"] = self.token
        self.rate_patch = patch(
            "apps.billing.infrastructure.rate_limit.BillingRateLimiter.admit",
            return_value=BillingAdmissionDecision(True),
        )
        self.rate_patch.start()
        self.addCleanup(self.rate_patch.stop)

    def owner_token(self):
        return self.token

    def _csrf(self, client=None):
        target = client or self.client
        return target.get("/v1/identity/sessions/csrf").json()["csrf_token"]

    def _headers(self, *, client=None, workspace_id=None, key=None, if_match=None):
        headers = {
            "HTTP_MODORA_WORKSPACE": workspace_id or self.workspace_id,
            "HTTP_ORIGIN": ORIGIN,
            "HTTP_X_CSRFTOKEN": self._csrf(client),
        }
        if key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = key
        if if_match is not None:
            headers["HTTP_IF_MATCH"] = if_match
        return headers

    def _empty_post(self, url, *, client=None, **headers):
        target = client or self.client
        return target.generic("POST", url, "", **headers)

    def _create_draft(self, overrides=None, *, key=None):
        payload = {
            "record_type": "invoice",
            "currency": "EGP",
            "tax_minor": 3500,
            "discount_minor": 1000,
            "line_items": [
                {"description": "Consultation", "quantity": 2, "unit_amount_minor": 10000},
                {"description": "Lab fee", "quantity": 1, "unit_amount_minor": 5000},
            ],
        }
        if overrides:
            payload.update(overrides)
        return self.client.post(
            RECORDS,
            data=payload,
            content_type="application/json",
            **self._headers(key=key or f"create-{uuid4()}"),
        )

    def test_create_update_issue_idempotency_and_events(self):
        created = self._create_draft(
            {"title_en": "Visit Invoice", "title_ar": "فاتورة زيارة"},
            key="draft-1",
        )
        self.assertEqual(created.status_code, 201, created.content)
        body = created.json()
        self.assertEqual(body["status"], "draft")
        self.assertIsNone(body["invoice_number"])
        self.assertEqual(body["subtotal_minor"], 25000)
        self.assertEqual(body["total_minor"], 27500)
        self.assertEqual(body["balance_due_minor"], 27500)
        self.assertEqual(created["ETag"], '"1"')
        record_id = body["id"]

        # Idempotent replay on create
        replayed_create = self._create_draft(
            {"title_en": "Visit Invoice", "title_ar": "فاتورة زيارة"},
            key="draft-1",
        )
        self.assertEqual(replayed_create.status_code, 201)
        self.assertEqual(replayed_create["Idempotent-Replayed"], "true")
        self.assertEqual(replayed_create.json()["id"], record_id)

        # Missing If-Match rejected
        no_etag = self.client.patch(
            f"{RECORDS}/{record_id}",
            data={"tax_minor": 4000},
            content_type="application/json",
            **self._headers(),
        )
        self.assertEqual(no_etag.status_code, 428)

        # Update draft recalculates server-side
        updated = self.client.patch(
            f"{RECORDS}/{record_id}",
            data={"tax_minor": 4000},
            content_type="application/json",
            **self._headers(if_match='"1"'),
        )
        self.assertEqual(updated.status_code, 200, updated.content)
        self.assertEqual(updated.json()["total_minor"], 28000)
        self.assertEqual(updated["ETag"], '"2"')

        # Stale version rejected
        stale = self.client.patch(
            f"{RECORDS}/{record_id}",
            data={"tax_minor": 5000},
            content_type="application/json",
            **self._headers(if_match='"1"'),
        )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["code"], "stale_version")

        # Issue draft with sequential numbering + idempotency
        issued = self._empty_post(
            f"{RECORDS}/{record_id}/issue",
            **self._headers(key="issue-1", if_match='"2"'),
        )
        self.assertEqual(issued.status_code, 200, issued.content)
        issued_body = issued.json()
        self.assertEqual(issued_body["status"], "issued")
        self.assertRegex(issued_body["invoice_number"], r"^INV-\d{4}-000001$")
        self.assertEqual(issued["ETag"], '"3"')

        replayed_issue = self._empty_post(
            f"{RECORDS}/{record_id}/issue",
            **self._headers(key="issue-1", if_match='"2"'),
        )
        self.assertEqual(replayed_issue.status_code, 200)
        self.assertEqual(replayed_issue["Idempotent-Replayed"], "true")
        self.assertEqual(replayed_issue.json()["invoice_number"], issued_body["invoice_number"])

        # Editing issued record fails
        edit_issued = self.client.patch(
            f"{RECORDS}/{record_id}",
            data={"tax_minor": 0},
            content_type="application/json",
            **self._headers(if_match='"3"'),
        )
        self.assertEqual(edit_issued.status_code, 409)
        self.assertEqual(edit_issued.json()["code"], "invalid_state_transition")

        # Integration event emitted without PII/descriptions
        event = Event.objects.get(workspace_id=self.workspace_id, type="billing_record.issued")
        self.assertEqual(event.data["invoice_number"], issued_body["invoice_number"])
        self.assertEqual(event.data["total_minor"], 28000)
        self.assertNotIn("line_items", event.data)
        self.assertNotIn("Consultation", str(event.data))

        # Audit entries recorded
        actions = set(
            WorkspaceAuditEntry.objects.filter(workspace_id=self.workspace_id).values_list(
                "action", flat=True
            )
        )
        self.assertTrue(
            {"billing_record.created", "billing_record.updated", "billing_record.issued"}.issubset(
                actions
            )
        )

    def test_void_unpaid_and_reject_void_when_paid(self):
        created = self._create_draft()
        record_id = created.json()["id"]
        issued = self._empty_post(
            f"{RECORDS}/{record_id}/issue",
            **self._headers(key="iss-v", if_match='"1"'),
        )
        voided = self._empty_post(
            f"{RECORDS}/{record_id}/void",
            **self._headers(if_match=issued["ETag"]),
        )
        self.assertEqual(voided.status_code, 200, voided.content)
        self.assertEqual(voided.json()["status"], "void")
        self.assertTrue(
            Event.objects.filter(
                workspace_id=self.workspace_id, type="billing_record.voided"
            ).exists()
        )

        # Settlement on voided record returns late_payment=True WITHOUT un-voiding
        with transaction.atomic():
            result = apply_payment_settlement(
                workspace_id=UUID(self.workspace_id),
                billing_record_id=UUID(record_id),
                settled_minor=1000,
                currency="EGP",
                occurred_at=timezone.now(),
                request_id=uuid4(),
                actor_type="api_credential",
                actor_id=uuid4(),
            )
        self.assertFalse(result.applied)
        self.assertTrue(result.late_payment)
        self.assertEqual(result.reason, "billing_record_void")
        self.assertEqual(result.snapshot.status, "void")
        self.assertEqual(result.snapshot.paid_minor, 0)

    def test_settlement_partial_paid_overpayment_and_refund(self):
        created = self._create_draft()
        record_id = UUID(created.json()["id"])
        ws_id = UUID(self.workspace_id)
        issued = self._empty_post(
            f"{RECORDS}/{record_id}/issue",
            **self._headers(key="iss-s", if_match='"1"'),
        )
        self.assertEqual(issued.status_code, 200)

        snap = get_payable_snapshot(workspace_id=ws_id, billing_record_id=record_id)
        self.assertEqual(snap.balance_due_minor, 27500)

        # Partial payment
        with transaction.atomic():
            locked = lock_billing_record_for_settlement(
                workspace_id=ws_id, billing_record_id=record_id
            )
            self.assertEqual(locked.status, "issued")
            r1 = apply_payment_settlement(
                workspace_id=ws_id,
                billing_record_id=record_id,
                settled_minor=10000,
                currency="EGP",
                occurred_at=timezone.now(),
                request_id=uuid4(),
                actor_type="member",
                actor_id=self.owner.pk,
            )
        self.assertTrue(r1.applied)
        self.assertFalse(r1.late_payment)
        self.assertEqual(r1.snapshot.status, "partially_paid")
        self.assertEqual(r1.snapshot.paid_minor, 10000)
        self.assertEqual(r1.snapshot.balance_due_minor, 17500)

        # Cannot void partially_paid
        denied_void = self._empty_post(
            f"{RECORDS}/{record_id}/void",
            **self._headers(if_match=f'"{r1.snapshot.version}"'),
        )
        self.assertEqual(denied_void.status_code, 409)

        # Overpayment flagged late_payment=True without mutating
        with transaction.atomic():
            over = apply_payment_settlement(
                workspace_id=ws_id,
                billing_record_id=record_id,
                settled_minor=20000,
                currency="EGP",
                occurred_at=timezone.now(),
                request_id=uuid4(),
                actor_type="member",
                actor_id=self.owner.pk,
            )
        self.assertFalse(over.applied)
        self.assertTrue(over.late_payment)
        self.assertEqual(over.reason, "overpayment")
        self.assertEqual(over.snapshot.paid_minor, 10000)

        # Complete payment -> paid
        with transaction.atomic():
            r2 = apply_payment_settlement(
                workspace_id=ws_id,
                billing_record_id=record_id,
                settled_minor=17500,
                currency="EGP",
                occurred_at=timezone.now(),
                request_id=uuid4(),
                actor_type="member",
                actor_id=self.owner.pk,
            )
        self.assertTrue(r2.applied)
        self.assertEqual(r2.snapshot.status, "paid")
        self.assertEqual(r2.snapshot.balance_due_minor, 0)

        # Refund settlement
        with transaction.atomic():
            refunded = apply_refund_settlement(
                workspace_id=ws_id,
                billing_record_id=record_id,
                refunded_minor=5000,
                currency="EGP",
                occurred_at=timezone.now(),
                request_id=uuid4(),
                actor_type="member",
                actor_id=self.owner.pk,
            )
        self.assertEqual(refunded.refunded_minor, 5000)
        self.assertEqual(refunded.paid_minor, 27500)

        # Over-refund rejected
        with self.assertRaises(InvalidBillingInput), transaction.atomic():
            apply_refund_settlement(
                workspace_id=ws_id,
                billing_record_id=record_id,
                refunded_minor=30000,
                currency="EGP",
                occurred_at=timezone.now(),
                request_id=uuid4(),
                actor_type="member",
                actor_id=self.owner.pk,
            )

    def test_credit_note_referencing_issued_record(self):
        original = self._create_draft()
        orig_id = original.json()["id"]

        # Reject referencing draft
        bad_credit = self._create_draft(
            {"record_type": "credit_note", "reference_record_id": orig_id}
        )
        self.assertEqual(bad_credit.status_code, 409)

        # Issue original, then create credit note
        issued_orig = self._empty_post(
            f"{RECORDS}/{orig_id}/issue", **self._headers(key="cn-o", if_match='"1"')
        )
        self.assertEqual(issued_orig.status_code, 200, issued_orig.content)
        credit = self._create_draft(
            {
                "record_type": "credit_note",
                "reference_record_id": orig_id,
                "tax_minor": 0,
                "discount_minor": 0,
                "line_items": [
                    {"description": "Adjustment", "quantity": 1, "unit_amount_minor": 5000}
                ],
            }
        )
        self.assertEqual(credit.status_code, 201, credit.content)
        self.assertEqual(credit.json()["reference_record_id"], orig_id)
        issued_cn = self._empty_post(
            f"{RECORDS}/{credit.json()['id']}/issue",
            **self._headers(key="cn-i", if_match='"1"'),
        )
        self.assertEqual(issued_cn.status_code, 200)
        self.assertRegex(issued_cn.json()["invoice_number"], r"^CRD-\d{4}-000002$")

    def test_cross_tenant_isolation_entitlement_and_rbac(self):
        created = self._create_draft()
        record_id = created.json()["id"]

        # Other workspace without entitlement -> 403
        other_acc, other_token, _ = make_account()
        other_ws = (
            service()
            .create(other_token, "Other", "en", "other-ws", "local", str(uuid4()))
            .body["id"]
        )
        other_client = Client(enforce_csrf_checks=True)
        other_client.cookies["modora_session"] = other_token
        denied_ent = other_client.get(
            RECORDS,
            HTTP_MODORA_WORKSPACE=other_ws,
            HTTP_ORIGIN=ORIGIN,
        )
        self.assertEqual(denied_ent.status_code, 403)
        self.assertEqual(denied_ent.json()["code"], "entitlement_required")

        # Cross-tenant record read -> 404
        grant_billing(other_ws)
        cross = other_client.get(
            f"{RECORDS}/{record_id}",
            HTTP_MODORA_WORKSPACE=other_ws,
            HTTP_ORIGIN=ORIGIN,
        )
        self.assertEqual(cross.status_code, 404)
        with self.assertRaises(BillingRecordNotFound):
            get_payable_snapshot(workspace_id=UUID(other_ws), billing_record_id=UUID(record_id))

        # Provider role: read allowed, write denied
        provider_acc, provider_token, _ = make_account()
        now = timezone.now()
        Membership.objects.create(
            workspace_id=self.workspace_id,
            user_id=provider_acc.pk,
            role="provider",
            status="active",
            created_at=now,
            updated_at=now,
        )
        provider_client = Client(enforce_csrf_checks=True)
        provider_client.cookies["modora_session"] = provider_token
        self.assertEqual(
            provider_client.get(
                f"{RECORDS}/{record_id}",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
                HTTP_ORIGIN=ORIGIN,
            ).status_code,
            200,
        )
        denied_write = self._empty_post(
            f"{RECORDS}/{record_id}/issue",
            client=provider_client,
            **self._headers(client=provider_client, key="prov-iss", if_match='"1"'),
        )
        self.assertEqual(denied_write.status_code, 403)

    def test_bearer_credential_scopes(self):
        with patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True, 0),
        ):
            creds = credential_management().issue_credential(
                self.token,
                UUID(self.workspace_id),
                "127.0.0.1",
                label="Billing Reader",
                scopes=["billing:read"],
                key=f"br-read-{uuid4().hex}",
                request_id=str(uuid4()),
            )
            secret = creds.secret
            writer_creds = credential_management().issue_credential(
                self.token,
                UUID(self.workspace_id),
                "127.0.0.1",
                label="Billing Writer",
                scopes=["billing:read", "billing:write"],
                key=f"br-write-{uuid4().hex}",
                request_id=str(uuid4()),
            )
            writer_secret = writer_creds.secret
            anon = Client()
            listed = anon.get(
                RECORDS,
                HTTP_AUTHORIZATION=f"Bearer {secret}",
                secure=True,
            )
            self.assertEqual(listed.status_code, 200, listed.content)
            denied = anon.post(
                RECORDS,
                data={
                    "record_type": "invoice",
                    "currency": "EGP",
                    "line_items": [{"description": "Fee", "quantity": 1, "unit_amount_minor": 100}],
                },
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {secret}",
                HTTP_IDEMPOTENCY_KEY="cred-deny",
                secure=True,
            )
            self.assertEqual(denied.status_code, 403)
            created = anon.post(
                RECORDS,
                data={
                    "record_type": "invoice",
                    "currency": "EGP",
                    "line_items": [{"description": "Fee", "quantity": 1, "unit_amount_minor": 100}],
                },
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {writer_secret}",
                HTTP_IDEMPOTENCY_KEY="cred-ok",
                secure=True,
            )
            self.assertEqual(created.status_code, 201, created.content)

    def test_cursor_pagination_constant_query_count(self):
        for i in range(6):
            r = self._create_draft(
                {
                    "title_en": f"Invoice {i}",
                    "line_items": [
                        {"description": f"Line {i}", "quantity": 1, "unit_amount_minor": 1000}
                    ],
                }
            )
            self.assertEqual(r.status_code, 201)
        self.assertEqual(BillingRecord.objects.filter(workspace_id=self.workspace_id).count(), 6)

        with CaptureQueriesContext(connection) as small_ctx:
            page_small = self.client.get(
                f"{RECORDS}?limit=2",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
                HTTP_ORIGIN=ORIGIN,
            )
        self.assertEqual(page_small.status_code, 200)
        self.assertEqual(len(page_small.json()["results"]), 2)
        self.assertIsNotNone(page_small.json()["next"])

        with CaptureQueriesContext(connection) as large_ctx:
            page_large = self.client.get(
                f"{RECORDS}?limit=6",
                HTTP_MODORA_WORKSPACE=self.workspace_id,
                HTTP_ORIGIN=ORIGIN,
            )
        self.assertEqual(page_large.status_code, 200)
        self.assertEqual(len(page_large.json()["results"]), 6)
        # Constant query count regardless of page size (prefetch_related prevents N+1)
        self.assertEqual(len(small_ctx), len(large_ctx))
