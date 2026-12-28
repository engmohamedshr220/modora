"""PostgreSQL concurrency tests and P10 Exit Check (TransactionTestCase)."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from django.db import close_old_connections, connections
from django.test import Client, TransactionTestCase, override_settings
from django.utils import timezone

from apps.billing.models import BillingRecord
from apps.integrations.models import Event, WebhookDelivery, WebhookEndpoint
from apps.payments.models import PaymentAttempt, Refund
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


@override_settings(
    ALLOWED_HOSTS=["testserver"],
    REGISTRATION_ORIGIN=ORIGIN,
    PLATFORM_SESSION_LOOPBACK_HTTP=True,
    CSRF_COOKIE_SECURE=False,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
    PAYMENT_GATEWAY_SECRET_KEY=TEST_FERNET_KEY,
    PAYMENTS_SANDBOX_ENABLED=True,
)
class PaymentsConcurrencyAndExitCheckTests(TransactionTestCase):
    def setUp(self):
        self.owner, self.owner_token, self.workspace_id = make_workspace_with_payments()
        for patcher in (patch_payments_rate_limiter(), patch_payments_webhook_rate_limiter()):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _run_concurrent(self, fn1, fn2):
        barrier = Barrier(2)

        def wrap(fn):
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                return fn()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(wrap, fn1)
            f2 = pool.submit(wrap, fn2)
            return f1.result(timeout=20), f2.result(timeout=20)

    def _create_sandbox_config(self):
        client, headers = session_client(self.owner_token, self.workspace_id)
        return client.post(
            "/v1/payment_gateways",
            data={
                "provider": "sandbox",
                "merchant_ref": f"merch_{uuid4().hex[:8]}",
                "label": "Sandbox",
                "credentials": {"api_key": "sb_key"},
                "webhook_secret": TEST_WEBHOOK_SECRET,
                "is_default": True,
            },
            content_type="application/json",
            **headers,
        ).json()

    def test_concurrent_checkout_idempotency(self):
        cfg = self._create_sandbox_config()
        record = create_issued_billing_record(self.owner_token, self.workspace_id)
        shared_key = f"race-chk-{uuid4().hex}"

        def submit():
            client, headers = session_client(self.owner_token, self.workspace_id)
            res = client.post(
                "/v1/payments/checkout",
                data={"billing_record_id": str(record.id), "gateway_config_id": cfg["id"]},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=shared_key,
                **headers,
            )
            return res.status_code, res.json()

        r1, r2 = self._run_concurrent(submit, submit)
        statuses = sorted([r1[0], r2[0]])
        # Either one wins and the other gets 409 idempotency_in_progress, or replay returns 201.
        self.assertIn(statuses[1], (201, 409))
        self.assertEqual(statuses[0], 201)
        self.assertEqual(PaymentAttempt.objects.filter(workspace_id=self.workspace_id).count(), 1)

    def test_distinct_keys_and_gateway_configs_share_the_same_payable_balance(self):
        first_config = self._create_sandbox_config()
        second_config = self._create_sandbox_config()
        record = create_issued_billing_record(
            self.owner_token, self.workspace_id, amount_minor=25000
        )

        def submit(config, amount=None):
            client, headers = session_client(self.owner_token, self.workspace_id)
            return client.post(
                "/v1/payments/checkout",
                data={
                    "billing_record_id": str(record.id),
                    "gateway_config_id": config["id"],
                    "amount_minor": amount,
                },
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=f"reserve-{uuid4().hex}",
                **headers,
            )

        first, second = self._run_concurrent(
            lambda: submit(first_config, 15000), lambda: submit(second_config, 15000)
        )
        self.assertEqual(sorted([first.status_code, second.status_code]), [201, 409])
        rejected = first if first.status_code == 409 else second
        self.assertEqual(rejected.json()["code"], "reconciliation_required")
        accepted = second if first.status_code == 409 else first
        available = submit(second_config)
        self.assertEqual(available.status_code, 201, available.content)
        self.assertEqual(available.json()["amount_minor"], 10000)
        self.assertEqual(submit(first_config).status_code, 409)
        self.assertEqual(
            sorted(PaymentAttempt.objects.values_list("amount_minor", flat=True)), [10000, 15000]
        )
        self.assertEqual(accepted.json()["amount_minor"], 15000)

    def test_concurrent_duplicate_webhooks_settle_once(self):
        cfg = self._create_sandbox_config()
        record = create_issued_billing_record(self.owner_token, self.workspace_id)
        client, headers = session_client(self.owner_token, self.workspace_id)
        attempt = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id), "gateway_config_id": cfg["id"]},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"wh-race-{uuid4().hex}",
            **headers,
        ).json()
        payload = {
            "event_id": f"evt_race_{uuid4().hex[:8]}",
            "event_type": "payment.succeeded",
            "merchant_ref": cfg["merchant_ref"],
            "internal_reference": attempt["internal_reference"],
            "provider_tx_ref": attempt["provider_tx_ref"],
            "amount_minor": attempt["amount_minor"],
            "currency": attempt["currency"],
            "status": "succeeded",
            "failure_code": None,
        }

        def deliver():
            res = signed_webhook_request(Client(), cfg["id"], payload)
            return res.status_code, res.json()

        r1, r2 = self._run_concurrent(deliver, deliver)
        self.assertEqual(r1[0], 200)
        self.assertEqual(r2[0], 200)
        dedup_flags = sorted([r1[1]["deduplicated"], r2[1]["deduplicated"]])
        self.assertEqual(dedup_flags, [False, True])
        record.refresh_from_db()
        self.assertEqual(record.paid_minor, 25000)
        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace_id, type="payment.succeeded").count(),
            1,
        )

    def test_concurrent_over_refund_only_one_wins(self):
        cfg = self._create_sandbox_config()
        record = create_issued_billing_record(
            self.owner_token, self.workspace_id, amount_minor=25000
        )
        client, headers = session_client(self.owner_token, self.workspace_id)
        attempt = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id), "gateway_config_id": cfg["id"]},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"rf-chk-{uuid4().hex}",
            **headers,
        ).json()
        signed_webhook_request(
            Client(),
            cfg["id"],
            {
                "event_id": f"evt_rf_{uuid4().hex[:8]}",
                "event_type": "payment.succeeded",
                "merchant_ref": cfg["merchant_ref"],
                "internal_reference": attempt["internal_reference"],
                "provider_tx_ref": attempt["provider_tx_ref"],
                "amount_minor": 25000,
                "currency": "EGP",
                "status": "succeeded",
                "failure_code": None,
            },
        )

        def refund_20k(key):
            c, h = session_client(self.owner_token, self.workspace_id)
            res = c.post(
                f"/v1/payments/attempts/{attempt['id']}/refunds",
                data={"amount_minor": 20000, "reason_code": "customer_request"},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=key,
                **h,
            )
            return res.status_code, res.json()

        r1, r2 = self._run_concurrent(
            lambda: refund_20k(f"k1-{uuid4().hex}"),
            lambda: refund_20k(f"k2-{uuid4().hex}"),
        )
        statuses = sorted([r1[0], r2[0]])
        self.assertEqual(statuses, [201, 409])
        loser = r1 if r1[0] == 409 else r2
        self.assertEqual(loser[1]["code"], "refund_limit_exceeded")
        self.assertEqual(Refund.objects.filter(status="succeeded").count(), 1)
        record.refresh_from_db()
        self.assertEqual(record.refunded_minor, 20000)

    def test_p10_exit_check_outbound_events_and_void_protection(self):
        """P10 Exit Check: outbound events fire independently; duplicates & void records safe."""
        now = timezone.now()
        endpoint = WebhookEndpoint.objects.create(
            workspace_id=self.workspace_id,
            label="ERP Listener",
            url="https://erp.example.com/webhooks/modora",
            event_types=["payment.succeeded", "payment.refunded"],
            status="active",
            created_at=now,
            updated_at=now,
        )
        cfg = self._create_sandbox_config()
        record = create_issued_billing_record(
            self.owner_token, self.workspace_id, amount_minor=30000
        )
        client, headers = session_client(self.owner_token, self.workspace_id)
        attempt = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id), "gateway_config_id": cfg["id"]},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"exit-{uuid4().hex}",
            **headers,
        ).json()

        # Void the billing record before late callback arrives.
        BillingRecord.objects.filter(pk=record.id).update(status="void", voided_at=now)
        payload = {
            "event_id": f"evt_exit_{uuid4().hex[:8]}",
            "event_type": "payment.succeeded",
            "merchant_ref": cfg["merchant_ref"],
            "internal_reference": attempt["internal_reference"],
            "provider_tx_ref": attempt["provider_tx_ref"],
            "amount_minor": 30000,
            "currency": "EGP",
            "status": "succeeded",
            "failure_code": None,
        }
        first = signed_webhook_request(Client(), cfg["id"], payload)
        dup = signed_webhook_request(Client(), cfg["id"], payload)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["outcome"], "late_payment_flagged")
        self.assertTrue(dup.json()["deduplicated"])

        # Void record MUST remain void.
        record.refresh_from_db()
        self.assertEqual(record.status, "void")
        self.assertEqual(record.paid_minor, 0)

        # Outbound WebhookDelivery row fired independently ONCE for payment.succeeded.
        deliveries = WebhookDelivery.objects.filter(endpoint=endpoint)
        self.assertEqual(deliveries.count(), 1)
        self.assertEqual(deliveries.first().event.type, "payment.succeeded")
        self.assertEqual(
            deliveries.first().event.data["reconciliation_status"],
            "late_payment_review_required",
        )
        # Refunding the late payment emits an independent payment.refunded outbound delivery.
        ref_res = client.post(
            f"/v1/payments/attempts/{attempt['id']}/refunds",
            data={"reason_code": "late_payment"},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"exit-ref-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(ref_res.status_code, 201)
        self.assertEqual(WebhookDelivery.objects.filter(endpoint=endpoint).count(), 2)
