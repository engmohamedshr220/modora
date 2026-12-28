"""Integration tests for provider-neutral refunds (P10.03)."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from django.db import connections
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.billing.models import BillingRecord
from apps.integrations.application.credential_types import CredentialAdmission
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.payments.gateways.sandbox import SandboxGatewayAdapter
from apps.payments.models import PaymentAttempt, Refund
from apps.payments.tasks import reconcile_unknown_refunds
from apps.payments.tests.helpers import (
    ORIGIN,
    TEST_FERNET_KEY,
    TEST_WEBHOOK_SECRET,
    add_member,
    create_issued_billing_record,
    make_workspace_with_payments,
    patch_payments_rate_limiter,
    patch_payments_webhook_rate_limiter,
    session_client,
    signed_webhook_request,
)
from apps.workspaces.models import WorkspaceAuditEntry


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    PAYMENT_GATEWAY_SECRET_KEY=TEST_FERNET_KEY,
    PAYMENTS_SANDBOX_ENABLED=True,
)
class RefundsAPITests(TransactionTestCase):
    def setUp(self):
        self.owner, self.owner_token, self.workspace_id = make_workspace_with_payments()
        _, self.receptionist_token, _ = add_member(self.workspace_id, "receptionist")
        for patcher in (patch_payments_rate_limiter(), patch_payments_webhook_rate_limiter()):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _settled_attempt(self, *, amount_minor=25000, void_before_settle=False, credentials=None):
        client, headers = session_client(self.owner_token, self.workspace_id)
        cfg = client.post(
            "/v1/payment_gateways",
            data={
                "provider": "sandbox",
                "merchant_ref": f"merch_{uuid4().hex[:8]}",
                "label": "Sandbox",
                "credentials": credentials or {"api_key": "sb_key"},
                "webhook_secret": TEST_WEBHOOK_SECRET,
                "is_default": True,
            },
            content_type="application/json",
            **headers,
        ).json()
        record = create_issued_billing_record(
            self.owner_token, self.workspace_id, amount_minor=amount_minor
        )
        attempt = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id), "gateway_config_id": cfg["id"]},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"chk-{uuid4().hex}",
            **headers,
        ).json()
        if void_before_settle:
            BillingRecord.objects.filter(pk=record.id).update(
                status="void", voided_at=timezone.now()
            )
        signed_webhook_request(
            Client(),
            cfg["id"],
            {
                "event_id": f"evt_{uuid4().hex[:10]}",
                "event_type": "payment.succeeded",
                "merchant_ref": cfg["merchant_ref"],
                "internal_reference": attempt["internal_reference"],
                "provider_tx_ref": attempt["provider_tx_ref"],
                "amount_minor": attempt["amount_minor"],
                "currency": attempt["currency"],
                "status": "succeeded",
                "failure_code": None,
            },
        )
        return cfg, record, PaymentAttempt.objects.get(pk=attempt["id"])

    def _create_unknown_refund(self, verify_status):
        _, record, attempt = self._settled_attempt(
            credentials={
                "mock_refund_status": "timeout",
                "mock_verify_refund_status": verify_status,
            }
        )
        owner_client, owner_headers = session_client(self.owner_token, self.workspace_id)
        response = owner_client.post(
            f"/v1/payments/attempts/{attempt.id}/refunds",
            data={"amount_minor": 15000, "reason_code": "customer_request"},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"refund-{uuid4().hex}",
            **owner_headers,
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["status"], "unknown")
        return record, attempt, response.json()["id"]

    def test_owner_reconciliation_finalizes_once_and_conceals_scoped_refunds(self):
        record, _, refund_id = self._create_unknown_refund("succeeded")
        path = f"/v1/payments/refunds/{refund_id}/reconcile"
        receptionist, headers = session_client(self.receptionist_token, self.workspace_id)
        self.assertEqual(
            receptionist.post(path, "", "application/json", **headers).status_code, 403
        )
        _, outside_token, outside_workspace = make_workspace_with_payments()
        outside, headers = session_client(outside_token, outside_workspace)
        self.assertEqual(outside.post(path, "", "application/json", **headers).status_code, 404)

        barrier = Barrier(2)
        original = SandboxGatewayAdapter.verify_refund

        def simultaneous_verification(adapter, request, credentials):
            barrier.wait(timeout=5)
            return original(adapter, request, credentials)

        def reconcile():
            try:
                owner, headers = session_client(self.owner_token, self.workspace_id)
                return owner.post(path, "", "application/json", **headers)
            finally:
                connections.close_all()

        with (
            patch.object(SandboxGatewayAdapter, "verify_refund", simultaneous_verification),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            responses = [pool.submit(reconcile), pool.submit(reconcile)]
            for future in responses:
                response = future.result(timeout=20)
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(response.json()["status"], "succeeded")
        owner, headers = session_client(self.owner_token, self.workspace_id)
        response = owner.post(path, "", "application/json", **headers)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["status"], "succeeded")
        self.assertTrue(response.json()["provider_refund_ref"])
        self.assertEqual(reconcile_unknown_refunds(), 0)
        record.refresh_from_db()
        self.assertEqual(record.refunded_minor, 15000)
        self.assertEqual(Event.objects.filter(type="payment.refunded").count(), 1)
        self.assertEqual(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id,
                action="payment.refunded",
                changed_fields__refund_id=refund_id,
                changed_fields__source="verification",
            ).count(),
            1,
        )

    def test_worker_releases_quota_after_definitive_failure_only(self):
        record, attempt, refund_id = self._create_unknown_refund("failed")
        owner, headers = session_client(self.owner_token, self.workspace_id)

        def submit():
            return owner.post(
                f"/v1/payments/attempts/{attempt.id}/refunds",
                data={"amount_minor": 15000, "reason_code": "customer_request"},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=f"refund-{uuid4().hex}",
                **headers,
            )

        self.assertEqual(submit().json()["code"], "refund_limit_exceeded")
        self.assertEqual(reconcile_unknown_refunds(), 1)
        self.assertEqual(reconcile_unknown_refunds(), 0)
        self.assertEqual(Refund.objects.get(pk=refund_id).status, "failed")
        self.assertEqual(submit().status_code, 201)
        record.refresh_from_db()
        self.assertEqual(record.refunded_minor, 0)
        self.assertEqual(Event.objects.filter(type="payment.refunded").count(), 0)
        self.assertTrue(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id,
                action="payment.reconciled",
                changed_fields__refund_id=refund_id,
            ).exists()
        )

    def test_verification_timeout_leaves_refund_reserved(self):
        record, _, refund_id = self._create_unknown_refund("timeout")
        owner, headers = session_client(self.owner_token, self.workspace_id)
        response = owner.post(
            f"/v1/payments/refunds/{refund_id}/reconcile", "", "application/json", **headers
        )
        self.assertEqual(response.status_code, 504, response.content)
        self.assertEqual(reconcile_unknown_refunds(), 0)
        self.assertEqual(Refund.objects.get(pk=refund_id).status, "unknown")
        record.refresh_from_db()
        self.assertEqual(record.refunded_minor, 0)

    def test_partial_and_full_refunds_enforce_cumulative_cap(self):
        _, record, attempt = self._settled_attempt(amount_minor=25000)
        client, headers = session_client(self.owner_token, self.workspace_id)

        r1 = client.post(
            f"/v1/payments/attempts/{attempt.id}/refunds",
            data={"amount_minor": 10000, "reason_code": "customer_request"},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"ref-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(r1.status_code, 201, r1.content)
        self.assertEqual(r1.json()["status"], "succeeded")
        self.assertEqual(r1.json()["amount_minor"], 10000)
        record.refresh_from_db()
        self.assertEqual(record.refunded_minor, 10000)

        r2 = client.post(
            f"/v1/payments/attempts/{attempt.id}/refunds",
            data={"amount_minor": 15000, "reason_code": "service_cancelled"},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"ref-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(r2.status_code, 201, r2.content)
        record.refresh_from_db()
        self.assertEqual(record.refunded_minor, 25000)

        over = client.post(
            f"/v1/payments/attempts/{attempt.id}/refunds",
            data={"amount_minor": 1, "reason_code": "other"},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"ref-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(over.status_code, 409)
        self.assertEqual(over.json()["code"], "refund_limit_exceeded")

        # Historical attempt amount stays immutable.
        attempt.refresh_from_db()
        self.assertEqual(attempt.amount_minor, 25000)
        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace_id, type="payment.refunded").count(),
            2,
        )

    def test_non_owner_denied_and_bearer_refund_scope_allowed(self):
        _, _, attempt = self._settled_attempt(amount_minor=10000)
        rec_client, rec_headers = session_client(self.receptionist_token, self.workspace_id)
        denied = rec_client.post(
            f"/v1/payments/attempts/{attempt.id}/refunds",
            data={"amount_minor": 5000, "reason_code": "customer_request"},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"ref-{uuid4().hex}",
            **rec_headers,
        )
        self.assertEqual(denied.status_code, 403)

        from unittest.mock import patch

        with patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True, 0),
        ):
            issued = credential_management().issue_credential(
                self.owner_token,
                self.workspace_id,
                "127.0.0.1",
                label="Refund Integration",
                scopes=["payments:read", "payments:refund"],
                key=f"ref-br-key-{uuid4().hex}",
                request_id=str(uuid4()),
            )
            api_client = Client()
            ok = api_client.post(
                f"/v1/payments/attempts/{attempt.id}/refunds",
                data={"amount_minor": 5000, "reason_code": "duplicate"},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {issued.secret}",
                HTTP_IDEMPOTENCY_KEY=f"ref-br-{uuid4().hex}",
                secure=True,
            )
        self.assertEqual(ok.status_code, 201, ok.content)

    def test_late_payment_refund_does_not_underflow_billing_record(self):
        _, record, attempt = self._settled_attempt(amount_minor=15000, void_before_settle=True)
        self.assertEqual(attempt.reconciliation_status, "late_payment_review_required")
        self.assertEqual(record.paid_minor, 0)

        client, headers = session_client(self.owner_token, self.workspace_id)
        res = client.post(
            f"/v1/payments/attempts/{attempt.id}/refunds",
            data={"reason_code": "late_payment"},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"late-ref-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(res.json()["amount_minor"], 15000)
        record.refresh_from_db()
        self.assertEqual(record.status, "void")
        self.assertEqual(record.paid_minor, 0)
        self.assertEqual(record.refunded_minor, 0)
        self.assertEqual(Refund.objects.filter(payment_attempt=attempt).count(), 1)

    def test_failed_refund_releases_reserved_balance(self):
        _, _, attempt = self._settled_attempt(
            amount_minor=10000,
            credentials={"api_key": "sb_key", "mock_refund_status": "failed"},
        )
        client, headers = session_client(self.owner_token, self.workspace_id)
        failed = client.post(
            f"/v1/payments/attempts/{attempt.id}/refunds",
            data={"amount_minor": 10000, "reason_code": "other"},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"fail-ref-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(failed.status_code, 201)
        self.assertEqual(failed.json()["status"], "failed")
        # Can retry another refund for full amount because failed released the reservation.
        retry = client.post(
            f"/v1/payments/attempts/{attempt.id}/refunds",
            data={"amount_minor": 10000, "reason_code": "other"},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"fail-ref-2-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(retry.status_code, 201)

    def test_refund_adapter_rejection_unexpected_error_and_midcall_revocation(self):
        from unittest.mock import patch

        from apps.payments.domain.errors import GatewayRejectedError
        from apps.workspaces.models import Membership

        # 1. GatewayRejectedError marks refund failed and releases quota + idempotency.
        _, record, attempt = self._settled_attempt(amount_minor=10000)
        client, headers = session_client(self.owner_token, self.workspace_id)
        rej_key = f"rej-ref-{uuid4().hex}"
        with patch(
            "apps.payments.gateways.sandbox.SandboxGatewayAdapter.refund_payment",
            side_effect=GatewayRejectedError("provider_declined"),
        ):
            rej = client.post(
                f"/v1/payments/attempts/{attempt.id}/refunds",
                data={"amount_minor": 10000, "reason_code": "other"},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=rej_key,
                **headers,
            )
        self.assertEqual(rej.status_code, 201)
        self.assertEqual(rej.json()["status"], "failed")
        self.assertEqual(rej.json()["failure_code"], "provider_declined")
        record.refresh_from_db()
        self.assertEqual(record.refunded_minor, 0)

        # 2. Unexpected adapter error marks refund unknown (never leaks raw message) & reserves quota.
        with patch(
            "apps.payments.gateways.sandbox.SandboxGatewayAdapter.refund_payment",
            side_effect=RuntimeError("secret_internal_stack_detail"),
        ):
            unk = client.post(
                f"/v1/payments/attempts/{attempt.id}/refunds",
                data={"amount_minor": 6000, "reason_code": "other"},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=f"unk-ref-{uuid4().hex}",
                **headers,
            )
        self.assertEqual(unk.status_code, 201)
        self.assertEqual(unk.json()["status"], "unknown")
        self.assertEqual(unk.json()["failure_code"], "gateway_error")
        self.assertNotIn("secret_internal_stack_detail", unk.content.decode())

        # Only 4000 remaining refundable because unknown (6000) is reserved.
        over = client.post(
            f"/v1/payments/attempts/{attempt.id}/refunds",
            data={"amount_minor": 5000, "reason_code": "other"},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"unk-over-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(over.status_code, 409)
        self.assertEqual(over.json()["code"], "refund_limit_exceeded")

        # 3. Mid-call membership revocation during Phase 2 does NOT drop a settled provider refund.
        from apps.payments.domain.gateway import RefundResult

        def revoke_and_succeed(req, creds):
            Membership.objects.filter(workspace_id=self.workspace_id, user=self.owner).update(
                status="revoked"
            )
            return RefundResult(status="succeeded", provider_refund_ref=f"sb_rev_{uuid4().hex[:8]}")

        with patch(
            "apps.payments.gateways.sandbox.SandboxGatewayAdapter.refund_payment",
            side_effect=revoke_and_succeed,
        ):
            ok = client.post(
                f"/v1/payments/attempts/{attempt.id}/refunds",
                data={"amount_minor": 4000, "reason_code": "customer_request"},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=f"rev-ref-{uuid4().hex}",
                **headers,
            )
        self.assertEqual(ok.status_code, 201, ok.content)
        self.assertEqual(ok.json()["status"], "succeeded")
        record.refresh_from_db()
        self.assertEqual(record.refunded_minor, 4000)
