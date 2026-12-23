from django.urls import path

from apps.identity.api.recovery_views import recovery_endpoint
from apps.identity.api.session_views import session_endpoint
from apps.identity.api.views import registration

urlpatterns = [
    path("recovery/request", recovery_endpoint, {"operation": "request"}),
    path("recovery/resend", recovery_endpoint, {"operation": "resend"}),
    path("recovery/complete", recovery_endpoint, {"operation": "complete"}),
    path("sessions/csrf", session_endpoint, {"operation": "csrf"}),
    path("sessions", session_endpoint, {"operation": "sign_in"}),
    path("sessions/current/revoke", session_endpoint, {"operation": "revoke_current"}),
    path("sessions/revoke-all", session_endpoint, {"operation": "revoke_all"}),
    path("sessions/current/activity", session_endpoint, {"operation": "activity"}),
    path("sessions/current", session_endpoint, {"operation": "current"}),
    path("registrations/request", registration, {"operation": "request"}),
    path("registrations/resend", registration, {"operation": "resend"}),
    path("registrations/complete", registration, {"operation": "complete"}),
]
