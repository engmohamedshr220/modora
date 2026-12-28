"""Local/test/staging sandbox payment gateway adapter with HMAC-SHA256 verification.

Never performs external network calls. Strictly gated by PAYMENTS_SANDBOX_ENABLED.
"""

import json
import re
from collections.abc import Callable, Mapping

from apps.payments.domain.errors import (
    GatewayDisabledError,
    GatewayRejectedError,
    GatewayTimeoutError,
    InvalidWebhookSignatureError,
    WebhookPayloadMismatchError,
)
from apps.payments.domain.gateway import (
    ALL_CAPABILITIES,
    PROVIDER_SANDBOX,
    VERIFICATION_SANDBOX,
    CheckoutRequest,
    CheckoutResult,
    ProviderMetadata,
    RefundRequest,
    RefundResult,
    VerifiedRefund,
    VerifiedWebhookEvent,
    VerifyRefundRequest,
    VerifyRequest,
    VerifyResult,
)
from apps.payments.domain.transitions import verify_hmac_sha256_signature

SIGNATURE_HEADER = "X-Modora-Sandbox-Signature"
_REF_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$", re.ASCII)
_CURRENCY_RE = re.compile(r"^[A-Z]{3}$", re.ASCII)
_CHECKOUT_BASE_URL = "https://sandbox.modora.local/checkout/"


class SandboxGatewayAdapter:
    provider_code = PROVIDER_SANDBOX
    supported_capabilities = ALL_CAPABILITIES
    verification_status = VERIFICATION_SANDBOX

    def __init__(
        self,
        *,
        enabled_check: Callable[[], bool] | None = None,
        checkout_outcomes: dict[str, CheckoutResult | Exception] | None = None,
        verify_outcomes: dict[str, VerifyResult | Exception] | None = None,
        refund_outcomes: dict[str, RefundResult | Exception] | None = None,
    ):
        self._enabled_check = enabled_check or (lambda: False)
        self._checkout_outcomes = checkout_outcomes if checkout_outcomes is not None else {}
        self._verify_outcomes = verify_outcomes if verify_outcomes is not None else {}
        self._refund_outcomes = refund_outcomes if refund_outcomes is not None else {}

    def supports(self, capability: str) -> bool:
        return capability in self.supported_capabilities

    def is_enabled(self) -> bool:
        return bool(self._enabled_check())

    def capabilities(self) -> ProviderMetadata:
        return ProviderMetadata(
            provider=self.provider_code,
            verification_status=self.verification_status,
            supported_capabilities=self.supported_capabilities,
            enabled=self.is_enabled(),
        )

    def _require_enabled(self) -> None:
        if not self.is_enabled():
            raise GatewayDisabledError(self.provider_code)

    def initiate_checkout(
        self, request: CheckoutRequest, credentials: Mapping[str, str]
    ) -> CheckoutResult:
        self._require_enabled()
        override = self._checkout_outcomes.get(request.internal_reference)
        if isinstance(override, Exception):
            raise override
        if override is not None:
            return override
        mode = credentials.get("mock_checkout_mode", "")
        if mode == "timeout":
            raise GatewayTimeoutError("Sandbox simulated checkout timeout.")
        if mode == "reject":
            raise GatewayRejectedError(
                failure_code=credentials.get("mock_failure_code", "sandbox_declined")
            )
        suffix = request.internal_reference.removeprefix("pay_")
        return CheckoutResult(
            provider_tx_ref=f"sb_tx_{suffix}",
            checkout_url=f"{_CHECKOUT_BASE_URL}{request.internal_reference}",
            status="pending",
        )

    def verify_payment(
        self, request: VerifyRequest, credentials: Mapping[str, str]
    ) -> VerifyResult:
        self._require_enabled()
        override = self._verify_outcomes.get(request.internal_reference)
        if isinstance(override, Exception):
            raise override
        if override is not None:
            return override
        mock_status = credentials.get("mock_verify_status", "pending")
        if mock_status == "timeout":
            raise GatewayTimeoutError("Sandbox simulated verification timeout.")
        if mock_status not in ("pending", "succeeded", "failed", "unknown"):
            mock_status = "unknown"
        tx_ref = (
            request.provider_tx_ref or f"sb_tx_{request.internal_reference.removeprefix('pay_')}"
        )
        return VerifyResult(
            status=mock_status,
            provider_tx_ref=tx_ref,
            amount_minor=request.amount_minor,
            currency=request.currency,
            failure_code=(
                credentials.get("mock_failure_code", "sandbox_declined")
                if mock_status == "failed"
                else None
            ),
        )

    def refund_payment(
        self, request: RefundRequest, credentials: Mapping[str, str]
    ) -> RefundResult:
        self._require_enabled()
        override = self._refund_outcomes.get(request.internal_reference)
        if isinstance(override, Exception):
            raise override
        if override is not None:
            return override
        mode = credentials.get("mock_refund_status", "succeeded")
        if mode == "timeout":
            raise GatewayTimeoutError("Sandbox simulated refund timeout.")
        if mode == "failed":
            return RefundResult(
                status="failed",
                provider_refund_ref=None,
                failure_code=credentials.get("mock_failure_code", "sandbox_refund_declined"),
            )
        if mode == "unknown":
            return RefundResult(status="unknown", provider_refund_ref=None)
        suffix = request.internal_reference.removeprefix("ref_")
        return RefundResult(
            status="succeeded",
            provider_refund_ref=f"sb_ref_{suffix}",
        )

    def verify_refund(
        self, request: VerifyRefundRequest, credentials: Mapping[str, str]
    ) -> VerifiedRefund:
        self._require_enabled()
        status = credentials.get("mock_verify_refund_status", "unknown")
        if status == "timeout":
            raise GatewayTimeoutError("Sandbox simulated refund verification timeout.")
        if status == "succeeded":
            suffix = request.internal_reference.removeprefix("ref_")
            outcome = RefundResult(
                status="succeeded",
                provider_refund_ref=request.provider_refund_ref or f"sb_ref_{suffix}",
            )
        elif status == "failed":
            outcome = RefundResult(status="failed", failure_code="sandbox_refund_declined")
        else:
            outcome = RefundResult(status="unknown")
        return VerifiedRefund(
            request.merchant_ref,
            request.internal_reference,
            request.amount_minor,
            request.currency,
            outcome,
        )

    def verify_webhook(
        self, raw_body: bytes, headers: Mapping[str, str], webhook_secret: str
    ) -> VerifiedWebhookEvent:
        self._require_enabled()
        signature = _lookup_header(headers, SIGNATURE_HEADER)
        if not signature or not verify_hmac_sha256_signature(raw_body, webhook_secret, signature):
            raise InvalidWebhookSignatureError("Invalid sandbox webhook signature.")
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            raise WebhookPayloadMismatchError("Invalid webhook JSON body.") from error
        if not isinstance(payload, dict):
            raise WebhookPayloadMismatchError("Webhook payload must be a JSON object.")

        event_id = payload.get("event_id")
        event_type = payload.get("event_type")
        merchant_ref = payload.get("merchant_ref")
        internal_reference = payload.get("internal_reference")
        provider_tx_ref = payload.get("provider_tx_ref")
        amount_minor = payload.get("amount_minor")
        currency = payload.get("currency")
        status = payload.get("status")
        failure_code = payload.get("failure_code")

        if not isinstance(event_id, str) or not _REF_RE.fullmatch(event_id):
            raise WebhookPayloadMismatchError("Invalid event_id.")
        if not isinstance(event_type, str) or not 1 <= len(event_type) <= 64:
            raise WebhookPayloadMismatchError("Invalid event_type.")
        if not isinstance(merchant_ref, str) or not _REF_RE.fullmatch(merchant_ref):
            raise WebhookPayloadMismatchError("Invalid merchant_ref.")
        if internal_reference is not None and (
            not isinstance(internal_reference, str) or not _REF_RE.fullmatch(internal_reference)
        ):
            raise WebhookPayloadMismatchError("Invalid internal_reference.")
        if provider_tx_ref is not None and (
            not isinstance(provider_tx_ref, str) or not _REF_RE.fullmatch(provider_tx_ref)
        ):
            raise WebhookPayloadMismatchError("Invalid provider_tx_ref.")
        if not internal_reference and not provider_tx_ref:
            raise WebhookPayloadMismatchError("Missing payment reference.")
        if isinstance(amount_minor, bool) or not isinstance(amount_minor, int) or amount_minor <= 0:
            raise WebhookPayloadMismatchError("Invalid amount_minor.")
        if not isinstance(currency, str) or not _CURRENCY_RE.fullmatch(currency):
            raise WebhookPayloadMismatchError("Invalid currency.")
        if status not in ("succeeded", "failed"):
            raise WebhookPayloadMismatchError("Invalid payment status.")
        if failure_code is not None and (
            not isinstance(failure_code, str) or len(failure_code) > 64
        ):
            raise WebhookPayloadMismatchError("Invalid failure_code.")

        return VerifiedWebhookEvent(
            provider=self.provider_code,
            event_id=event_id,
            event_type=event_type,
            merchant_ref=merchant_ref,
            internal_reference=internal_reference,
            provider_tx_ref=provider_tx_ref,
            amount_minor=amount_minor,
            currency=currency,
            status=status,
            failure_code=failure_code,
        )


def _lookup_header(headers: Mapping[str, str], target: str) -> str:
    lower = target.lower()
    for key, value in headers.items():
        if key.lower() == lower:
            return value
    return ""
