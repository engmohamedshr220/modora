from django.urls import include, path

from modora.api.views import openapi_document
from modora.health import health

urlpatterns = [
    path("healthz", health),
    path("v1/openapi.json", openapi_document),
    path("v1/", include("apps.workspaces.api.urls")),
    path("v1/", include("apps.integrations.api.urls")),
    path("v1/", include("apps.catalog.api.urls")),
    path("v1/", include("apps.booking.api.urls")),
    path("v1/", include("apps.customers.api.urls")),
    path("v1/", include("apps.crm.api.urls")),
    path("v1/", include("apps.billing.api.urls")),
    path("v1/", include("apps.payments.api.urls")),
    path("v1/", include("apps.orders.api.urls")),
    path("v1/", include("apps.legal.api.urls")),
    path("v1/identity/", include("apps.identity.api.urls")),
]
