"""Integration tests for verified payment webhooks, late payments, and reconciliation (P10.02)."""

from datetime import timedelta
from uuid import uuid4

from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.billing.models import BillingRecord
from apps.integrations.models import Event
from apps.payments.models import PaymentAttempt, PaymentWebhookEvent
from apps.payments.tasks import reconcile_unknown_payments
from apps.payments.tests.helpers import (
    ORIGIN,
    TEST_FERNET_KEY,
    TEST_WEBHOOK_SECRET,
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
class WebhooksAndReconciliationTests(TransactionTestCase):
    def setUp(self):
        self.owner, self.owner_token, self.workspace_id = make_workspace_with_payments()
        for patcher in (patch_payments_rate_limiter(), patch_payments_webhook_rate_limiter()):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _setup_checkout(self, *, amount_minor=25000, credentials=None):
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
        return cfg, record, attempt

    def _webhook_payload(self, cfg, attempt, **overrides):
        base = {
            "event_id": f"evt_{uuid4().hex[:10]}",
            "event_type": "payment.succeeded",
            "merchant_ref": cfg["merchant_ref"],
            "internal_reference": attempt["internal_reference"],
            "provider_tx_ref": attempt["provider_tx_ref"],
            "amount_minor": attempt["amount_minor"],
            "currency": attempt["currency"],
            "status": "succeeded",
            "failure_code": None,
        }
        base.update(overrides)
        return base

    def test_valid_webhook_settles_and_duplicates_deduplicate(self):
        cfg, record, attempt = self._setup_checkout()
        payload = self._webhook_payload(cfg, attempt)
        public = Client()
        first = signed_webhook_request(public, cfg["id"], payload)
        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(
            first.json(), {"received": True, "deduplicated": False, "outcome": "applied"}
        )

        record.refresh_from_db()
        self.assertEqual(record.status, "paid")
        self.assertEqual(record.paid_minor, 25000)
        db_attempt = PaymentAttempt.objects.get(pk=attempt["id"])
        self.assertEqual(db_attempt.status, "succeeded")
        self.assertEqual(db_attempt.reconciliation_status, "none")

        # Duplicate delivery -> deduplicated=True, zero double mutation or duplicate event.
        dup = signed_webhook_request(public, cfg["id"], payload)
        self.assertEqual(dup.status_code, 200)
        self.assertTrue(dup.json()["deduplicated"])
        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace_id, type="payment.succeeded").count(),
            1,
        )
        self.assertEqual(PaymentWebhookEvent.objects.count(), 1)

        # Out-of-order failed webhook preserves succeeded state.
        ooo = self._webhook_payload(
            cfg, attempt, event_type="payment.failed", status="failed", failure_code="late_fail"
        )
        ooo_res = signed_webhook_request(public, cfg["id"], ooo)
        self.assertEqual(ooo_res.status_code, 200)
        self.assertEqual(ooo_res.json()["outcome"], "ignored_terminal")
        db_attempt.refresh_from_db()
        self.assertEqual(db_attempt.status, "succeeded")

    def test_forged_signature_and_mismatched_payload_rejected(self):
        cfg, record, attempt = self._setup_checkout()
        public = Client()
        payload = self._webhook_payload(cfg, attempt)

        bad_sig = signed_webhook_request(
            public, cfg["id"], payload, signature_override="sha256=" + "a" * 64
        )
        self.assertEqual(bad_sig.status_code, 401)
        self.assertEqual(bad_sig.json()["code"], "invalid_webhook_signature")

        wrong_amount = signed_webhook_request(
            public, cfg["id"], self._webhook_payload(cfg, attempt, amount_minor=100)
        )
        self.assertEqual(wrong_amount.status_code, 400)
        self.assertEqual(wrong_amount.json()["code"], "webhook_payload_mismatch")

        wrong_currency = signed_webhook_request(
            public, cfg["id"], self._webhook_payload(cfg, attempt, currency="USD")
        )
        self.assertEqual(wrong_currency.status_code, 400)

        wrong_merchant = signed_webhook_request(
            public, cfg["id"], self._webhook_payload(cfg, attempt, merchant_ref="other_merchant")
        )
        self.assertEqual(wrong_merchant.status_code, 400)

        record.refresh_from_db()
        self.assertEqual(record.status, "issued")
        self.assertEqual(PaymentWebhookEvent.objects.count(), 0)
        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace_id, type="payment.succeeded").count(),
            0,
        )

    def test_late_payment_on_void_record_flags_review_without_unvoiding(self):
        cfg, record, attempt = self._setup_checkout()
        # Void the billing record before provider callback arrives.
        BillingRecord.objects.filter(pk=record.id).update(status="void", voided_at=timezone.now())

        public = Client()
        res = signed_webhook_request(public, cfg["id"], self._webhook_payload(cfg, attempt))
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["outcome"], "late_payment_flagged")

        record.refresh_from_db()
        self.assertEqual(record.status, "void")
        self.assertEqual(record.paid_minor, 0)

        db_attempt = PaymentAttempt.objects.get(pk=attempt["id"])
        self.assertEqual(db_attempt.status, "succeeded")
        self.assertEqual(db_attempt.reconciliation_status, "late_payment_review_required")
        self.assertTrue(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action="payment.late_flagged"
            ).exists()
        )

        # Resolve late-payment flag with If-Match.
        client, headers = session_client(self.owner_token, self.workspace_id)
        resolved = client.post(
            f"/v1/payments/attempts/{attempt['id']}/resolve_reconciliation",
            data={"resolution_code": "manual_credit"},
            content_type="application/json",
            HTTP_IF_MATCH=f'"{db_attempt.version}"',
            **headers,
        )
        self.assertEqual(resolved.status_code, 200, resolved.content)
        self.assertEqual(resolved.json()["reconciliation_status"], "resolved")
        self.assertTrue(
            WorkspaceAuditEntry.objects.filter(
                workspace_id=self.workspace_id, action="payment.reconciled"
            ).exists()
        )

    def test_manual_and_celery_reconciliation_settle_unknown_attempt(self):
        cfg, record, attempt = self._setup_checkout(
            credentials={"api_key": "sb_key", "mock_verify_status": "succeeded"}
        )
        # Age the attempt past timeout threshold so the Celery sweep marks it unknown and reconciles.
        PaymentAttempt.objects.filter(pk=attempt["id"]).update(
            initiated_at=timezone.now() - timedelta(minutes=30)
        )
        summary = reconcile_unknown_payments(batch_size=10)
        self.assertEqual(summary["marked_unknown"], 1)
        self.assertEqual(summary["reconciled"], 1)

        record.refresh_from_db()
        self.assertEqual(record.status, "paid")
        self.assertEqual(PaymentAttempt.objects.get(pk=attempt["id"]).status, "succeeded")

    def test_elapsed_checkout_keeps_balance_reserved_and_accepts_late_authoritative_success(self):
        cfg, record, attempt = self._setup_checkout()
        PaymentAttempt.objects.filter(pk=attempt["id"]).update(
            initiated_at=timezone.now() - timedelta(minutes=30)
        )
        summary = reconcile_unknown_payments()
        self.assertEqual(summary["marked_unknown"], 1)
        self.assertEqual(summary["reconciled"], 0)
        client, headers = session_client(self.owner_token, self.workspace_id)
        blocked = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id)},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"chk-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(blocked.status_code, 409, blocked.content)
        self.assertEqual(blocked.json()["code"], "reconciliation_required")
        payload = self._webhook_payload(cfg, attempt)
        first = signed_webhook_request(Client(), cfg["id"], payload)
        self.assertEqual(first.json()["outcome"], "applied")
        duplicate = signed_webhook_request(Client(), cfg["id"], payload)
        self.assertTrue(duplicate.json()["deduplicated"])
        record.refresh_from_db()
        self.assertEqual(record.paid_minor, 25000)

    def test_authoritative_failure_releases_balance_and_contradictory_success_needs_refund(self):
        cfg, record, attempt = self._setup_checkout()
        expired = self._webhook_payload(cfg, attempt, status="failed", failure_code="expired")
        first = signed_webhook_request(Client(), cfg["id"], expired)
        self.assertEqual(first.json()["outcome"], "applied")
        client, headers = session_client(self.owner_token, self.workspace_id)
        retry = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id)},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"chk-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(retry.status_code, 201, retry.content)
        late = signed_webhook_request(Client(), cfg["id"], self._webhook_payload(cfg, attempt))
        self.assertEqual(late.json()["outcome"], "late_payment_flagged")
        original = PaymentAttempt.objects.get(pk=attempt["id"])
        self.assertEqual(original.reconciliation_status, "late_payment_review_required")
        record.refresh_from_db()
        self.assertEqual(record.paid_minor, 0)

        replacement = signed_webhook_request(
            Client(), cfg["id"], self._webhook_payload(cfg, retry.json())
        )
        self.assertEqual(replacement.json()["outcome"], "applied")
        record.refresh_from_db()
        self.assertEqual(record.paid_minor, 25000)
