"""Payment gateway adapter registry."""

from collections.abc import Iterable

from apps.payments.domain.errors import PaymentConfigNotFoundError
from apps.payments.domain.gateway import PaymentGateway, ProviderMetadata


class GatewayRegistry:
    def __init__(self, adapters: Iterable[PaymentGateway] = ()):
        self._adapters: dict[str, PaymentGateway] = {}
        for adapter in adapters:
            self.register(adapter)

    def register(self, adapter: PaymentGateway) -> None:
        self._adapters[adapter.provider_code] = adapter

    def get(self, provider_code: str) -> PaymentGateway:
        adapter = self._adapters.get(provider_code)
        if adapter is None:
            raise PaymentConfigNotFoundError(f"Unknown payment provider: {provider_code}")
        return adapter

    def list_providers(self) -> list[ProviderMetadata]:
        return [adapter.capabilities() for adapter in self._adapters.values()]
