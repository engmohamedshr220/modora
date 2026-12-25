from django.urls import path

from apps.booking.api.availability_views import availability_endpoint
from apps.booking.api.daily_summary_views import daily_summary_endpoint
from apps.booking.api.metrics_views import workspace_metrics_endpoint
from apps.booking.api.policy_views import policy_endpoint
from apps.booking.api.public_views import (
    public_booking_endpoint,
    public_cancel_endpoint,
    public_reschedule_endpoint,
)
from apps.booking.api.reservation_views import (
    appointment_notifications_endpoint,
    calendar_endpoint,
    cancel_endpoint,
    decision_endpoint,
    outcome_endpoint,
    reschedule_endpoint,
    reservation_endpoint,
)

urlpatterns = [
    path(
        "public/profiles/<str:slug>/appointment_booking",
        public_booking_endpoint,
        {"operation": "configuration"},
    ),
    path(
        "public/profiles/<str:slug>/appointment_availability",
        public_booking_endpoint,
        {"operation": "availability"},
    ),
    path(
        "public/profiles/<str:slug>/appointments",
        public_booking_endpoint,
        {"operation": "create"},
    ),
    path(
        "public/profiles/<str:slug>/appointments/<uuid:appointment_id>/reschedule",
        public_reschedule_endpoint,
    ),
    path(
        "public/profiles/<str:slug>/appointments/<uuid:appointment_id>/cancel",
        public_cancel_endpoint,
    ),
    path("appointments", reservation_endpoint),
    path("appointments/<uuid:appointment_id>", reservation_endpoint),
    path(
        "appointments/<uuid:appointment_id>/reschedule",
        reschedule_endpoint,
    ),
    path(
        "appointments/<uuid:appointment_id>/cancel",
        cancel_endpoint,
    ),
    path(
        "appointments/<uuid:appointment_id>/check_in",
        outcome_endpoint,
        {"action": "check_in"},
    ),
    path(
        "appointments/<uuid:appointment_id>/complete",
        outcome_endpoint,
        {"action": "complete"},
    ),
    path(
        "appointments/<uuid:appointment_id>/no_show",
        outcome_endpoint,
        {"action": "no_show"},
    ),
    path(
        "appointments/<uuid:appointment_id>/notifications",
        appointment_notifications_endpoint,
    ),
    path(
        "appointments/<uuid:appointment_id>/confirm",
        decision_endpoint,
        {"decision": "confirm"},
    ),
    path(
        "appointments/<uuid:appointment_id>/decline",
        decision_endpoint,
        {"decision": "decline"},
    ),
    path("appointment_offerings", availability_endpoint, {"list_offerings": True}),
    path("appointment_availability", availability_endpoint),
    path("appointment_calendar", calendar_endpoint),
    path("appointments/daily_summary", daily_summary_endpoint),
    path("workspace_metrics", workspace_metrics_endpoint),
    path("booking_policy", policy_endpoint),
    path("appointment_buffers/<uuid:service_id>", policy_endpoint),
]
