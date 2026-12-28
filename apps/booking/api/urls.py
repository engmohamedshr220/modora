from django.urls import path

from apps.booking.api.availability_views import availability_endpoint
from apps.booking.api.capacity_booking_views import (
    capacity_booking_action_endpoint,
    capacity_booking_detail_endpoint,
    capacity_bookings_collection_endpoint,
)
from apps.booking.api.coordination_views import schedule_coordination_endpoint
from apps.booking.api.daily_summary_views import daily_summary_endpoint
from apps.booking.api.free_busy_views import (
    cross_workspace_free_busy_endpoint,
    free_busy_grant_action_endpoint,
    free_busy_grant_detail_endpoint,
    free_busy_grants_collection_endpoint,
)
from apps.booking.api.metrics_views import workspace_metrics_endpoint
from apps.booking.api.occurrence_views import (
    occurrence_action_endpoint,
    occurrence_detail_endpoint,
    occurrences_collection_endpoint,
)
from apps.booking.api.org_coordination_views import transfer_endpoint, waitlist_endpoint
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
from apps.booking.api.room_coordination_views import room_coordination_endpoint

urlpatterns = [
    path("room_coordination", room_coordination_endpoint),
    path("appointment_waitlist", waitlist_endpoint),
    path("appointment_waitlist/<uuid:entry_id>", waitlist_endpoint),
    path("appointment_waitlist/<uuid:entry_id>/promote", waitlist_endpoint, {"action": "promote"}),
    path("appointment_waitlist/<uuid:entry_id>/cancel", waitlist_endpoint, {"action": "cancel"}),
    path("appointments/<uuid:appointment_id>/transfer", transfer_endpoint),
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
    path("occurrences", occurrences_collection_endpoint),
    path("occurrences/<uuid:occurrence_id>", occurrence_detail_endpoint),
    path(
        "occurrences/<uuid:occurrence_id>/close",
        occurrence_action_endpoint,
        {"action": "close"},
    ),
    path(
        "occurrences/<uuid:occurrence_id>/reopen",
        occurrence_action_endpoint,
        {"action": "reopen"},
    ),
    path(
        "occurrences/<uuid:occurrence_id>/cancel",
        occurrence_action_endpoint,
        {"action": "cancel"},
    ),
    path("capacity_bookings", capacity_bookings_collection_endpoint),
    path("capacity_bookings/<uuid:booking_id>", capacity_booking_detail_endpoint),
    path(
        "capacity_bookings/<uuid:booking_id>/confirm",
        capacity_booking_action_endpoint,
        {"action": "confirm"},
    ),
    path(
        "capacity_bookings/<uuid:booking_id>/cancel",
        capacity_booking_action_endpoint,
        {"action": "cancel"},
    ),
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
    path("schedule_coordination", schedule_coordination_endpoint),
    path("free_busy_grants", free_busy_grants_collection_endpoint),
    path("free_busy_grants/<uuid:grant_id>", free_busy_grant_detail_endpoint),
    path(
        "free_busy_grants/<uuid:grant_id>/accept",
        free_busy_grant_action_endpoint,
        {"action": "accept"},
    ),
    path(
        "free_busy_grants/<uuid:grant_id>/revoke",
        free_busy_grant_action_endpoint,
        {"action": "revoke"},
    ),
    path("cross_workspace_free_busy", cross_workspace_free_busy_endpoint),
    path("appointment_calendar", calendar_endpoint),
    path("appointments/daily_summary", daily_summary_endpoint),
    path("workspace_metrics", workspace_metrics_endpoint),
    path("booking_policy", policy_endpoint),
    path("appointment_buffers/<uuid:service_id>", policy_endpoint),
]
