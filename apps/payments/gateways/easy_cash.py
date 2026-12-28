"""Easy Cash payment gateway adapter — fail-closed until official API docs are verified.

NO endpoints, auth headers, webhook signatures, or payload schemas are invented here.
"""

from collections.abc import Mapping

from apps.payments.domain.errors import GatewayContractUnverifiedError
from apps.payments.domain.gateway import (
    PROVIDER_EASY_CASH,
    VERIFICATION_UNVERIFIED,
    CheckoutRequest,
    CheckoutResult,
    ProviderMetadata,
    RefundRequest,
    RefundResult,
    VerifiedWebhookEvent,
    VerifyRequest,
    VerifyResult,
)


class EasyCashAdapter:
    provider_code = PROVIDER_EASY_CASH
    supported_capabilities: frozenset[str] = frozenset()
    verification_status = VERIFICATION_UNVERIFIED

    def supports(self, capability: str) -> bool:
        return capability in self.supported_capabilities

    def is_enabled(self) -> bool:
        return False

    def capabilities(self) -> ProviderMetadata:
        return ProviderMetadata(
            provider=self.provider_code,
            verification_status=self.verification_status,
            supported_capabilities=self.supported_capabilities,
            enabled=False,
        )

    def initiate_checkout(
        self, request: CheckoutRequest, credentials: Mapping[str, str]
    ) -> CheckoutResult:
        raise GatewayContractUnverifiedError(self.provider_code)

    def verify_payment(
        self, request: VerifyRequest, credentials: Mapping[str, str]
    ) -> VerifyResult:
        raise GatewayContractUnverifiedError(self.provider_code)

    def refund_payment(
        self, request: RefundRequest, credentials: Mapping[str, str]
    ) -> RefundResult:
        raise GatewayContractUnverifiedError(self.provider_code)

    def verify_webhook(
        self, raw_body: bytes, headers: Mapping[str, str], webhook_secret: str
    ) -> VerifiedWebhookEvent:
        raise GatewayContractUnverifiedError(self.provider_code)
