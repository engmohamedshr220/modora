from django.urls import include, path

from modora.health import health

urlpatterns = [
    path("healthz", health),
    path("v1/", include("apps.workspaces.api.urls")),
    path("v1/identity/", include("apps.identity.api.urls")),
]
