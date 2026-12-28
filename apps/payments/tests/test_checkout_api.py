"""Integration & security tests for gateway configs and provider-neutral checkout (P10.01)."""

from uuid import uuid4

from django.db import connection
from django.test import TransactionTestCase, override_settings

from apps.billing.models import BillingRecord
from apps.integrations.application.credential_types import CredentialAdmission
from apps.integrations.bootstrap import credential_management
from apps.integrations.models import Event
from apps.payments.application.ports import PaymentSessionActor
from apps.payments.bootstrap import payment_service
from apps.payments.models import MerchantGatewayConfig, PaymentAttempt
from apps.payments.tests.helpers import (
    ORIGIN,
    TEST_FERNET_KEY,
    TEST_WEBHOOK_SECRET,
    add_member,
    create_issued_billing_record,
    make_workspace_with_payments,
    patch_payments_rate_limiter,
    session_client,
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
class CheckoutAndGatewayConfigAPITests(TransactionTestCase):
    def setUp(self):
        self.owner, self.owner_token, self.workspace_id = make_workspace_with_payments()
        self.receptionist, self.receptionist_token, _ = add_member(
            self.workspace_id, "receptionist"
        )
        self.provider_member, self.provider_token, _ = add_member(self.workspace_id, "provider")
        rl = patch_payments_rate_limiter()
        rl.start()
        self.addCleanup(rl.stop)

    def _create_config(self, provider="sandbox", merchant_ref="merch_demo_01", is_default=True):
        client, headers = session_client(self.owner_token, self.workspace_id)
        return client.post(
            "/v1/payment_gateways",
            data={
                "provider": provider,
                "merchant_ref": merchant_ref,
                "label": f"{provider} config",
                "credentials": {"api_key": "sb_secret_api_key_999"},
                "webhook_secret": TEST_WEBHOOK_SECRET,
                "is_default": is_default,
            },
            content_type="application/json",
            **headers,
        )

    def test_owner_gateway_config_encrypts_and_redacts_secrets(self):
        res = self._create_config()
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual(body["provider"], "sandbox")
        self.assertTrue(body["has_credentials"])
        self.assertNotIn("credentials", body)
        self.assertNotIn("webhook_secret", body)
        self.assertNotIn("sb_secret_api_key_999", res.content.decode())
        self.assertNotIn(TEST_WEBHOOK_SECRET, res.content.decode())

        cfg = MerchantGatewayConfig.objects.get(pk=body["id"])
        self.assertNotIn("sb_secret_api_key_999", cfg.encrypted_credentials)
        self.assertNotIn(TEST_WEBHOOK_SECRET, cfg.encrypted_webhook_secret)

        audit = WorkspaceAuditEntry.objects.filter(
            workspace_id=self.workspace_id, action="payment_gateway.configured"
        ).first()
        self.assertIsNotNone(audit)
        self.assertNotIn("sb_secret_api_key_999", str(audit.changed_fields))
        self.assertNotIn(TEST_WEBHOOK_SECRET, str(audit.changed_fields))

        # Receptionist/provider cannot create configs.
        for token in (self.receptionist_token, self.provider_token):
            client, headers = session_client(token, self.workspace_id)
            denied = client.post(
                "/v1/payment_gateways",
                data={
                    "provider": "sandbox",
                    "merchant_ref": f"merch_{uuid4().hex[:6]}",
                    "label": "Blocked",
                    "credentials": {"api_key": "key_1"},
                    "webhook_secret": TEST_WEBHOOK_SECRET,
                },
                content_type="application/json",
                **headers,
            )
            self.assertEqual(denied.status_code, 403)

    def test_checkout_initiates_pending_attempt_idempotently(self):
        cfg_res = self._create_config()
        config_id = cfg_res.json()["id"]
        record = create_issued_billing_record(
            self.owner_token, self.workspace_id, amount_minor=25000
        )

        client, headers = session_client(self.receptionist_token, self.workspace_id)
        missing_key = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id)},
            content_type="application/json",
            **headers,
        )
        self.assertEqual(missing_key.status_code, 400)

        idem_key = f"chk-{uuid4().hex}"
        first = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id), "gateway_config_id": config_id},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=idem_key,
            **headers,
        )
        self.assertEqual(first.status_code, 201, first.content)
        body = first.json()
        self.assertEqual(body["status"], "pending")
        self.assertEqual(body["amount_minor"], 25000)
        self.assertEqual(body["currency"], "EGP")
        self.assertTrue(body["checkout_url"].startswith("https://sandbox.modora.local/checkout/"))

        # BillingRecord stays issued (pending checkout != paid).
        record.refresh_from_db()
        self.assertEqual(record.status, "issued")
        self.assertEqual(record.paid_minor, 0)

        # Replay returns same attempt with Idempotent-Replayed: true.
        replay = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id), "gateway_config_id": config_id},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=idem_key,
            **headers,
        )
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay.headers.get("Idempotent-Replayed"), "true")
        self.assertEqual(replay.json()["id"], body["id"])
        self.assertEqual(PaymentAttempt.objects.filter(workspace_id=self.workspace_id).count(), 1)

        # Reused key with different payload -> 409.
        reused = client.post(
            "/v1/payments/checkout",
            data={
                "billing_record_id": str(record.id),
                "gateway_config_id": config_id,
                "amount_minor": 10000,
            },
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=idem_key,
            **headers,
        )
        self.assertEqual(reused.status_code, 409)
        self.assertEqual(reused.json()["code"], "idempotency_key_reused")

        self.assertEqual(
            Event.objects.filter(workspace_id=self.workspace_id, type="payment.initiated").count(),
            1,
        )

    def test_unverified_gateway_fails_closed_501(self):
        cfg = self._create_config(provider="xcash", merchant_ref="xc_01", is_default=False).json()
        record = create_issued_billing_record(self.owner_token, self.workspace_id)
        client, headers = session_client(self.owner_token, self.workspace_id)
        res = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id), "gateway_config_id": cfg["id"]},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"xc-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(res.status_code, 501)
        self.assertEqual(res.json()["code"], "gateway_contract_unverified")
        self.assertEqual(PaymentAttempt.objects.filter(workspace_id=self.workspace_id).count(), 0)

    def test_timeout_sets_unknown_and_blocks_new_checkout(self):
        client, headers = session_client(self.owner_token, self.workspace_id)
        cfg = client.post(
            "/v1/payment_gateways",
            data={
                "provider": "sandbox",
                "merchant_ref": "merch_timeout",
                "label": "Timeout Sandbox",
                "credentials": {"api_key": "k", "mock_checkout_mode": "timeout"},
                "webhook_secret": TEST_WEBHOOK_SECRET,
                "is_default": True,
            },
            content_type="application/json",
            **headers,
        ).json()
        record = create_issued_billing_record(self.owner_token, self.workspace_id)

        first = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id), "gateway_config_id": cfg["id"]},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"to-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.json()["status"], "unknown")

        second = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id), "gateway_config_id": cfg["id"]},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"to2-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.json()["code"], "reconciliation_required")

    @override_settings(PAYMENTS_SANDBOX_ENABLED=False)
    def test_sandbox_disabled_returns_403(self):
        cfg = self._create_config().json()
        record = create_issued_billing_record(self.owner_token, self.workspace_id)
        client, headers = session_client(self.owner_token, self.workspace_id)
        res = client.post(
            "/v1/payments/checkout",
            data={"billing_record_id": str(record.id), "gateway_config_id": cfg["id"]},
            content_type="application/json",
            HTTP_IDEMPOTENCY_KEY=f"dis-{uuid4().hex}",
            **headers,
        )
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()["code"], "sandbox_gateway_disabled")

    def test_cross_tenant_isolation_and_payment_reference_handle(self):
        cfg = self._create_config().json()
        record = create_issued_billing_record(self.owner_token, self.workspace_id)
        ref = payment_service().create_reference(
            actor=PaymentSessionActor(self.owner_token, "127.0.0.1"),
            workspace_id=BillingRecord.objects.get(pk=record.id).workspace_id,
            billing_record_id=record.id,
        )
        dto, replayed = ref.pay(idempotency_key=f"ref-{uuid4().hex}", request_id=str(uuid4()))
        self.assertFalse(replayed)
        self.assertEqual(dto.status, "pending")

        _, other_token, other_ws = make_workspace_with_payments(slug_prefix="pay-other")
        other_client, other_headers = session_client(other_token, other_ws)
        self.assertEqual(
            other_client.get(f"/v1/payment_gateways/{cfg['id']}", **other_headers).status_code, 404
        )
        self.assertEqual(
            other_client.get(f"/v1/payments/attempts/{dto.id}", **other_headers).status_code, 404
        )
        self.assertEqual(
            other_client.post(
                "/v1/payments/checkout",
                data={"billing_record_id": str(record.id)},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=f"xt-{uuid4().hex}",
                **other_headers,
            ).status_code,
            404,
        )

    def test_entitlement_required_and_bearer_credential_checkout(self):
        _, no_pay_token, no_pay_ws = make_workspace_with_payments(
            slug_prefix="no-pay", enable_payments=False
        )
        np_client, np_headers = session_client(no_pay_token, no_pay_ws)
        self.assertEqual(np_client.get("/v1/payment_gateways", **np_headers).status_code, 403)

        self._create_config()
        record = create_issued_billing_record(self.owner_token, self.workspace_id)
        from unittest.mock import patch

        with patch(
            "apps.integrations.infrastructure.credential_admission.CredentialRateLimits.admit",
            return_value=CredentialAdmission(True, 0),
        ):
            issued = credential_management().issue_credential(
                self.owner_token,
                self.workspace_id,
                "127.0.0.1",
                label="Pay Integration",
                scopes=["payments:read", "payments:write"],
                key=f"br-key-{uuid4().hex}",
                request_id=str(uuid4()),
            )
            client = session_client(self.owner_token, self.workspace_id)[0]
            client.cookies.clear()
            res = client.post(
                "/v1/payments/checkout",
                data={"billing_record_id": str(record.id)},
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {issued.secret}",
                HTTP_IDEMPOTENCY_KEY=f"br-{uuid4().hex}",
                secure=True,
            )
        self.assertEqual(res.status_code, 201, res.content)
        self.assertEqual(connection.in_atomic_block, False)

    def test_checkout_phase3_preserves_intervening_webhook_settlement(self):
        from unittest.mock import patch

        from apps.payments.domain.gateway import CheckoutResult

        self._create_config()
        record = create_issued_billing_record(
            self.owner_token, self.workspace_id, amount_minor=12000
        )

        def settle_during_initiate(req, creds):
            PaymentAttempt.objects.filter(internal_reference=req.internal_reference).update(
                status="succeeded",
                version=2,
            )
            return CheckoutResult(
                provider_tx_ref=f"sb_late_{uuid4().hex[:8]}",
                checkout_url=f"https://sandbox.modora.local/checkout/{req.internal_reference}",
                status="pending",
            )

        client, headers = session_client(self.owner_token, self.workspace_id)
        with patch(
            "apps.payments.gateways.sandbox.SandboxGatewayAdapter.initiate_checkout",
            side_effect=settle_during_initiate,
        ):
            res = client.post(
                "/v1/payments/checkout",
                data={"billing_record_id": str(record.id)},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=f"race-p3-{uuid4().hex}",
                **headers,
            )
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual(body["status"], "succeeded")
        self.assertTrue(body["provider_tx_ref"].startswith("sb_late_"))
        self.assertEqual(PaymentAttempt.objects.get(pk=body["id"]).status, "succeeded")
