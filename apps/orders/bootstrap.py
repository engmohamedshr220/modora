from django.conf import settings

from apps.integrations.application.idempotency import IdempotencyService
from apps.orders.application.authority import OrdersAuthority
from apps.orders.application.menu_service import MenuService
from apps.orders.application.order_service import OrderService
from apps.orders.infrastructure.rate_limit import OrdersRateLimiter, PublicOrdersRateLimiter


def menu_service() -> MenuService:
    return MenuService(
        OrdersAuthority(),
        OrdersRateLimiter(settings.REGISTRATION_REDIS_URL, settings.ORDERS_RATE_NAMESPACE),
        PublicOrdersRateLimiter(
            settings.REGISTRATION_REDIS_URL, settings.PUBLIC_ORDERS_RATE_NAMESPACE
        ),
    )


def order_service() -> OrderService:
    return OrderService(
        OrdersAuthority(),
        OrdersRateLimiter(settings.REGISTRATION_REDIS_URL, settings.ORDERS_RATE_NAMESPACE),
        PublicOrdersRateLimiter(
            settings.REGISTRATION_REDIS_URL, settings.PUBLIC_ORDERS_RATE_NAMESPACE
        ),
        IdempotencyService(),
    )
