from django.urls import path

from apps.integrations.api.credentials import management_endpoint, self_endpoint
from apps.integrations.api.deliveries import delivery_endpoint
from apps.integrations.api.webhooks import webhook_endpoint

urlpatterns = [
    path("api_credentials", management_endpoint, {"operation": "collection"}),
    path("api_credentials/self", self_endpoint),
    path("api_credentials/<str:identifier>/rotate", management_endpoint, {"operation": "rotate"}),
    path("api_credentials/<str:identifier>/revoke", management_endpoint, {"operation": "revoke"}),
    path("webhook_endpoints", webhook_endpoint, {"operation": "collection"}),
    path("webhook_endpoints/<str:identifier>", webhook_endpoint, {"operation": "detail"}),
    path(
        "webhook_endpoints/<str:identifier>/rotate_secret",
        webhook_endpoint,
        {"operation": "rotate_secret"},
    ),
    path("webhook_endpoints/<str:identifier>/disable", webhook_endpoint, {"operation": "disable"}),
    path("webhook_endpoints/<str:identifier>/enable", webhook_endpoint, {"operation": "enable"}),
    path("webhook_deliveries", delivery_endpoint, {"operation": "collection"}),
    path("webhook_deliveries/<str:identifier>", delivery_endpoint, {"operation": "detail"}),
    path(
        "webhook_deliveries/<str:identifier>/replay",
        delivery_endpoint,
        {"operation": "replay"},
    ),
]
