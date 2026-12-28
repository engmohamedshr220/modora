"""Module wiring binding concrete payment gateway adapters and stores to application services."""

from django.conf import settings

from apps.integrations.application.idempotency import IdempotencyService
from apps.payments.application.gateway_configs import GatewayConfigService
from apps.payments.application.payment_service import PaymentService
from apps.payments.application.ports import PaymentAuthority
from apps.payments.application.refunds import RefundService
from apps.payments.application.webhooks import PaymentWebhookService
from apps.payments.gateways.easy_cash import EasyCashAdapter
from apps.payments.gateways.registry import GatewayRegistry
from apps.payments.gateways.sandbox import SandboxGatewayAdapter
from apps.payments.gateways.xcash import XCashAdapter
from apps.payments.infrastructure.rate_limit import PaymentRateLimiter
from apps.payments.infrastructure.secret_store import FernetGatewaySecretStore


def build_default_registry(
    *, sandbox_adapter: SandboxGatewayAdapter | None = None
) -> GatewayRegistry:
    sandbox = sandbox_adapter or SandboxGatewayAdapter(
        enabled_check=lambda: bool(getattr(settings, "PAYMENTS_SANDBOX_ENABLED", False))
    )
    return GatewayRegistry(adapters=(sandbox, XCashAdapter(), EasyCashAdapter()))


def _rate_limiter() -> PaymentRateLimiter:
    return PaymentRateLimiter(
        settings.REGISTRATION_REDIS_URL,
        settings.PAYMENTS_RATE_NAMESPACE,
        settings.PAYMENT_WEBHOOK_RATE_NAMESPACE,
    )


def _secret_store() -> FernetGatewaySecretStore:
    return FernetGatewaySecretStore()


def gateway_config_service(*, registry: GatewayRegistry | None = None) -> GatewayConfigService:
    return GatewayConfigService(
        PaymentAuthority(),
        registry or build_default_registry(),
        _secret_store(),
        _rate_limiter(),
    )


def payment_service(*, registry: GatewayRegistry | None = None) -> PaymentService:
    return PaymentService(
        PaymentAuthority(),
        registry or build_default_registry(),
        _secret_store(),
        _rate_limiter(),
        IdempotencyService(),
    )


def webhook_service(*, registry: GatewayRegistry | None = None) -> PaymentWebhookService:
    return PaymentWebhookService(
        registry or build_default_registry(),
        _secret_store(),
        _rate_limiter(),
    )


def refund_service(*, registry: GatewayRegistry | None = None) -> RefundService:
    return RefundService(
        PaymentAuthority(),
        registry or build_default_registry(),
        _secret_store(),
        _rate_limiter(),
        IdempotencyService(),
    )
