from django.urls import path

from apps.catalog.api.location_views import (
    location_detail_endpoint,
    locations_collection_endpoint,
)
from apps.catalog.api.profile_views import profile_endpoint
from apps.catalog.api.provider_views import (
    provider_assignment_detail_endpoint,
    provider_assignments_collection_endpoint,
    provider_detail_endpoint,
    providers_collection_endpoint,
)
from apps.catalog.api.publishing_views import (
    profile_preview_endpoint,
    profile_publish_endpoint,
    profile_unpublish_endpoint,
    public_profile_endpoint,
)
from apps.catalog.api.schedule_views import schedule_endpoint
from apps.catalog.api.service_views import (
    service_detail_endpoint,
    services_collection_endpoint,
)

urlpatterns = [
    path("schedules/<uuid:provider_id>/<uuid:location_id>", schedule_endpoint),
    path(
        "schedules/<uuid:provider_id>/<uuid:location_id>/breaks",
        schedule_endpoint,
        {"breaks": True},
    ),
    path("schedule_exceptions/<uuid:location_id>/<str:local_date>", schedule_endpoint),
    path("profile", profile_endpoint),
    path("profile/preview", profile_preview_endpoint),
    path("profile/publish", profile_publish_endpoint),
    path("profile/unpublish", profile_unpublish_endpoint),
    path("public/profiles/<str:slug>", public_profile_endpoint),
    path("locations", locations_collection_endpoint),
    path("locations/<uuid:location_id>", location_detail_endpoint),
    path("services", services_collection_endpoint),
    path("services/<uuid:service_id>", service_detail_endpoint),
    path("providers", providers_collection_endpoint),
    path("providers/<uuid:provider_id>", provider_detail_endpoint),
    path("provider_assignments", provider_assignments_collection_endpoint),
    path("provider_assignments/<uuid:assignment_id>", provider_assignment_detail_endpoint),
]
