"""Pure unit tests for payments domain rules, adapters, and DDD layer boundaries."""

import ast
import json
from pathlib import Path

import pytest

from apps.payments.domain.errors import (
    GatewayContractUnverifiedError,
    GatewayDisabledError,
    GatewayRejectedError,
    GatewayTimeoutError,
    InvalidPaymentTransitionError,
    InvalidWebhookSignatureError,
    PaymentValidationError,
    RefundLimitExceededError,
    WebhookPayloadMismatchError,
)
from apps.payments.domain.gateway import (
    PROVIDER_EASY_CASH,
    PROVIDER_SANDBOX,
    PROVIDER_XCASH,
    VERIFICATION_SANDBOX,
    VERIFICATION_UNVERIFIED,
    CheckoutRequest,
    RefundRequest,
    VerifyRequest,
)
from apps.payments.domain.transitions import (
    assert_attempt_transition,
    assert_refund_transition,
    can_resolve_reconciliation,
    can_transition_attempt,
    can_transition_refund,
    secret_prefix,
    sign_hmac_sha256,
    validate_checkout_amount,
    validate_credentials,
    validate_currency,
    validate_merchant_ref,
    validate_refund_amount,
    validate_return_url,
    validate_webhook_secret,
    verify_hmac_sha256_signature,
    verify_webhook_against_attempt,
)
from apps.payments.gateways.easy_cash import EasyCashAdapter
from apps.payments.gateways.registry import GatewayRegistry
from apps.payments.gateways.sandbox import SIGNATURE_HEADER, SandboxGatewayAdapter
from apps.payments.gateways.xcash import XCashAdapter


def test_attempt_state_machine():
    assert can_transition_attempt("pending", "succeeded")
    assert can_transition_attempt("pending", "failed")
    assert can_transition_attempt("pending", "unknown")
    assert can_transition_attempt("unknown", "succeeded")
    assert can_transition_attempt("unknown", "failed")
    assert not can_transition_attempt("succeeded", "failed")
    assert not can_transition_attempt("failed", "succeeded")
    assert not can_transition_attempt("succeeded", "unknown")
    with pytest.raises(InvalidPaymentTransitionError):
        assert_attempt_transition("succeeded", "failed")


def test_refund_state_machine():
    assert can_transition_refund("pending", "succeeded")
    assert can_transition_refund("pending", "failed")
    assert can_transition_refund("pending", "unknown")
    assert can_transition_refund("unknown", "succeeded")
    assert can_transition_refund("unknown", "failed")
    assert not can_transition_refund("succeeded", "failed")
    assert not can_transition_refund("failed", "succeeded")
    with pytest.raises(InvalidPaymentTransitionError):
        assert_refund_transition("failed", "succeeded")


def test_reconciliation_resolution_rule():
    assert can_resolve_reconciliation("late_payment_review_required")
    assert not can_resolve_reconciliation("none")
    assert not can_resolve_reconciliation("resolved")


def test_validation_rules_and_refund_cap():
    assert validate_currency("EGP") == "EGP"
    with pytest.raises(PaymentValidationError):
        validate_currency("egp")
    assert validate_merchant_ref("merch_demo-01:main") == "merch_demo-01:main"
    with pytest.raises(PaymentValidationError):
        validate_merchant_ref("bad merchant!")
    assert validate_checkout_amount(None, 25000) == 25000
    assert validate_checkout_amount(10000, 25000) == 10000
    with pytest.raises(PaymentValidationError):
        validate_checkout_amount(25001, 25000)
    with pytest.raises(PaymentValidationError):
        validate_checkout_amount(True, 25000)
    assert validate_refund_amount(None, 25000, 10000) == 15000
    assert validate_refund_amount(15000, 25000, 10000) == 15000
    with pytest.raises(RefundLimitExceededError):
        validate_refund_amount(15001, 25000, 10000)
    with pytest.raises(RefundLimitExceededError):
        validate_refund_amount(1, 25000, 25000)
    with pytest.raises(PaymentValidationError):
        validate_credentials({"card_number": "4111111111111111"})
    with pytest.raises(PaymentValidationError):
        validate_credentials({"cvv": "123"})
    with pytest.raises(PaymentValidationError):
        validate_return_url("javascript:alert(1)")
    assert validate_webhook_secret("whsec_valid_secret_123") == "whsec_valid_secret_123"
    assert secret_prefix("whsec_valid_secret_123") == "whsec_va"


def test_hmac_verification_and_webhook_invariants():
    raw = b'{"event_id":"evt_1","amount_minor":25000}'
    secret = "whsec_super_secret_key"  # noqa: S105
    sig = sign_hmac_sha256(raw, secret)
    assert verify_hmac_sha256_signature(raw, secret, sig)
    assert not verify_hmac_sha256_signature(raw + b" ", secret, sig)
    assert not verify_hmac_sha256_signature(raw, "wrong_secret_key", sig)
    assert not verify_hmac_sha256_signature(raw, secret, "sha256=not-hex")

    assert (
        verify_webhook_against_attempt(
            attempt_provider="sandbox",
            attempt_merchant_ref="merch_1",
            attempt_amount_minor=25000,
            attempt_currency="EGP",
            attempt_status="pending",
            event_provider="sandbox",
            event_merchant_ref="merch_1",
            event_amount_minor=25000,
            event_currency="EGP",
            event_status="succeeded",
        )
        == "apply"
    )
    assert (
        verify_webhook_against_attempt(
            attempt_provider="sandbox",
            attempt_merchant_ref="merch_1",
            attempt_amount_minor=25000,
            attempt_currency="EGP",
            attempt_status="succeeded",
            event_provider="sandbox",
            event_merchant_ref="merch_1",
            event_amount_minor=25000,
            event_currency="EGP",
            event_status="failed",
        )
        == "ignored_terminal"
    )
    with pytest.raises(WebhookPayloadMismatchError):
        verify_webhook_against_attempt(
            attempt_provider="sandbox",
            attempt_merchant_ref="merch_1",
            attempt_amount_minor=25000,
            attempt_currency="EGP",
            attempt_status="pending",
            event_provider="sandbox",
            event_merchant_ref="merch_1",
            event_amount_minor=24999,
            event_currency="EGP",
            event_status="succeeded",
        )
    with pytest.raises(WebhookPayloadMismatchError):
        verify_webhook_against_attempt(
            attempt_provider="sandbox",
            attempt_merchant_ref="merch_1",
            attempt_amount_minor=25000,
            attempt_currency="EGP",
            attempt_status="pending",
            event_provider="sandbox",
            event_merchant_ref="merch_1",
            event_amount_minor=25000,
            event_currency="USD",
            event_status="succeeded",
        )


def test_sandbox_adapter_and_disabled_gate():
    disabled = SandboxGatewayAdapter(enabled_check=lambda: False)
    assert disabled.provider_code == PROVIDER_SANDBOX
    assert disabled.verification_status == VERIFICATION_SANDBOX
    assert disabled.is_enabled() is False
    req = CheckoutRequest("ws", "m1", "pay_abc", 1000, "EGP", "bill")
    with pytest.raises(GatewayDisabledError):
        disabled.initiate_checkout(req, {"api_key": "k"})

    adapter = SandboxGatewayAdapter(enabled_check=lambda: True)
    res = adapter.initiate_checkout(req, {"api_key": "k"})
    assert res.provider_tx_ref == "sb_tx_abc"
    assert res.checkout_url.endswith("/pay_abc")

    with pytest.raises(GatewayTimeoutError):
        adapter.initiate_checkout(req, {"mock_checkout_mode": "timeout"})
    with pytest.raises(GatewayRejectedError):
        adapter.initiate_checkout(req, {"mock_checkout_mode": "reject"})

    payload = json.dumps(
        {
            "event_id": "evt_1",
            "event_type": "payment.succeeded",
            "merchant_ref": "m1",
            "internal_reference": "pay_abc",
            "provider_tx_ref": "sb_tx_abc",
            "amount_minor": 1000,
            "currency": "EGP",
            "status": "succeeded",
            "failure_code": None,
        }
    ).encode()
    sig = sign_hmac_sha256(payload, "whsec_secret_1234")
    verified = adapter.verify_webhook(payload, {SIGNATURE_HEADER: sig}, "whsec_secret_1234")
    assert verified.status == "succeeded"
    assert verified.amount_minor == 1000
    with pytest.raises(InvalidWebhookSignatureError):
        adapter.verify_webhook(
            payload, {SIGNATURE_HEADER: "sha256=" + "0" * 64}, "whsec_secret_1234"
        )


@pytest.mark.parametrize(
    ("adapter_cls", "expected_code"),
    [(XCashAdapter, PROVIDER_XCASH), (EasyCashAdapter, PROVIDER_EASY_CASH)],
)
def test_unverified_adapters_fail_closed(adapter_cls, expected_code):
    adapter = adapter_cls()
    assert adapter.provider_code == expected_code
    assert adapter.supported_capabilities == frozenset()
    assert adapter.verification_status == VERIFICATION_UNVERIFIED
    assert adapter.is_enabled() is False
    assert adapter.supports("checkout") is False
    assert adapter.supports("refund") is False
    assert adapter.supports("verify") is False
    assert adapter.supports("webhook") is False

    with pytest.raises(GatewayContractUnverifiedError) as exc:
        adapter.initiate_checkout(CheckoutRequest("ws", "m1", "pay_1", 100, "EGP", "b1"), {})
    assert exc.value.code == "gateway_contract_unverified"
    with pytest.raises(GatewayContractUnverifiedError):
        adapter.verify_payment(VerifyRequest("ws", "m1", "pay_1", None, 100, "EGP"), {})
    with pytest.raises(GatewayContractUnverifiedError):
        adapter.refund_payment(
            RefundRequest("ws", "m1", "ref_1", "pay_1", None, 100, "EGP", "other"), {}
        )
    with pytest.raises(GatewayContractUnverifiedError):
        adapter.verify_webhook(b"{}", {}, "whsec_1234567890")


def test_registry_lists_all_providers():
    registry = GatewayRegistry(
        [SandboxGatewayAdapter(enabled_check=lambda: True), XCashAdapter(), EasyCashAdapter()]
    )
    providers = {p.provider: p for p in registry.list_providers()}
    assert set(providers) == {"sandbox", "xcash", "easy_cash"}
    assert providers["sandbox"].enabled is True
    assert providers["xcash"].supported_capabilities == frozenset()
    assert providers["easy_cash"].supported_capabilities == frozenset()


def test_strict_ddd_import_boundaries():
    payments_root = Path(__file__).resolve().parents[1]
    forbidden_domain_prefixes = ("django", "rest_framework", "celery", "requests", "httpx")
    for path in (payments_root / "domain").glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_domain_prefixes), (path, alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_domain_prefixes), (path, node.module)
                assert not node.module.startswith("apps.billing"), (path, node.module)
                assert not node.module.startswith("apps.payments.models"), (path, node.module)

    forbidden_api_prefixes = (
        "apps.payments.domain",
        "apps.payments.models",
        "apps.payments.infrastructure",
        "apps.payments.gateways",
    )
    for path in (payments_root / "api").glob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_api_prefixes), (path, alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_api_prefixes), (path, node.module)
