"""Pure Strategy + Adapter payment gateway protocol and DTOs (stdlib only)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

PROVIDER_SANDBOX = "sandbox"
PROVIDER_XCASH = "xcash"
PROVIDER_EASY_CASH = "easy_cash"
SUPPORTED_PROVIDERS = (PROVIDER_SANDBOX, PROVIDER_XCASH, PROVIDER_EASY_CASH)

CAPABILITY_CHECKOUT = "checkout"
CAPABILITY_VERIFY = "verify"
CAPABILITY_REFUND = "refund"
CAPABILITY_VERIFY_REFUND = "verify_refund"
CAPABILITY_WEBHOOK = "webhook"
ALL_CAPABILITIES = frozenset(
    {
        CAPABILITY_CHECKOUT,
        CAPABILITY_VERIFY,
        CAPABILITY_REFUND,
        CAPABILITY_VERIFY_REFUND,
        CAPABILITY_WEBHOOK,
    }
)

VERIFICATION_SANDBOX = "sandbox_verified"
VERIFICATION_UNVERIFIED = "unverified_pending_official_docs"


@dataclass(frozen=True)
class ProviderMetadata:
    provider: str
    verification_status: str
    supported_capabilities: frozenset[str]
    enabled: bool


@dataclass(frozen=True)
class CheckoutRequest:
    workspace_id: str
    merchant_ref: str
    internal_reference: str
    amount_minor: int
    currency: str
    billing_record_id: str
    return_url: str | None = None


@dataclass(frozen=True)
class CheckoutResult:
    provider_tx_ref: str | None
    checkout_url: str | None
    status: str = "pending"
    failure_code: str | None = None


@dataclass(frozen=True)
class VerifyRequest:
    workspace_id: str
    merchant_ref: str
    internal_reference: str
    provider_tx_ref: str | None
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class VerifyResult:
    status: str  # "pending" | "succeeded" | "failed" | "unknown"
    provider_tx_ref: str | None = None
    amount_minor: int | None = None
    currency: str | None = None
    failure_code: str | None = None


@dataclass(frozen=True)
class RefundRequest:
    workspace_id: str
    merchant_ref: str
    internal_reference: str
    payment_internal_reference: str
    provider_tx_ref: str | None
    amount_minor: int
    currency: str
    reason_code: str


@dataclass(frozen=True)
class RefundResult:
    status: str  # "pending" | "succeeded" | "failed" | "unknown"
    provider_refund_ref: str | None = None
    failure_code: str | None = None


@dataclass(frozen=True)
class VerifyRefundRequest:
    workspace_id: str
    merchant_ref: str
    internal_reference: str
    provider_refund_ref: str | None
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class VerifiedRefund:
    merchant_ref: str
    internal_reference: str
    amount_minor: int
    currency: str
    outcome: RefundResult


@runtime_checkable
class RefundVerificationGateway(Protocol):
    def verify_refund(
        self, request: VerifyRefundRequest, credentials: Mapping[str, str]
    ) -> VerifiedRefund: ...


@dataclass(frozen=True)
class VerifiedWebhookEvent:
    provider: str
    event_id: str
    event_type: str
    merchant_ref: str
    internal_reference: str | None
    provider_tx_ref: str | None
    amount_minor: int
    currency: str
    status: str  # "succeeded" | "failed"
    failure_code: str | None = None


@runtime_checkable
class PaymentGateway(Protocol):
    provider_code: str
    supported_capabilities: frozenset[str]
    verification_status: str

    def supports(self, capability: str) -> bool: ...

    def is_enabled(self) -> bool: ...

    def capabilities(self) -> ProviderMetadata: ...

    def initiate_checkout(
        self, request: CheckoutRequest, credentials: Mapping[str, str]
    ) -> CheckoutResult: ...

    def verify_payment(
        self, request: VerifyRequest, credentials: Mapping[str, str]
    ) -> VerifyResult: ...

    def refund_payment(
        self, request: RefundRequest, credentials: Mapping[str, str]
    ) -> RefundResult: ...

    def verify_webhook(
        self, raw_body: bytes, headers: Mapping[str, str], webhook_secret: str
    ) -> VerifiedWebhookEvent: ...
